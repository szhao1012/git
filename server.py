"""武汉宝车纵剪排刀系统：静态页面服务器与优化计算 API。"""
from __future__ import annotations

import json
import math
import os
import secrets
import threading
import time
import tkinter as tk
from http.cookies import SimpleCookie
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tkinter import messagebox
from typing import Any

import auth_service
from db import close_tunnel, get_connection

ROOT = Path(__file__).resolve().parent
MAX_VISITS = 1_500_000
SESSION_TTL = 12 * 60 * 60
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "0").lower() in ("1", "true", "yes")
sessions: dict[str, tuple[int, float]] = {}
sessions_lock = threading.Lock()
login_attempts: dict[str, tuple[int, float]] = {}
login_attempts_lock = threading.Lock()


def optimize_slitting(coil_width: float, widths: list[float]) -> list[dict[str, Any]]:
    """返回利用宽度最大的前 10 个不重复整数排刀组合。"""
    results: list[tuple[float, tuple[int, ...]]] = []
    counts = [0] * len(widths)
    visits = 0

    def keep(total: float) -> None:
        if total <= 0:
            return
        results.append((total, tuple(counts)))
        results.sort(key=lambda item: (-item[0], -sum(item[1]), item[1]))
        del results[10:]

    def walk(index: int, used: float) -> None:
        nonlocal visits
        visits += 1
        if visits > MAX_VISITS:
            return
        max_count = math.floor((max(0.0, coil_width - used) + 1e-9) / widths[index])
        if index == len(widths) - 1:
            for amount in range(max_count, max(-1, max_count - 11), -1):
                counts[index] = amount
                keep(used + amount * widths[index])
            counts[index] = 0
            return
        for amount in range(max_count, -1, -1):
            counts[index] = amount
            walk(index + 1, used + amount * widths[index])
            if visits > MAX_VISITS:
                break
        counts[index] = 0

    walk(0, 0.0)
    unique = {combination: total for total, combination in results}
    ordered = sorted(unique.items(), key=lambda item: (-item[1], -sum(item[0]), item[0]))[:10]
    return [{
        "counts": list(combination),
        "total": round(total, 8),
        "waste": round(max(0.0, coil_width - total), 8),
        "utilization": round(total / coil_width * 100, 6),
    } for combination, total in ordered]


def validate_payload(payload: Any) -> tuple[float, list[float]]:
    if not isinstance(payload, dict):
        raise ValueError("请求数据格式不正确。")
    try:
        coil_width = float(payload["coil_width"])
        widths = [float(value) for value in payload["widths"]]
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("原卷宽度或规格宽度格式不正确。") from exc
    if not math.isfinite(coil_width) or coil_width <= 0:
        raise ValueError("原卷宽度必须大于 0。")
    if not 1 <= len(widths) <= 6:
        raise ValueError("规格数量必须在 1 到 6 之间。")
    if any(not math.isfinite(width) or width <= 0 for width in widths):
        raise ValueError("所有规格宽度都必须大于 0。")
    if any(width > coil_width for width in widths):
        raise ValueError("成品规格宽度不能大于原卷宽度。")
    return coil_width, widths


class SlittingHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:
        """GUI 打包模式没有 stderr，禁用控制台访问日志以免请求中断。"""
        return

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/api/auth/me":
            user = self._current_user()
            if user is None:
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "尚未登录。"})
            else:
                self._send_json(HTTPStatus.OK, {"user": user})
            return
        if self.path == "/api/admin/users":
            if not self._require_admin():
                return
            try:
                self._send_json(HTTPStatus.OK, {"users": auth_service.list_users()})
            except Exception:
                self._database_error()
            return
        super().do_GET()

    def do_POST(self) -> None:  # noqa: N802
        if self.path.startswith("/api/auth/"):
            self._handle_auth()
            return
        if self.path == "/api/profile/update":
            self._handle_profile_update()
            return
        if self.path == "/api/profile/password":
            self._handle_password_change()
            return
        if self.path == "/api/admin/user":
            self._handle_admin_user()
            return
        if self.path != "/api/optimize":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        try:
            if self._current_user() is None:
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "请先登录后再使用系统。"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 64 * 1024:
                raise ValueError("请求内容为空或过大。")
            payload = json.loads(self.rfile.read(length))
            coil_width, widths = validate_payload(payload)
            self._send_json(HTTPStatus.OK, {"results": optimize_slitting(coil_width, widths)})
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "服务器计算失败，请稍后重试。"})

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 64 * 1024:
            raise ValueError("请求内容为空或过大。")
        data = json.loads(self.rfile.read(length))
        if not isinstance(data, dict):
            raise ValueError("请求数据格式不正确。")
        return data

    def _session_token(self) -> str | None:
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        morsel = cookie.get("baoche_session")
        return morsel.value if morsel else None

    def _current_user(self) -> dict[str, Any] | None:
        token = self._session_token()
        if not token:
            return None
        with sessions_lock:
            session = sessions.get(token)
            if not session:
                return None
            user_id, expires = session
            if expires <= time.time():
                sessions.pop(token, None)
                return None
        try:
            user = auth_service.get_user(user_id)
        except Exception:
            return None
        if not user or not user["is_active"]:
            with sessions_lock:
                sessions.pop(token, None)
            return None
        return user

    def _require_admin(self) -> bool:
        user = self._current_user()
        if not user:
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "登录已失效，请重新登录。"})
            return False
        if not user["is_super"]:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "仅超级管理员可访问此页面。"})
            return False
        return True

    def _handle_auth(self) -> None:
        try:
            data = self._read_json()
            if self.path == "/api/auth/register":
                error = auth_service.register(data)
                if error:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": error})
                else:
                    self._send_json(HTTPStatus.CREATED, {"message": "注册申请已提交，请等待管理员审核。"})
                return
            if self.path == "/api/auth/logout":
                token = self._session_token()
                if token:
                    with sessions_lock:
                        sessions.pop(token, None)
                self._send_json(HTTPStatus.OK, {"message": "已退出登录。"}, clear_cookie=True)
                return
            if self.path != "/api/auth/login":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "接口不存在。"})
                return
            account = str(data.get("account", "")).strip()
            password = str(data.get("password", ""))
            if not account or not password:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "请输入账号和密码。"})
                return
            throttle_key = f"{self.client_address[0]}:{account.casefold()}"
            now = time.time()
            with login_attempts_lock:
                attempts, blocked_until = login_attempts.get(throttle_key, (0, 0.0))
                if blocked_until > now:
                    self._send_json(HTTPStatus.TOO_MANY_REQUESTS, {"error": "尝试次数过多，请 5 分钟后重试。"})
                    return
                if blocked_until:
                    attempts, blocked_until = 0, 0.0
                    login_attempts[throttle_key] = (attempts, blocked_until)
            user, error = auth_service.login(
                account, password, str(data.get("login_type", "username")), bool(data.get("admin_login"))
            )
            if error:
                with login_attempts_lock:
                    attempts += 1
                    login_attempts[throttle_key] = (attempts, now + 300 if attempts >= 8 else 0.0)
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": error})
                return
            with login_attempts_lock:
                login_attempts.pop(throttle_key, None)
            token = secrets.token_urlsafe(32)
            with sessions_lock:
                sessions[token] = (user["id"], time.time() + SESSION_TTL)
            self._send_json(HTTPStatus.OK, {"user": user}, session_token=token)
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception:
            self._database_error()

    def _handle_profile_update(self) -> None:
        user = self._current_user()
        if not user:
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "请先登录。"})
            return
        try:
            data = self._read_json()
            error = auth_service.update_profile(user["id"], str(data.get("phone", "")), str(data.get("email", "")))
            if error:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": error})
                return
            self._send_json(HTTPStatus.OK, {"user": auth_service.get_user(user["id"])})
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception:
            self._database_error()

    def _handle_password_change(self) -> None:
        user = self._current_user()
        if not user:
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "请先登录。"})
            return
        try:
            data = self._read_json()
            if data.get("new_password") != data.get("confirm_password"):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "两次输入的新密码不一致。"})
                return
            error = auth_service.change_password(
                user["id"], str(data.get("old_password", "")), str(data.get("new_password", ""))
            )
            if error:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": error})
                return
            token = self._session_token()
            if token:
                with sessions_lock:
                    sessions.pop(token, None)
            self._send_json(HTTPStatus.OK, {"message": "密码已更新，请重新登录。"}, clear_cookie=True)
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception:
            self._database_error()

    def _handle_admin_user(self) -> None:
        if not self._require_admin():
            return
        try:
            data = self._read_json()
            target_id = int(data.get("id", 0))
            action = data.get("action")
            if target_id <= 0:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "用户编号无效。"})
                return
            if action == "activate":
                error = auth_service.set_active(self._current_user()["id"], target_id, True)
            elif action == "deactivate":
                error = auth_service.set_active(self._current_user()["id"], target_id, False)
            elif action == "reject":
                error = auth_service.delete_inactive_user(target_id)
            else:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "未知的用户管理操作。"})
                return
            if error:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": error})
            else:
                self._send_json(HTTPStatus.OK, {"message": "用户状态已更新。"})
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception:
            self._database_error()

    def _database_error(self) -> None:
        self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {
            "error": "数据库暂时不可用。请确认 .env 配置和 SSH 隧道/私钥后重试。"
        })

    def _send_json(self, status: HTTPStatus, data: dict[str, Any], session_token: str | None = None, clear_cookie: bool = False) -> None:
        encoded = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        if session_token:
            secure = "; Secure" if COOKIE_SECURE else ""
            self.send_header("Set-Cookie", f"baoche_session={session_token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={SESSION_TTL}{secure}")
        elif clear_cookie:
            self.send_header("Set-Cookie", "baoche_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0")
        self.end_headers()
        self.wfile.write(encoded)


