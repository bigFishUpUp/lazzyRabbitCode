import argparse
import getpass
import json
import os
from werkzeug.security import generate_password_hash
from .core import ROOT, PREFIX, encode, ident, transaction

from .customize import DEFAULT_LEVELS
from .ai_catalog import DEFAULT_PRODUCT

DEFAULTS = dict(
    study=5, count=5, seconds=180, need=4, daily=1, reward=50, shield=True, cap=1
)


def initialize(admin_password=None):
    with transaction() as db:
        lock = "lazy-init-" + PREFIX
        if db.one("SELECT GET_LOCK(%s,30) AS ok", (lock,))["ok"] != 1:
            raise RuntimeError("另一项初始化仍在执行")
        try:
            for statement in (ROOT / "common/schema.sql").read_text("utf8").split(";"):
                if statement.strip():
                    db.run(statement)
            db.run(
                "INSERT IGNORE INTO $levels VALUES(1,1,%s)", (encode(DEFAULT_LEVELS),)
            )
            db.run(
                "INSERT IGNORE INTO $aiproducts VALUES(1,1,%s)",
                (encode(DEFAULT_PRODUCT),),
            )
            # The marker is written in the same transaction as the seed rows.
            if not db.one("SELECT id FROM $settings WHERE id=1"):
                for row in json.loads((ROOT / "common/seed.json").read_text("utf8")):
                    qid = row.pop("id")
                    stage = row.pop("stage")
                    db.run(
                        "INSERT INTO $questions VALUES(%s,%s,1,1,%s)",
                        (qid, stage, encode(row)),
                    )
                db.run("INSERT INTO $settings VALUES(1,1,%s)", (encode(DEFAULTS),))
                for pos, label in enumerate(("春分知多少", "一起读本草")):
                    db.run(
                        "INSERT INTO $banners VALUES(%s,%s,'',%s,%s,1)",
                        (ident(), label, b"", pos),
                    )
            if admin_password and not db.one("SELECT id FROM $admins LIMIT 1"):
                if len(admin_password) < 12:
                    raise ValueError("管理密码至少 12 个字符")
                db.run(
                    "INSERT INTO $admins(id,login,passhash) VALUES(%s,'admin',%s)",
                    (ident(), generate_password_hash(admin_password)),
                )
            db.conn.commit()
        finally:
            db.run("SELECT RELEASE_LOCK(%s)", (lock,))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--admin", action="store_true")
    args = p.parse_args()
    password = os.environ.get("LAZY_BOOTSTRAP_PASSWORD")
    if args.admin and not password:
        password = getpass.getpass("首次管理员密码: ")
    initialize(password if args.admin else None)
    print("数据库结构及初始数据就绪")
