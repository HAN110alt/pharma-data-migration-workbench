"""本地 Web 看板：标准库 HTTP 服务器 + SQLite 查询。

只绑定本机地址，不处理登录和权限；这是用于本地演示的工具。
"""

from __future__ import annotations

import json
import mimetypes
import sqlite3
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from . import db, reconcile

BASE_DIR = Path(__file__).resolve().parent.parent
WWWROOT = BASE_DIR / "wwwroot"


def _first(query: dict[str, list[str]], key: str) -> str | None:
    """取查询参数第一个值；空字符串当作未提供。"""
    values = query.get(key)
    if not values:
        return None
    return values[0] or None


def _int(value: str | None, default: int) -> int:
    try:
        return int(value) if value is not None else default
    except ValueError:
        return default


def make_handler(db_path: Path | str) -> type[BaseHTTPRequestHandler]:
    """把数据库路径绑定到处理器上，方便测试时换临时库。"""
    database = Path(db_path)

    class Handler(BaseHTTPRequestHandler):
        server_version = "PharmaWorkbench/1.0"

        def log_message(self, format: str, *args: Any) -> None:
            print("[web] " + (format % args), file=sys.stderr)

        def _send_json(self, data: Any, status: int = 200) -> None:
            body = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_file(self, path: Path) -> None:
            content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            body = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path.startswith("/api/"):
                self._handle_api(parsed.path, parse_qs(parsed.query))
            else:
                self._handle_static(parsed.path)

        def _handle_static(self, raw_path: str) -> None:
            path = unquote(raw_path)
            if path in ("", "/"):
                path = "/index.html"
            root = WWWROOT.resolve()
            target = (WWWROOT / path.lstrip("/")).resolve()
            if not target.is_relative_to(root) or not target.is_file():
                self.send_error(404, "Not Found")
                return
            self._send_file(target)

        def _handle_api(self, path: str, query: dict[str, list[str]]) -> None:
            conn: sqlite3.Connection | None = None
            try:
                if path == "/api/health":
                    self._send_json({"status": "ok"})
                    return

                conn = db.connect(database)
                if path == "/api/overview":
                    self._send_json(reconcile.overview(conn))
                elif path == "/api/runs":
                    self._send_json({"items": reconcile.run_history(conn)})
                elif path == "/api/rules":
                    self._send_json(reconcile.rule_catalog())
                elif path == "/api/training/exceptions":
                    page, page_size = _int(_first(query, "page"), 1), _int(
                        _first(query, "page_size"), 20
                    )
                    items, total = reconcile.query_exceptions(
                        conn,
                        "training",
                        rule_id=_first(query, "rule_id"),
                        q=_first(query, "q"),
                        page=page,
                        page_size=page_size,
                    )
                    self._send_json(
                        {"items": items, "total": total, "page": page, "page_size": page_size}
                    )
                elif path == "/api/training/records":
                    page, page_size = _int(_first(query, "page"), 1), _int(
                        _first(query, "page_size"), 20
                    )
                    items, total = reconcile.query_training_records(
                        conn,
                        status=_first(query, "status"),
                        department=_first(query, "department"),
                        q=_first(query, "q"),
                        page=page,
                        page_size=page_size,
                    )
                    self._send_json(
                        {"items": items, "total": total, "page": page, "page_size": page_size}
                    )
                elif path == "/api/visits":
                    page, page_size = _int(_first(query, "page"), 1), _int(
                        _first(query, "page_size"), 20
                    )
                    items, total = reconcile.query_visits(
                        conn,
                        region=_first(query, "region"),
                        tier=_first(query, "tier"),
                        month=_first(query, "month"),
                        q=_first(query, "q"),
                        page=page,
                        page_size=page_size,
                    )
                    self._send_json(
                        {"items": items, "total": total, "page": page, "page_size": page_size}
                    )
                else:
                    self._send_json({"error": "接口不存在"}, status=404)
            except Exception as error:  # 本地演示服务：把错误返回给页面，同时打印到终端
                traceback.print_exc()
                self._send_json({"error": str(error)}, status=500)
            finally:
                if conn is not None:
                    conn.close()

    return Handler


def create_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    db_path: Path | str | None = None,
) -> ThreadingHTTPServer:
    """创建服务器，并在启动时确保表结构存在。"""
    database = Path(db_path) if db_path else db.DEFAULT_DB_PATH
    conn = db.connect(database)
    db.init_schema(conn)
    conn.close()

    server = ThreadingHTTPServer((host, port), make_handler(database))
    server.daemon_threads = True
    return server


def serve(
    host: str = "127.0.0.1",
    port: int = 8000,
    db_path: Path | str | None = None,
) -> None:
    """启动看板，Ctrl+C 退出。"""
    server = create_server(host, port, db_path)
    display_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    print(f"看板已启动：http://{display_host}:{port}")
    print("按 Ctrl+C 停止服务。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        server.server_close()
