"""TL仿真工坊 HTTP 服务：静态前端 + JSON API（仅用 Python 标准库）。"""

import base64
import hashlib
import json
import os
import threading
import urllib.parse
import webbrowser
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__
from .boards import DEFAULT_BOARD, board_list, get_board
from .errors import TlsimError
from .pipeline import analyze, convert_bytes, image_meta, summary
from .samples import get_sample, sample_list

FRONTEND_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend")
MAX_BODY = 8 * 1024 * 1024


def _board_from_query(q):
    """解析 board 查询参数：缺省/空 → 默认板卡；none → 不写板卡节。"""
    key = (q.get("board") or [""])[0] or DEFAULT_BOARD
    if key == "none":
        return None
    bd = get_board(key)
    if bd is None:
        raise TlsimError("未知的开发板：%s（可用：%s，或 none）" % (
            key, "、".join(b["key"] for b in board_list())))
    return bd


def _board_meta(bd):
    if bd is None:
        return None
    return {
        "key": bd["key"], "name": bd["name"], "code": bd["code"],
        "fpga": bd["fpga"], "package": bd["package"], "pcie": bd["pcie"],
        "flash_size": bd["flash_size"], "flash_page": bd["flash_page"],
        "flash_sector": bd["flash_sector"], "flash_offset": bd["flash_offset"],
    }


class TlsimHandler(BaseHTTPRequestHandler):
    server_version = "TLSimServer/" + __version__
    protocol_version = "HTTP/1.1"

    # ---------- 输出工具 ----------
    def _send(self, code, body, ctype, extra_headers=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._send(code, body, "application/json; charset=utf-8")

    def _read_body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            return b""
        if length > MAX_BODY:
            raise TlsimError("请求体过大（上限 %d MB）" % (MAX_BODY // (1024 * 1024)))
        data = self.rfile.read(length)
        if len(data) < length:
            raise TlsimError("请求体不完整")
        return data

    def _split_path(self):
        parsed = urllib.parse.urlsplit(self.path)
        return parsed.path, urllib.parse.parse_qs(parsed.query)

    def log_message(self, fmt, *args):  # 静默访问日志
        pass

    # ---------- GET ----------
    def do_GET(self):
        path, q = self._split_path()
        try:
            if path == "/api/health":
                self._send_json(200, {"ok": True, "name": "tlsim", "version": __version__})
                return
            if path == "/api/boards":
                self._send_json(200, {"ok": True, "default": DEFAULT_BOARD, "boards": board_list()})
                return
            if path == "/api/samples":
                self._send_json(200, {"ok": True, "samples": sample_list()})
                return
            if path.startswith("/api/sample/"):
                key = urllib.parse.unquote(path[len("/api/sample/"):])
                item = get_sample(key)
                if item is None:
                    self._send_json(404, {"ok": False, "error": "没有名为 %s 的内置样本" % key})
                    return
                filename, data = item
                self._send(200, data, "application/octet-stream", {
                    "X-Tlsim-Filename": urllib.parse.quote(filename),
                    "Content-Disposition": 'inline; filename="%s"' % filename,
                })
                return
            self._serve_static(path)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:  # 兜底，避免连接悬挂
            try:
                self._send_json(500, {"ok": False, "error": "服务器内部错误：%s" % exc})
            except Exception:
                pass

    def _serve_static(self, path):
        if path in ("", "/"):
            path = "/index.html"
        rel = urllib.parse.unquote(path.lstrip("/"))
        full = os.path.normpath(os.path.join(FRONTEND_DIR, rel.replace("/", os.sep)))
        if not full.startswith(FRONTEND_DIR) or not os.path.isfile(full):
            self._send(404, "404 未找到".encode("utf-8"), "text/plain; charset=utf-8")
            return
        try:
            with open(full, "rb") as f:
                body = f.read()
        except OSError:
            self._send(404, "404 未找到".encode("utf-8"), "text/plain; charset=utf-8")
            return
        self._send(200, body, _guess_type(full))

    # ---------- POST ----------
    def do_POST(self):
        path, q = self._split_path()
        try:
            body = self._read_body()
            if path == "/api/inspect":
                name = (q.get("name") or ["upload.tlscan"])[0]
                board = _board_from_query(q)
                analysis = analyze(body, source_name=name)
                self._send_json(200, summary(analysis, board=board))
                return
            if path == "/api/convert":
                fmt = (q.get("format") or ["simbin"])[0]
                name = (q.get("name") or ["upload.tlscan"])[0]
                board = _board_from_query(q) if fmt == "simbin" else None
                data, filename, mime = convert_bytes(body, source_name=name, fmt=fmt, board=board)
                meta = image_meta(data) if fmt == "simbin" else {}
                self._send_json(200, {
                    "ok": True,
                    "format": fmt,
                    "filename": filename,
                    "mime": mime,
                    "size": len(data),
                    "crc32": "0x%08x" % (zlib.crc32(data) & 0xFFFFFFFF),
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "b64": base64.b64encode(data).decode("ascii"),
                    "board": _board_meta(board),
                    "meta": meta,
                })
                return
            self._send_json(404, {"ok": False, "error": "未知接口：%s" % path})
        except TlsimError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            try:
                self._send_json(500, {"ok": False, "error": "服务器内部错误：%s" % exc})
            except Exception:
                pass

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()


def _guess_type(path):
    ext = os.path.splitext(path)[1].lower()
    return {
        ".html": "text/html; charset=utf-8",
        ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".svg": "image/svg+xml",
        ".png": "image/png",
        ".ico": "image/x-icon",
        ".txt": "text/plain; charset=utf-8",
        ".md": "text/plain; charset=utf-8",
    }.get(ext, "application/octet-stream")


def serve(host="127.0.0.1", port=8760, open_browser=False):
    httpd = ThreadingHTTPServer((host, port), TlsimHandler)
    url = "http://%s:%d/" % (host, port)
    print("=" * 58)
    print("  TL仿真工坊 TLSim Workbench — 类 Vivado 仿真固件工作台")
    print("  服务地址: %s" % url)
    print("  前端页面: %s   API: %sapi/health" % (url, url))
    print("  请在浏览器打开上面的地址（不要直接双击 frontend/index.html，否则 API 会 Failed to fetch）")
    print("  按 Ctrl+C 停止服务")
    print("=" * 58)
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止服务。")
    finally:
        httpd.server_close()
