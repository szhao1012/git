"""baocheapp MySQL connection; secrets are read from an adjacent .env file or environment."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _app_dir() -> Path:
    return Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent


def _load_dotenv() -> None:
    app_dir = _app_dir()
    candidates = [app_dir / ".env", app_dir.parent / ".env"]
    env_path = next((path for path in candidates if path.is_file()), None)
    if env_path is None:
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"\''))


_load_dotenv()

DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = int(os.getenv("DB_PORT", "13306"))
DB_NAME = os.getenv("DB_NAME", "baocheapp")
DB_USER = os.getenv("DB_USER", "baocheapp_app")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_CHARSET = "utf8mb4"
DB_SSH_TUNNEL = os.getenv("DB_SSH_TUNNEL", "0").lower() in ("1", "true", "yes")
SSH_HOST = os.getenv("DB_SSH_HOST", "110.42.207.148")
SSH_USER = os.getenv("DB_SSH_USER", "ubuntu")
SSH_KEY = os.path.expanduser(os.getenv("DB_SSH_KEY", "~/.ssh/zcxazyw.pem"))
_tunnel = None


def _ensure_tunnel() -> int:
    global _tunnel
    if _tunnel is not None and _tunnel.is_active:
        return _tunnel.local_bind_port
    try:
        from sshtunnel import SSHTunnelForwarder
    except ImportError as exc:
        raise RuntimeError("数据库 SSH 隧道依赖未安装，请安装 requirements.txt 中的依赖。") from exc
    if not Path(SSH_KEY).is_file():
        raise RuntimeError("找不到数据库 SSH 私钥，请检查 DB_SSH_KEY 配置。")
    _tunnel = SSHTunnelForwarder(
        (SSH_HOST, 22), ssh_username=SSH_USER, ssh_pkey=SSH_KEY,
        allow_agent=False, host_pkey_directories=None,
        remote_bind_address=("127.0.0.1", 3306),
        local_bind_address=("127.0.0.1", 0),
    )
    _tunnel.start()
    return _tunnel.local_bind_port


def get_connection():
    if not DB_PASSWORD:
        raise RuntimeError("未配置数据库密码，请在程序目录 .env 中设置 DB_PASSWORD。")
    port = _ensure_tunnel() if DB_SSH_TUNNEL else DB_PORT
    import pymysql
    return pymysql.connect(
        host="127.0.0.1" if DB_SSH_TUNNEL else DB_HOST,
        port=port, user=DB_USER, password=DB_PASSWORD, database=DB_NAME,
        charset=DB_CHARSET, autocommit=True, connect_timeout=12,
        cursorclass=pymysql.cursors.DictCursor,
    )


def close_tunnel() -> None:
    global _tunnel
    if _tunnel is not None:
        try:
            _tunnel.stop()
        finally:
            _tunnel = None
