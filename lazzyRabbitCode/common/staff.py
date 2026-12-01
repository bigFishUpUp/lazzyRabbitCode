"""Local administration for authorized server operators."""

import argparse
import getpass
from werkzeug.security import generate_password_hash
from .core import ident, transaction

ROLES = ("admin", "editor", "support", "finance", "viewer")


def provision(login, password, role):
    if role not in ROLES or not 1 <= len(login) <= 64 or len(password) < 12:
        raise ValueError("账号信息无效，密码至少 12 个字符")
    with transaction() as db:
        old = db.one("SELECT id FROM $admins WHERE login=%s FOR UPDATE", (login,))
        if old:
            if login == "admin" and role != "admin":
                raise ValueError("初始管理员必须保留管理权限")
            db.run(
                "UPDATE $admins SET passhash=%s,role=%s WHERE id=%s",
                (generate_password_hash(password), role, old["id"]),
            )
            db.run("DELETE FROM $tokens WHERE owner=%s AND realm='admin'", (old["id"],))
        else:
            db.run(
                "INSERT INTO $admins(id,login,passhash,role) VALUES(%s,%s,%s,%s)",
                (ident(), login, generate_password_hash(password), role),
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("login")
    parser.add_argument("role", choices=ROLES)
    args = parser.parse_args()
    pw = getpass.getpass("员工新密码：")
    if pw != getpass.getpass("再次输入："):
        raise SystemExit("两次输入不同")
    provision(args.login, pw, args.role)
    print("员工账号已保存，旧会话已撤销")
