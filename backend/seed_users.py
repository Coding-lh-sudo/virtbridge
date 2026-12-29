"""初始化演示账号 admin / viewer。

密码从环境变量读取（VB_ADMIN_PASSWORD / VB_VIEWER_PASSWORD），未设置则交互输入，
不写死在代码或仓库里。
"""
from __future__ import annotations

import getpass
import os
import sys

from sqlalchemy import select

from app import auth, db


def _get_password(env_name: str, prompt: str) -> str:
    val = os.environ.get(env_name)
    if val:
        return val
    return getpass.getpass(prompt)


def main() -> int:
    db.init_db()
    accounts = [
        ("admin", "admin", "VB_ADMIN_PASSWORD", "admin 密码: "),
        ("viewer", "viewer", "VB_VIEWER_PASSWORD", "viewer 密码: "),
    ]
    with db.SessionLocal() as session:
        for username, role, env_name, prompt in accounts:
            if session.scalar(select(db.User).where(db.User.username == username)):
                print(f"跳过已存在用户 {username}")
                continue
            pw = _get_password(env_name, prompt)
            auth.create_user(session, username, pw, role)
            print(f"已创建 {username} ({role})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
