"""Minimal hosted web chat page (DESIGN_HOSTED 12.1, H6): one HTML document with inline CSS and JavaScript, no framework, no
external resource, no login code (IAP already signed the user in). The notice (7.1) is rendered server side into the fixed bar
and refreshed from the separate `notice` field of `POST /session`; it is never part of an answer. All text reaches the DOM
through `textContent`, so a reply containing markup is shown as text.
"""
from __future__ import annotations

import html
import secrets

PAGE_TITLE = "Poker study assistant"

CSS = """
html,body{margin:0;height:100%;font:16px/1.4 system-ui,sans-serif;background:#f4f4f4;color:#111}
body{display:flex;flex-direction:column}
#notice{position:sticky;top:0;z-index:2;background:#fff3cd;border-bottom:2px solid #c9a227;padding:8px 12px;font-size:14px}
#log{flex:1;overflow-y:auto;padding:12px;display:flex;flex-direction:column;gap:8px}
.msg{max-width:46em;padding:8px 12px;border-radius:8px;white-space:pre-wrap;overflow-wrap:anywhere}
.you{align-self:flex-end;background:#d9ecff}.bot{align-self:flex-start;background:#fff}
.err{align-self:center;background:#ffe0e0;color:#600}
form{display:flex;gap:8px;padding:10px 12px;background:#e8e8e8}
textarea{flex:1;min-height:3em;font:inherit;padding:6px}
button{font:inherit;padding:6px 14px}
#status{padding:0 12px 6px;font-size:14px;color:#444;min-height:1.2em}
"""

JS = r"""
(function () {
  "use strict";
  var sid = null, busy = false, timer = null, waitUntil = 0;
  var log = document.getElementById("log"), box = document.getElementById("q"), send = document.getElementById("send");
  var status = document.getElementById("status"), noticeEl = document.getElementById("notice");

  function add(kind, text) {
    var d = document.createElement("div");
    d.className = "msg " + kind;
    d.textContent = text;
    log.appendChild(d);
    log.scrollTop = log.scrollHeight;
  }
  function human(s) {
    if (s >= 7200) { return Math.ceil(s / 3600) + " hours"; }
    if (s >= 120) { return Math.ceil(s / 60) + " minutes"; }
    return s + " seconds";
  }
  function refresh() {
    var left = Math.ceil((waitUntil - Date.now()) / 1000);
    if (left <= 0) {
      clearInterval(timer); timer = null; waitUntil = 0;
      status.textContent = ""; send.disabled = busy;
      return;
    }
    status.textContent = "Try again in " + human(left) + ".";
  }
  function holdOff(seconds) {           // honor Retry-After: no request until the time has passed, no automatic retry
    if (!(seconds > 0)) { return; }
    waitUntil = Date.now() + seconds * 1000;
    send.disabled = true;
    if (timer) { clearInterval(timer); }
    timer = setInterval(refresh, 1000);
    refresh();
  }
  function retryAfter(r) {
    var v = parseInt(r.headers.get("Retry-After"), 10);
    return isFinite(v) && v > 0 ? v : 0;
  }
  function call(path, body) {
    return fetch(path, {
      method: "POST", credentials: "same-origin", redirect: "manual",
      headers: {"Content-Type": "application/json", "X-PSA-Client": "web"},
      body: JSON.stringify(body || {})
    });
  }
  function fail(r, data) {
    var code = data && data.error && data.error.code;
    var msg = data && data.error && data.error.message;
    var wait = retryAfter(r);
    if (r.status === 404) {
      sid = null;
      add("err", "This session is no longer available. Press New session to start another.");
    } else if (r.status === 401) {
      add("err", "You are not signed in. Reload the page.");
    } else if (r.status === 429) {
      add("err", code === "busy" ? "The assistant is busy with another question." : "Too many questions. Please slow down.");
      holdOff(wait || 5);
    } else if (r.status === 503) {
      add("err", code === "service_budget_exceeded" ? "The service's daily budget is used up." : (msg || "The service is unavailable."));
      holdOff(wait);
    } else {
      add("err", msg ? String(msg) : "Unexpected error (" + r.status + ").");
    }
  }
  function parse(r) {
    if (r.type === "opaqueredirect" || r.status === 0) { return Promise.reject(new Error("redirect")); }
    return r.json().then(function (d) { return [r, d]; }, function () { return Promise.reject(new Error("notjson")); });
  }
  function transport(e) {
    add("err", "Could not read a valid answer (your sign-in may have expired). Reload the page.");
  }
  function newSession() {
    if (busy) { return; }
    busy = true; send.disabled = true; sid = null; log.textContent = "";
    call("/session").then(parse).then(function (p) {
      var r = p[0], d = p[1];
      if (r.status === 201 && d.session_id) {
        sid = d.session_id;
        if (d.notice) { noticeEl.textContent = d.notice; }
        add("bot", "New session started. Ask a poker study question.");
      } else { fail(r, d); }
    }).catch(transport).then(function () { busy = false; if (!waitUntil) { send.disabled = false; } });
  }
  function ask(ev) {
    ev.preventDefault();
    var text = box.value.trim();
    if (!text || busy || waitUntil) { return; }
    if (!sid) { add("err", "No active session. Press New session."); return; }
    busy = true; send.disabled = true;
    add("you", text); box.value = "";
    call("/chat", {session_id: sid, message: text}).then(parse).then(function (p) {
      var r = p[0], d = p[1];
      if (r.status === 200 && typeof d.reply === "string") { add("bot", d.reply); } else { fail(r, d); }
    }).catch(transport).then(function () { busy = false; if (!waitUntil) { send.disabled = false; } });
  }
  document.getElementById("f").addEventListener("submit", ask);
  document.getElementById("new").addEventListener("click", newSession);
  box.addEventListener("keydown", function (ev) {
    if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) { ask(ev); }
  });
  newSession();
})();
"""


def new_nonce() -> str:
    return secrets.token_urlsafe(16)


def csp(nonce: str) -> str:
    return (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; connect-src 'self'; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def render_page(notice: str, nonce: str) -> bytes:
    """The whole page; `notice` is HTML-escaped into the fixed top bar (also refreshed from `POST /session`)."""
    page = (f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(PAGE_TITLE)}</title>'
            f'<style nonce="{nonce}">{CSS}</style></head><body>'
            f'<div id="notice" role="note">{html.escape(notice)}</div>'
            '<div id="log" aria-live="polite"></div><div id="status" role="status"></div>'
            '<form id="f"><textarea id="q" rows="2" maxlength="4000" aria-label="Your question" '
            'placeholder="Ask a poker study question"></textarea>'
            '<button id="send" type="submit">Send</button><button id="new" type="button">New session</button></form>'
            f'<script nonce="{nonce}">{JS}</script></body></html>\n')
    return page.encode("utf-8")
