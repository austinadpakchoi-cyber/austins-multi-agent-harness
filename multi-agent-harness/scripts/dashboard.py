"""Read-only local view of a team board. Python 3.9+, no dependencies."""
import argparse
from collections import deque
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import sqlite3
import sys
import webbrowser

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # also works under python -I
import board


def public_event(row, lead):
    """Use actual recipients only. Never infer delivery from a plan or a claim."""
    op = row["op"]
    targets = {"offer": row.get("to"), "ack": row.get("owner"), "changes": row.get("owner"),
               "accept": lead, "takeover": row.get("owner"), "join": row.get("parent"),
               "department": row.get("person"), "member": row.get("person")}
    target = targets.get(op)
    item = {k: row[k] for k in ("ref", "id", "by", "op", "at", "goal")}
    if target and target != item["by"]:
        item["target"] = target
    if op == "join":
        item["detail"] = "同一窗口兼任" if row["mode"] == "shared" else "独立窗口接手"
    elif op == "offer":
        item["detail"] = row["next"]
    elif op == "changes":
        item["detail"] = row["return_reason"]
    elif op == "report":
        item["detail"] = row["progress"]["note"]
    elif op == "ask":
        item["detail"] = row["pending"]["question"]
    elif op == "answer":
        item["detail"] = row["answered"]["choice"]
    return item


def public_task(row, lead, now):
    task = {k: row[k] for k in ("id", "owner", "to", "goal", "state", "at")}
    state = row["state"]
    if state in board.DONE:
        return task
    person = board.handler(row, lead)
    task["person"] = person
    task["expired"] = board.expired(row, now)
    if "pending" in row:
        task["pending"] = {k: row["pending"][k] for k in
                           ("question", "recommend", "other", "impact", "at")}
    elif task["expired"]:
        task["since"] = row["until"]
    elif "progress" in row:
        p = row["progress"]
        task.update(note=p["note"], step=p["next"], waiting=p["waiting"], since=p["since"])
    elif state == "working" and row.get("return_reason"):
        task["returned"] = row["return_reason"]
    elif state in ("offered", "reviewing"):
        task["step"] = row["next"]
    return task


def snapshot(path, title):
    events = deque(maxlen=60)

    def visit(row, lead):
        events.append(public_event(row, lead))

    # One read transaction for the list, decisions and handoff history.
    uri = path.resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        board.check_format(db)
        team = {}
        lead, jobs, _ = board.project(db, visit, team)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        tasks = [public_task(r, lead, now) for r in jobs.values()]
        roles = [{k: row[k] for k in ("kind", "person", "parent", "goal", "dept", "mode")}
                 for row in team.values()]
        return dict(title=title, lead=lead, tasks=tasks, team=roles, events=list(reversed(events)))


def make_server(path, title, port=0):
    path = path.resolve(strict=True)
    snapshot(path, title)  # fail early, never silently switch to the example
    page = (HERE.parent / "assets" / "dashboard.html").read_text(encoding="utf-8")
    board.need(page.count('data-mode="demo"') == 1, "看台页面版本不匹配。")
    html = page.replace('data-mode="demo"', 'data-mode="live"').encode("utf-8")
    route = "/" + secrets.token_urlsafe(20) + "/"

    class Viewer(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # the local URL and project data don't belong in access logs

        def reply(self, status, mime, content):
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; script-src 'unsafe-inline'; "
                             "style-src 'unsafe-inline'; img-src data:; connect-src 'self'; "
                             "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self):
            if (self.headers.get("Host") != host or
                    self.headers.get("Origin", origin) != origin or
                    self.headers.get("Sec-Fetch-Site") in {"cross-site", "same-site"}):
                return self.reply(403, "text/plain", b"Local view only")
            if self.path == route:
                return self.reply(200, "text/html", html)
            if self.path != route + "state.json":
                return self.reply(404, "text/plain", b"Unknown route")
            try:
                data = json.dumps(snapshot(path, title), ensure_ascii=False).encode("utf-8")
            except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
                return self.reply(503, "application/json", b'{"error":"unavailable"}')
            return self.reply(200, "application/json", data)

    server = ThreadingHTTPServer(("127.0.0.1", port), Viewer)
    host = "127.0.0.1:{}".format(server.server_port)
    origin = "http://" + host
    return server, origin + route


def main():
    p = argparse.ArgumentParser(description="只在本机展示一份已有黑板。按 Ctrl+C 停止。")
    p.add_argument("--db", type=Path, required=True, help="同一个项目的黑板文件")
    p.add_argument("--title", default="项目协作看台", help="页面上的项目名")
    p.add_argument("--port", type=int, default=0, help="默认自动分配空闲端口")
    p.add_argument("--open", action="store_true", help="同时在默认浏览器打开")
    args = p.parse_args()
    try:
        board.need(0 <= args.port <= 65535, "端口值超出范围。")
        server, url = make_server(args.db, board.clean(args.title), args.port)
        with server:
            print(url, flush=True)
            if args.open:
                webbrowser.open(url)
            server.serve_forever()
    except KeyboardInterrupt:
        return 0
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
        print("未启动。请检查 --db、端口、页面文件及 board.py 的 brief 结果。", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