class SlittingHTTPServer(ThreadingHTTPServer):
    """在停止时同时结束仍在处理请求的后台线程。"""

    daemon_threads = False
    block_on_close = True
    allow_reuse_address = True


class ServiceController:
    """管理 HTTP 服务的完整启动、停止与端口释放。"""

    def __init__(self, host: str = "0.0.0.0", port: int = 8000) -> None:
        self.host = host
        self.port = port
        self.server: SlittingHTTPServer | None = None
        self.thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self.server is not None and self.thread is not None and self.thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        server = SlittingHTTPServer((self.host, self.port), SlittingHandler)
        thread = threading.Thread(
            target=server.serve_forever,
            name="slitting-http-server",
            daemon=True,
        )
        self.server = server
        self.thread = thread
        thread.start()

    def stop(self) -> None:
        server, thread = self.server, self.thread
        if server is None:
            return
        # shutdown 终止 serve_forever，server_close 关闭监听套接字并释放端口。
        server.shutdown()
        server.server_close()
        if thread is not None and thread.is_alive():
            thread.join(timeout=3)
        close_tunnel()
        self.server = None
        self.thread = None


class Launcher:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.service = ServiceController()
        self.status = tk.StringVar(value="服务未启动")

        root.title("武汉宝车纵剪排刀系统")
        root.geometry("460x270")
        root.resizable(False, False)
        root.configure(bg="#f4f2ea")
        root.protocol("WM_DELETE_WINDOW", self.exit_app)

        panel = tk.Frame(root, bg="#fffdf7", padx=34, pady=28)
        panel.pack(fill="both", expand=True, padx=18, pady=18)
        tk.Label(
            panel,
            text="武汉宝车纵剪排刀系统",
            bg="#fffdf7",
            fg="#172422",
            font=("Microsoft YaHei UI", 17, "bold"),
        ).pack(anchor="w")
        tk.Label(
            panel,
            text="本地服务控制台  ·  端口 8000",
            bg="#fffdf7",
            fg="#6e7c78",
            font=("Microsoft YaHei UI", 9),
        ).pack(anchor="w", pady=(4, 20))

        status_row = tk.Frame(panel, bg="#fffdf7")
        status_row.pack(fill="x", pady=(0, 20))
        self.indicator = tk.Label(status_row, text="●", bg="#fffdf7", fg="#a5ada9", font=("Arial", 13))
        self.indicator.pack(side="left")
        tk.Label(status_row, textvariable=self.status, bg="#fffdf7", fg="#46534f", font=("Microsoft YaHei UI", 10)).pack(side="left", padx=7)

        buttons = tk.Frame(panel, bg="#fffdf7")
        buttons.pack(fill="x")
        self.start_button = tk.Button(
            buttons, text="启动服务", command=self.start_service, bg="#124e43", fg="white",
            activebackground="#0b3e35", activeforeground="white", relief="flat",
            cursor="hand2", font=("Microsoft YaHei UI", 10, "bold"), padx=28, pady=10,
        )
        self.start_button.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.stop_button = tk.Button(
            buttons, text="关闭服务", command=self.stop_service, bg="#e8e9e3", fg="#59635f",
            activebackground="#dcded7", relief="flat", cursor="hand2",
            font=("Microsoft YaHei UI", 10, "bold"), padx=28, pady=10, state="disabled",
        )
        self.stop_button.pack(side="left", fill="x", expand=True, padx=(6, 0))

    def start_service(self) -> None:
        try:
            self.service.start()
        except OSError as exc:
            messagebox.showerror("启动失败", f"端口 8000 无法使用。\n\n{exc}", parent=self.root)
            return
        self.status.set("服务运行中  ·  监听 0.0.0.0:8000")
        self.indicator.configure(fg="#50a369")
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")

    def stop_service(self) -> None:
        self.stop_button.configure(state="disabled")
        self.status.set("正在关闭服务…")
        self.root.update_idletasks()
        self.service.stop()
        self.status.set("服务已关闭，端口 8000 已释放")
        self.indicator.configure(fg="#a5ada9")
        self.start_button.configure(state="normal")

    def exit_app(self) -> None:
        self.service.stop()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    Launcher(root)
    root.mainloop()


if __name__ == "__main__":
    main()
