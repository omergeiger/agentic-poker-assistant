"""The one MCP connection (DESIGN 4.3, ADR-1, ADR-17): a synchronous wrapper over the official `mcp` SDK.

`MCPClient` starts the memory server as a stdio subprocess, keeps one `ClientSession` open in a background event-loop
thread, and exposes blocking `connect()`, `call()` and `close()`. Every wait is bounded (connect and call timeouts), the
server process is stopped by `close()` (also registered with `atexit`), and every failure surfaces as `MCPError`.

Events (`mcp_connect`, `mcp_call`, `mcp_degraded`) go to an optional callback so the caller can put them in the trace.
The server's own stderr is discarded; nothing here touches the environment beyond the explicit `env` it is given.
"""
from __future__ import annotations

import asyncio
import atexit
import json
import os
import threading
import time
from concurrent.futures import Future, TimeoutError as FutureTimeout
from pathlib import Path
from typing import Any, Callable, Mapping

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REQUIRED_TOOLS = ("create_entities", "add_observations", "delete_observations", "delete_entities", "read_graph",
                  "search_nodes", "open_nodes")
CONNECT_TIMEOUT_S = 15.0
CLOSE_TIMEOUT_S = 10.0

EventSink = Callable[..., None]   # called as sink(event_type, **fields)


class MCPError(Exception):
    """The MCP server could not be started, did not answer in time, lacks a required tool, or reported a tool error."""


class MCPTimeout(MCPError):
    """A connect or call did not finish within its time limit."""


