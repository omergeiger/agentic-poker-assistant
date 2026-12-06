# Cycle 15 - developer - increment 6 MCP client

Delegation: build the one MCP client implementing GraphStore.
Report: new mcp_client.py (MCPClient), McpGraphStore, FallbackGraphStore, open_memory, tracer_sink in memory.py; config keys memory_backend, mcp_command, mcp_args, mcp_call_timeout_s; mcp==2.3.0 pin; mcp/package.json pinning @modelcontextprotocol/server-memory 2.2.2; fake stdio server fixture; 34 new tests.
- Unit suite: 828 passed (developer-reported). needs_node test ran against real server. No leftover processes.
- Deviations (ADR-17): JSONL fallback on MCP failure, flat config keys, mcp SDK 2.x MCPServer, Agent unchanged.
- Gap for 7/8: nothing calls open_memory yet.
