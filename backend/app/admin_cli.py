"""账号管理命令行：python -m app.admin_cli user add|list|disable"""
from __future__ import annotations

import argparse
import getpass
import os
import sys

from sqlalchemy import select

from . import auth, db


def _password(provided: str | None) -> str:
    if provided:
        return provided
    env = os.environ.get("VB_USER_PASSWORD")
    if env:
        return env
    p1 = getpass.getpass("密码: ")
    p2 = getpass.getpass("确认密码: ")
    if p1 != p2:
        raise SystemExit("两次输入不一致")
    return p1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="virtbridge-admin")
    sub = parser.add_subparsers(dest="cmd", required=True)
    user = sub.add_parser("user")
    u2 = user.add_subparsers(dest="op", required=True)

    add = u2.add_parser("add")
    add.add_argument("username")
    add.add_argument("--role", choices=auth.ROLES, default="viewer")
    add.add_argument("--password", help="不传则读取 VB_USER_PASSWORD 或交互输入")

    u2.add_parser("list")

    dis = u2.add_parser("disable")
    dis.add_argument("username")

    args = parser.parse_args(argv)
    db.init_db()
    with db.SessionLocal() as session:
        if args.cmd == "user" and args.op == "add":
            try:
                u = auth.create_user(session, args.username,
                                     _password(args.password), args.role)
            except ValueError as e:
                print(f"错误: {e}", file=sys.stderr)
                return 1
            print(f"已创建用户 {u.username} ({u.role})")
        elif args.cmd == "user" and args.op == "list":
            for u in session.scalars(select(db.User).order_by(db.User.id)):
                flag = "disabled" if u.disabled else "active"
                print(f"{u.id}\t{u.username}\t{u.role}\t{flag}")
        elif args.cmd == "user" and args.op == "disable":
            u = session.scalar(select(db.User).where(db.User.username == args.username))
            if u is None:
                print("用户不存在", file=sys.stderr)
                return 1
            u.disabled = True
            session.commit()
            print(f"已禁用 {u.username}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
