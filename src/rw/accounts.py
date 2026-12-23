import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select

from rw.config import settings
from rw.db import ROLES, Audit, LoginSession, User

COST = {"n": 2**14, "r": 8, "p": 1}


class TooManyTries(Exception):
    pass


def now():
    return datetime.now(timezone.utc)


def stamp(moment):
    return moment.isoformat(timespec="seconds")


def scramble(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, **COST).hex()


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def record(db, actor, action, **detail):
    db.add(Audit(at=stamp(now()), actor=actor, action=action, detail=detail))


def add_user(db, username, password, role):
    if len(password) < 12:
        raise LookupError("รหัสผ่านต้องยาวอย่างน้อย 12 ตัวอักษร")
    if role not in ROLES:
        raise LookupError(f"ไม่รู้จักสิทธิ์ {role}")
    if db.scalar(select(User).where(User.username == username)):
        raise LookupError(f"มีผู้ใช้ {username} อยู่แล้ว")
    salt = secrets.token_bytes(16)
    made = User(username=username, password_hash=f"{salt.hex()}${scramble(password, salt)}", role=role)
    db.add(made)
    record(db, username, "user_added", role=role)
    db.commit()
    return made


def login(db, username, password):
    user = db.scalar(select(User).where(User.username == username))
    actor = user.username if user else "unknown"
    since = stamp(now() - timedelta(minutes=settings()["login_wait_minutes"]))
    tries = db.scalar(select(func.count()).select_from(Audit).where(Audit.actor == actor, Audit.action == "login_failed", Audit.at > since))
    if tries >= settings()["login_tries"]:
        raise TooManyTries
    salt, _, kept = (user.password_hash if user else f"{'00' * 16}$").partition("$")
    if not hmac.compare_digest(scramble(password, bytes.fromhex(salt)), kept):
        record(db, actor, "login_failed")
        db.commit()
        return None
    token = secrets.token_urlsafe(32)
    db.execute(delete(LoginSession).where(LoginSession.expires_at < stamp(now())))
    db.add(LoginSession(token_hash=digest(token), user_id=user.id, csrf=secrets.token_urlsafe(32), expires_at=stamp(now() + timedelta(hours=settings()["session_hours"]))))
    record(db, actor, "login")
    db.commit()
    return token


def current(db, token):
    if not token:
        return None
    found = db.execute(select(User, LoginSession).join(LoginSession, LoginSession.user_id == User.id).where(LoginSession.token_hash == digest(token), LoginSession.expires_at > stamp(now()))).first()
    return {"id": found[0].id, "name": found[0].username, "role": found[0].role, "csrf": found[1].csrf} if found else None


def logout(db, token):
    db.execute(delete(LoginSession).where(LoginSession.token_hash == digest(token or "")))
    db.commit()
