"""A small local web page to watch and control the bot.

    python main.py dashboard            # then open http://127.0.0.1:8765
    python main.py run --dashboard      # bot and dashboard together

Reads runtime/status.json and runtime/latest.jpg written by the bot, shows the
end of logs/bot.log, and writes pause / resume / stop to runtime/control.json.
Uses only the Python standard library.
"""

from __future__ import annotations

import json
import logging
import threading
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .status import Control

log = logging.getLogger(__name__)

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Hay Day Bot</title>
<style>
:root { --bg:#f6f4ee; --card:#fff; --ink:#22251f; --muted:#6b6f63; --line:#e2dfd5;
        --accent:#3d7a2a; --warn:#b4541a; --bad:#b3261e; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#151713; --card:#1f221c; --ink:#e9eae3; --muted:#9a9e92; --line:#33372e;
          --accent:#7cc35e; --warn:#e39a5c; --bad:#f08a80; }
}
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--ink);
       font:15px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; }
header { display:flex; flex-wrap:wrap; gap:12px; align-items:center; padding:16px 20px;
         border-bottom:1px solid var(--line); }
h1 { font-size:18px; margin:0 12px 0 0; }
.badge { padding:3px 10px; border-radius:999px; font-weight:600; font-size:13px;
         background:var(--line); }
.badge.running { background:var(--accent); color:var(--card); }
.badge.paused { background:var(--warn); color:var(--card); }
.badge.stopped, .badge.offline { background:var(--bad); color:var(--card); }
button { font:inherit; padding:6px 14px; border-radius:8px; border:1px solid var(--line);
         background:var(--card); color:var(--ink); cursor:pointer; }
button:hover { border-color:var(--muted); }
main { display:grid; grid-template-columns:minmax(0,3fr) minmax(0,2fr); gap:16px; padding:16px 20px; }
@media (max-width: 860px) { main { grid-template-columns:1fr; padding:16px; } }
.card { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:14px 16px; }
.card h2 { font-size:13px; text-transform:uppercase; letter-spacing:.04em; color:var(--muted); margin:0 0 8px; }
img { width:100%; border-radius:8px; display:block; background:var(--line); min-height:120px; }
table { width:100%; border-collapse:collapse; font-variant-numeric:tabular-nums; }
td { padding:3px 0; border-bottom:1px solid var(--line); vertical-align:top; }
td:last-child { text-align:right; color:var(--muted); }
pre { margin:0; max-height:280px; overflow:auto; font:12px/1.4 ui-monospace, Consolas, monospace;
      white-space:pre-wrap; word-break:break-word; }
.stack { display:grid; gap:16px; align-content:start; }
.meta { color:var(--muted); font-size:13px; }
.empty { color:var(--muted); }
</style>
</head>
<body>
<header>
  <h1>Hay Day Bot</h1>
  <span id="badge" class="badge">loading</span>
  <span id="meta" class="meta"></span>
  <span style="flex:1"></span>
  <button onclick="send('pause')">Pause</button>
  <button onclick="send('resume')">Resume</button>
  <button onclick="if (confirm('Stop the bot?')) send('stop')">Stop</button>
</header>
<main>
  <div class="stack">
    <div class="card"><h2>Screen</h2><img id="shot" alt="Latest screenshot from the bot"></div>
    <div class="card"><h2>Log</h2><pre id="log"></pre></div>
  </div>
  <div class="stack">
    <div class="card"><h2>Now</h2><table id="now"></table></div>
    <div class="card"><h2>Coming up</h2><table id="upcoming"></table></div>
    <div class="card"><h2>Totals</h2><table id="stats"></table></div>
    <div class="card"><h2>Recent</h2><table id="events"></table></div>
  </div>
</main>
<script>
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const ago = t => { const s = Math.max(0, Date.now()/1000 - t); return s < 60 ? Math.round(s)+'s ago'
  : s < 3600 ? Math.round(s/60)+'m ago' : Math.round(s/3600)+'h ago'; };
