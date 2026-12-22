"""Serve and enforce one Paper-Reader review on the local browser."""

import json
import secrets
import sqlite3
import time
import webbrowser
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from task_config import StaleReviewError, write_json


class ReviewSession:
    def __init__(self, first, preview, confirm_python, finish, *, describe=None, clock=time.monotonic, lifetime=1800):
        self.plan = first
        self.preview = preview
        self.confirm_python = confirm_python
        self.finish = finish
        self.describe = describe
        self.clock = clock
        self.lifetime = lifetime
        self.deadline = None
        self.deadline_epoch = None
        self.open_by = clock() + lifetime
        self.last_seen = None
        self.proposal = None
        self.status = "pending"
        self.reason = ""

    def check(self):
        now = self.clock()
        if self.status == "pending":
            if self.deadline is None and now >= self.open_by:
                self.terminate("浏览器未打开表单")
            elif self.deadline is not None and now >= self.deadline:
                self.terminate("核对超时")
            elif self.last_seen is not None and now - self.last_seen >= 120:
                self.terminate("表单页面连接中断")
        if self.status != "pending":
            raise ValueError(self.reason or "本次核对已结束")

    def opened(self):
        self.check()
        if self.deadline is None:
            self.deadline = self.clock() + self.lifetime
            self.deadline_epoch = time.time() + self.lifetime
            self.last_seen = self.clock()

    def view(self):
        result = {"plan": self.plan, "deadline": self.deadline_epoch,
                  "preview": self.proposal[0] if self.proposal else None}
        if self.describe:
            result["summary"] = self.describe(self.plan)
        return result

    def terminate(self, reason):
        self.status = "terminated"
        self.reason = reason
        self.proposal = None

    def submit(self, action, fields):
        self.check()
        if self.deadline is None:
            raise ValueError("表单尚未打开")
        self.last_seen = self.clock()
        if action == "cancel":
            self.terminate("用户取消或关闭表单")
        elif action == "preview":
            self.proposal = None
            plan, choices = self.preview(fields)
            self.check()
            self.plan = plan
            if choices is not None and not plan["python_confirmation_required"] and plan["status"]["required_ok"]:
                self.proposal = (secrets.token_urlsafe(18), choices)
        elif action == "python":
            self.proposal = None
            self.plan = self.confirm_python(self.plan, fields)
            self.check()
        elif action == "confirm":
            if not self.proposal or fields.get("preview") != self.proposal[0]:
                raise ValueError("请重新预检并确认最新预览")
            try:
                self.finish(self.plan, self.proposal[1])
            except StaleReviewError as exc:
                self.terminate(str(exc))
                raise
            self.status = "confirmed"
            self.proposal = None
        elif action != "heartbeat":
            raise ValueError("未知的核对操作")
        return {"status": self.status, **self.view()}


def review_marker(config_path, task_id):
    path = Path(config_path)
    return path.with_name(f".{path.name}.{task_id}.review.json")


def marker_is_pending(path):
    if not path.is_file():
        return False
    return json.loads(path.read_text(encoding="utf-8"))["status"] != "confirmed"


def serve_review(session, marker, *, open_browser=True, confirmed_marker_written=False):
    token = secrets.token_urlsafe(24)
    prefix = f"/{token}/"
    page = Path(__file__).with_name("review_form.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(3)

        def log_message(self, *_):
            pass

        def respond(self, code, data, mime="application/json"):
            body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)

        def local_host(self):
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

        def do_GET(self):
            if not self.local_host() or self.path not in (prefix, prefix + "state"):
                self.respond(404, {"error": "找不到核对表单"})
                return
            try:
                if self.path == prefix:
                    session.opened()
                    self.respond(200, page, "text/html")
                else:
                    session.check()
                    self.respond(200, session.view())
            except ValueError as exc:
                self.respond(410, {"error": str(exc)})

        def do_POST(self):
            if (not self.local_host() or not self.path.startswith(prefix)
                    or self.headers.get("Origin") != f"http://127.0.0.1:{self.server.server_port}"):
                self.respond(403, {"error": "本次表单的来源无效"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 <= length <= 16384:
                    raise ValueError("提交内容过长")
                fields = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(fields, dict):
                    raise ValueError("提交格式无效")
                result = session.submit(self.path.removeprefix(prefix), fields)
                self.respond(200, result)
            except (KeyError, TypeError, OSError, ValueError) as exc:
                self.respond(410 if session.status != "pending" else 409, {"error": str(exc)})

    with closing(sqlite3.connect(marker.with_suffix(".sqlite3"), timeout=2)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        if marker_is_pending(marker):
            raise ValueError("此前的核对未完成，须使用新的任务配置文件")
        write_json(marker, {"status": "pending"})
    try:
        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            server.timeout = 0.5
            url = f"http://127.0.0.1:{server.server_port}{prefix}"
            print(f"Paper-Reader 本地核对表单：{url}", flush=True)
            if open_browser:
                webbrowser.open(url)
            while session.status == "pending":
                try:
                    session.check()
                except ValueError:
                    break
                server.handle_request()
    except KeyboardInterrupt:
        session.terminate("宿主中断")
    finally:
        if session.status == "pending":
            session.terminate("表单服务中断")
        if session.status != "confirmed" or not confirmed_marker_written:
            write_json(marker, {"status": session.status, "reason": session.reason})
    if session.status != "confirmed":
        raise ValueError(session.reason)
