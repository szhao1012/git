"""Authentication and account operations for the baocheapp users table."""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
from typing import Any

import pymysql

from db import get_connection

ITERATIONS = 260_000
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
PHONE_RE = re.compile(r"^\d{11}$")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)
    return "pbkdf2_sha256${}${}${}".format(
        ITERATIONS, base64.b64encode(salt).decode("ascii"), base64.b64encode(digest).decode("ascii")
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt_text, digest_text = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        rounds = int(iterations)
        if not 100_000 <= rounds <= 2_000_000:
            return False
        salt = base64.b64decode(salt_text, validate=True)
        expected = base64.b64decode(digest_text, validate=True)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


# Keep the invalid-account path close to the valid-account PBKDF2 cost.
DUMMY_PASSWORD_HASH = hash_password("not-a-real-password")


def public_user(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": int(row["id"]), "username": row["username"],
        "real_name": row.get("real_name") or "", "phone": row.get("phone") or "",
        "email": row.get("email") or "", "is_active": bool(row["is_active"]),
        "is_super": bool(row["is_super"]),
        "registered_at": row.get("registered_at").isoformat(sep=" ") if row.get("registered_at") else "",
    }


def login(account: str, password: str, login_type: str, admin_login: bool) -> tuple[dict[str, Any] | None, str | None]:
    if login_type not in ("username", "phone"):
        return None, "请选择用户名或手机号登录。"
    column = "username" if login_type == "username" else "phone"
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT * FROM users WHERE `{column}`=%s LIMIT 1", (account,))
            row = cur.fetchone()
    finally:
        conn.close()
    if not row or not verify_password(password, row["password_hash"]):
        if not row:
            verify_password(password, DUMMY_PASSWORD_HASH)
        return None, "账号或密码错误。"
    if not row["is_active"]:
        return None, "账号尚未审核通过或已停用，请联系管理员。"
    if admin_login and not row["is_super"]:
        return None, "该账号不是超级管理员。"
    user = public_user(row)
    return user, None


def register(data: dict[str, Any]) -> str | None:
    username = str(data.get("username", "")).strip()
    real_name = str(data.get("real_name", "")).strip()
    password = str(data.get("password", ""))
    phone = str(data.get("phone", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    if not 2 <= len(username) <= 10:
        return "用户名必须为 2–10 个字符。"
    if not real_name or len(real_name) > 50:
        return "姓名必填，最多 50 个字符。"
    if not 6 <= len(password) <= 20:
        return "密码必须为 6–20 个字符。"
    if not PHONE_RE.fullmatch(phone):
        return "手机号必须是 11 位数字。"
    if len(email) > 120 or not EMAIL_RE.fullmatch(email):
        return "请输入有效的邮箱地址。"
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, real_name, password_hash, phone, email, is_active, is_super) "
                "VALUES (%s, %s, %s, %s, %s, 0, 0)",
                (username, real_name, hash_password(password), phone, email),
            )
        return None
    except pymysql.err.IntegrityError as exc:
        if exc.args and exc.args[0] == 1062:
            return "用户名、手机号或邮箱已被注册，请检查后重试。"
        raise
    finally:
        conn.close()


def get_user(user_id: int) -> dict[str, Any] | None:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM users WHERE id=%s LIMIT 1", (user_id,))
            row = cur.fetchone()
        return public_user(row) if row else None
    finally:
        conn.close()


def update_profile(user_id: int, phone: str, email: str) -> str | None:
    phone, email = phone.strip(), email.strip().lower()
    if not PHONE_RE.fullmatch(phone):
        return "手机号必须是 11 位数字。"
    if len(email) > 120 or not EMAIL_RE.fullmatch(email):
        return "请输入有效的邮箱地址。"
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET phone=%s, email=%s WHERE id=%s", (phone, email, user_id))
        return None
    except pymysql.err.IntegrityError as exc:
        if exc.args and exc.args[0] == 1062:
            return "手机号或邮箱已被其他账号使用。"
        raise
    finally:
        conn.close()


def change_password(user_id: int, old_password: str, new_password: str) -> str | None:
    if not 6 <= len(new_password) <= 20:
        return "新密码必须为 6–20 个字符。"
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT password_hash FROM users WHERE id=%s", (user_id,))
            row = cur.fetchone()
            if not row or not verify_password(old_password, row["password_hash"]):
                return "当前密码不正确。"
            cur.execute("UPDATE users SET password_hash=%s WHERE id=%s", (hash_password(new_password), user_id))
        return None
    finally:
        conn.close()


def list_users() -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM users ORDER BY is_active ASC, registered_at DESC, id DESC")
            rows = cur.fetchall()
        return [public_user(row) for row in rows]
    finally:
        conn.close()


def set_active(admin_id: int, target_id: int, active: bool) -> str | None:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, is_super FROM users WHERE id=%s", (target_id,))
            target = cur.fetchone()
            if not target:
                return "找不到该用户。"
            if target["is_super"]:
                return "不能通过此功能修改超级管理员账号。"
            cur.execute("UPDATE users SET is_active=%s WHERE id=%s", (1 if active else 0, target_id))
        return None
    finally:
        conn.close()


def delete_inactive_user(target_id: int) -> str | None:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM users WHERE id=%s AND is_active=0 AND is_super=0", (target_id,))
            if cur.rowcount == 0:
                return "只能删除未启用的普通账号。"
        return None
    finally:
        conn.close()
