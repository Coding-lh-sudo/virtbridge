"""认证与 RBAC：argon2id 口令哈希，角色 viewer / operator / admin。"""
from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import User

ROLES = ("viewer", "operator", "admin")
ROLE_RANK = {"viewer": 1, "operator": 2, "admin": 3}

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    if len(password) < 8:
        raise ValueError("口令至少 8 位")
    return _hasher.hash(password)


def verify_password(pw_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(pw_hash, password)
    except VerifyMismatchError:
        return False


def create_user(db: Session, username: str, password: str,
                role: str = "viewer") -> User:
    if role not in ROLES:
        raise ValueError(f"未知角色: {role}")
    if not username or not username.replace("_", "").replace("-", "").isalnum():
        raise ValueError("用户名只能包含字母数字下划线连字符")
    existing = db.scalar(select(User).where(User.username == username))
    if existing is not None:
        raise ValueError(f"用户已存在: {username}")
    user = User(username=username, pw_hash=hash_password(password), role=role)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def authenticate(db: Session, username: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.username == username))
    if user is None or user.disabled:
        return None
    if not verify_password(user.pw_hash, password):
        return None
    return user


def has_role(user: User, minimum: str) -> bool:
    return ROLE_RANK.get(user.role, 0) >= ROLE_RANK[minimum]