class MCPClient:
    """One stdio connection to an MCP server. Create, `connect()` once, `call()` as needed, `close()` (idempotent)."""

    def __init__(self, command: str, args: list[str] | tuple[str, ...] = (), env: Mapping[str, str] | None = None,
                 cwd: Path | str | None = None, call_timeout_s: float = 10.0, connect_timeout_s: float = CONNECT_TIMEOUT_S,
                 on_event: EventSink | None = None, required_tools: tuple[str, ...] = REQUIRED_TOOLS):
        self.command, self.args, self.env, self.cwd = command, list(args), dict(env or {}), cwd
        self.call_timeout_s, self.connect_timeout_s = call_timeout_s, connect_timeout_s
        self.required_tools = required_tools
        self._sink = on_event
        self.tools: list[str] = []
        self.connections = 0                      # connects attempted (the design allows exactly one per process)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._session: ClientSession | None = None
        self._stop: asyncio.Event | None = None
        self._lock = threading.Lock()
        self._closed = False
        self._atexit = False

    # -- state ------------------------------------------------------------------------------------------------------

    @property
    def connected(self) -> bool:
        return self._session is not None and not self._closed and self._thread is not None and self._thread.is_alive()

    def _emit(self, event: str, **fields: Any) -> None:
        if self._sink is not None:
            try:
                self._sink(event, **fields)
            except Exception:  # noqa: BLE001 - a broken trace sink must not break the store
                pass

    # -- connect ----------------------------------------------------------------------------------------------------

    def connect(self) -> list[str]:
        """Start the server, initialize the session, list the tools and check the required ones. Returns the tool names."""
        with self._lock:
            if self._closed:
                raise MCPError("the MCP client is closed")
            if self.connected:
                return list(self.tools)
            if self.connections:
                raise MCPError("the MCP connection was lost; this process opens exactly one")
            self.connections += 1
            ready: Future = Future()
            self._loop = asyncio.new_event_loop()
            self._thread = threading.Thread(target=self._thread_main, args=(ready,), name="mcp-client", daemon=True)
            self._thread.start()
            if not self._atexit:
                atexit.register(self.close)
                self._atexit = True
            started = time.monotonic()
            try:
                tools = ready.result(timeout=self.connect_timeout_s + 2)
            except FutureTimeout:
                self._shutdown()
                raise MCPTimeout(f"MCP connect timed out after {self.connect_timeout_s:g}s") from None
            except MCPError:
                self._shutdown()
                raise
            except Exception as e:  # noqa: BLE001
                self._shutdown()
                raise MCPError(f"MCP connect failed: {type(e).__name__}") from None
            missing = [t for t in self.required_tools if t not in tools]
            if missing:
                self._shutdown()
                raise MCPError(f"MCP server lacks required tools: {', '.join(missing)}")
            self.tools = list(tools)
            self._emit("mcp_connect", tools=list(tools), latency_ms=round((time.monotonic() - started) * 1000))
            return list(tools)

    def _thread_main(self, ready: Future) -> None:
        loop = self._loop
        assert loop is not None
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._serve(ready))
        except BaseException as e:  # noqa: BLE001 - reported through the future when connect is still waiting
            if not ready.done():
                ready.set_exception(e)
        finally:
            self._session = None
            try:
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:  # noqa: BLE001
                pass
            loop.close()

    async def _serve(self, ready: Future) -> None:
        self._stop = asyncio.Event()
        params = StdioServerParameters(command=self.command, args=self.args, env=self.env or None,
                                       cwd=self.cwd)
        with open(os.devnull, "w", encoding="utf-8") as errlog:
            try:
                async with stdio_client(params, errlog=errlog) as (read, write):
                    async with ClientSession(read, write) as session:
                        await asyncio.wait_for(session.initialize(), self.connect_timeout_s)
                        listed = await asyncio.wait_for(session.list_tools(), self.connect_timeout_s)
                        self._session = session
                        ready.set_result([t.name for t in listed.tools])
                        await self._stop.wait()
            except asyncio.TimeoutError:
                if not ready.done():
                    ready.set_exception(MCPTimeout(f"MCP connect timed out after {self.connect_timeout_s:g}s"))
            except BaseException as e:  # noqa: BLE001
                if not ready.done():   # after connecting, a dead server is reported by the next call
                    ready.set_exception(MCPError(f"MCP connect failed: {type(e).__name__}"))
            finally:
                self._session = None

    # -- call -------------------------------------------------------------------------------------------------------

    def call(self, tool: str, arguments: dict | None = None) -> Any:
        """Call one tool and return its decoded JSON result (structured content, else the text content parsed as JSON).
        Raises `MCPTimeout` after `call_timeout_s`, `MCPError` on any other failure or a tool-reported error."""
        started = time.monotonic()
        try:
            result = self._call(tool, arguments or {})
        except MCPError as e:
            self._emit("mcp_call", tool=tool, ok=False, error=str(e), latency_ms=round((time.monotonic() - started) * 1000))
            raise
        self._emit("mcp_call", tool=tool, ok=True, latency_ms=round((time.monotonic() - started) * 1000))
        return result

    def _call(self, tool: str, arguments: dict) -> Any:
        if self._closed or not self.connected or self._loop is None:
            raise MCPError("the MCP connection is not open")
        session = self._session
        assert session is not None
        fut = asyncio.run_coroutine_threadsafe(self._call_async(session, tool, arguments), self._loop)
        try:
            raw = fut.result(timeout=self.call_timeout_s + 2)
        except (FutureTimeout, asyncio.TimeoutError):
            fut.cancel()
            raise MCPTimeout(f"MCP call {tool} timed out after {self.call_timeout_s:g}s") from None
        except MCPError:
            raise
        except Exception as e:  # noqa: BLE001 - transport failure (server died, pipe closed, protocol error)
            raise MCPError(f"MCP call {tool} failed: {type(e).__name__}") from None
        return raw

    async def _call_async(self, session: ClientSession, tool: str, arguments: dict) -> Any:
        try:
            result = await asyncio.wait_for(session.call_tool(tool, arguments), self.call_timeout_s)
        except asyncio.TimeoutError:
            raise MCPTimeout(f"MCP call {tool} timed out after {self.call_timeout_s:g}s") from None
        if getattr(result, "is_error", False):
            raise MCPError(f"MCP tool {tool} reported an error")
        structured = getattr(result, "structured_content", None)
        if structured is not None:
            return structured
        for block in getattr(result, "content", None) or []:
            text = getattr(block, "text", None)
            if text is not None:
                try:
                    return json.loads(text)
                except ValueError:
                    raise MCPError(f"MCP tool {tool} returned text that is not JSON") from None
        return {}

    # -- shutdown ---------------------------------------------------------------------------------------------------

    def close(self) -> None:
        """Close the session and stop the server process. Safe to call repeatedly and from `atexit`."""
        with self._lock:
            self._closed = True
            self._shutdown()

    def _shutdown(self) -> None:
        loop, thread, stop = self._loop, self._thread, self._stop
        if loop is not None and stop is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(stop.set)
            except RuntimeError:
                pass
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=CLOSE_TIMEOUT_S)
        if self._atexit:
            atexit.unregister(self.close)
            self._atexit = False
        self._session = None

    def __enter__(self) -> "MCPClient":
        self.connect()
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def server_env(memory_file: Path) -> dict[str, str]:
    """The explicit environment for the Memory server: only its file path (no secrets). `PATH` and `HOME` are added by
    the SDK's default inheritance list."""
    return {"MEMORY_FILE_PATH": str(memory_file)}