const dur = s => s < 60 ? Math.round(s)+'s' : s < 3600 ? Math.round(s/60)+'m' : (s/3600).toFixed(1)+'h';
function rows(el, pairs, empty) {
  el.innerHTML = pairs.length ? pairs.map(([a, b]) => `<tr><td>${esc(a)}</td><td>${esc(b)}</td></tr>`).join('')
                              : `<tr><td class="empty">${empty}</td><td></td></tr>`;
}
async function send(action) {
  await fetch('/control', {method:'POST', headers:{'Content-Type':'application/json'},
                           body: JSON.stringify({action})});
  refresh();
}
async function refresh() {
  try {
    const s = await (await fetch('/status.json', {cache:'no-store'})).json();
    const stale = s.updated && Date.now()/1000 - s.updated > 120;
    const label = !s.updated ? 'offline' : stale && s.status === 'running' ? 'offline' : s.status;
    $('badge').textContent = label; $('badge').className = 'badge ' + label;
    $('meta').textContent = s.updated ? `updated ${ago(s.updated)} · up ${dur(s.updated - s.started)} · ${s.steps} steps` : 'the bot has not written a status yet';
    rows($('now'), [['Task', s.current_task || '-'], ['Screen', s.screen || '-'], ['Last', s.last || '-'],
                    ...Object.keys(s.flags || {}).map(f => ['Flag', f]),
                    ...(s.disabled || []).map(d => ['Disabled', d])], '');
    rows($('upcoming'), (s.upcoming || []).map(u => [u.task, 'in ' + dur(u.in)]), 'nothing scheduled');
    rows($('stats'), Object.entries(s.stats || {}), 'nothing yet');
    rows($('events'), (s.events || []).slice().reverse().map(e => [e.text, ago(e.time)]), 'nothing yet');
    $('shot').src = '/latest.jpg?t=' + Date.now();
  } catch (e) { $('badge').textContent = 'offline'; $('badge').className = 'badge offline'; }
  try { $('log').textContent = await (await fetch('/log', {cache:'no-store'})).text();
        $('log').scrollTop = $('log').scrollHeight; } catch (e) {}
}
refresh(); setInterval(refresh, 3000);
</script>
</body>
</html>
"""


def tail(path: Path, lines: int = 200) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return "".join(deque(f, maxlen=lines))
    except OSError:
        return "(no log yet)"


def make_handler(runtime_dir: Path, log_file: Path, control: Control):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path == "/":
                self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
            elif path == "/status.json":
                p = runtime_dir / "status.json"
                body = p.read_bytes() if p.exists() else b"{}"
                self._send(200, body, "application/json")
            elif path == "/latest.jpg":
                p = runtime_dir / "latest.jpg"
                if p.exists():
                    self._send(200, p.read_bytes(), "image/jpeg")
                else:
                    self._send(404, b"no screenshot yet", "text/plain")
            elif path == "/log":
                self._send(200, tail(log_file).encode("utf-8"), "text/plain; charset=utf-8")
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self):
            if self.path != "/control":
                self._send(404, b"not found", "text/plain")
                return
            try:
                length = int(self.headers.get("Content-Length", 0))
                action = json.loads(self.rfile.read(length) or b"{}").get("action", "")
                state = control.apply(action)
            except (ValueError, AttributeError) as e:
                self._send(400, json.dumps({"error": str(e)}).encode("utf-8"), "application/json")
                return
            log.info("dashboard: %s", action)
            self._send(200, json.dumps(state).encode("utf-8"), "application/json")

        def log_message(self, fmt, *args):  # keep the console quiet
            log.debug("dashboard %s", fmt % args)

    return Handler


def make_server(runtime_dir: str | Path, log_file: str | Path, host: str = "127.0.0.1",
                port: int = 8765) -> ThreadingHTTPServer:
    runtime_dir = Path(runtime_dir)
    handler = make_handler(runtime_dir, Path(log_file), Control(runtime_dir / "control.json"))
    return ThreadingHTTPServer((host, port), handler)


def start_in_background(runtime_dir, log_file, host="127.0.0.1", port=8765) -> ThreadingHTTPServer:
    server = make_server(runtime_dir, log_file, host, port)
    threading.Thread(target=server.serve_forever, name="dashboard", daemon=True).start()
    return server
