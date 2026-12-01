import base64
import hashlib
import hmac
import json
from flask import request
from werkzeug.security import check_password_hash
from .core import (
    CONFIG,
    Problem,
    digest,
    endpoint,
    ident,
    need,
    payload,
    string,
    throttle,
    token,
    transaction,
)


def auth_routes(app, realm):
    table = "$admins" if realm == "admin" else "$users"

    @app.post("/api/login")
    def login():
        b = payload()
        name = string(b, "login", 64)
        password = string(b, "password", 256)
        throttle(realm + ":" + request.remote_addr)
        throttle(realm + ":" + name)
        with transaction() as db:
            row = db.one("SELECT * FROM " + table + " WHERE login=%s", (name,))
            need(
                row
                and row["passhash"]
                and check_password_hash(row["passhash"], password),
                "账号或密码错误",
                401,
            )
            return {"token": token(db, realm, row["id"]), "name": row.get("name", name)}

    @app.post("/api/logout")
    @endpoint(realm)
    def logout(db, user):
        db.run(
            "DELETE FROM $tokens WHERE digest=%s",
            (digest(request.headers["Authorization"][7:]),),
        )
        return {"ok": True}

    if realm == "admin":
        return

    @app.post("/api/guest")
    def guest():
        throttle("guest:" + request.remote_addr, 90)
        with transaction() as db:
            uid = ident()
            db.run(
                "INSERT INTO $users(id,name,created) VALUES(%s,%s,%s)",
                (uid, "访客" + uid[:4], db.now()),
            )
            return {"token": token(db, "player", uid)}

    @app.post("/api/exchange")
    def exchange():
        # The merchant's trusted server signs verified buyer identity, never the H5.
        secret = CONFIG.get("login_bridge_secret", "")
        need(len(secret) >= 32, "店铺登录对接尚未配置", 503)
        ticket = string(payload(), "ticket", 4096)
        try:
            raw, sig = ticket.split(".")
            valid = hmac.compare_digest(
                hmac.new(secret.encode(), raw.encode(), hashlib.sha256).hexdigest(), sig
            )
            need(valid, "无效登录票据", 401)
            claims = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
            need(isinstance(claims, dict), "票据格式错误", 401)
        except (ValueError, UnicodeError):
            raise Problem("无效登录票据", 401)
        account = string(claims, "account", 128)
        nonce = string(claims, "nonce", 128)
        name = string(claims, "name", 60)
        shop = CONFIG["youzan"]["shop_id"]
        need(
            shop and claims.get("shop") == shop and type(claims.get("member")) is bool,
            "票据店铺或会员身份错误",
            401,
        )
        with transaction() as db:
            now = db.now()
            need(
                type(claims.get("exp")) is int and now < claims["exp"] <= now + 120000,
                "登录票据已过期",
                401,
            )
            db.run("INSERT INTO $tickets VALUES(%s,%s)", (digest(nonce), claims["exp"]))
            db.run(
                "INSERT INTO $users(id,name,member,yz_account,created) VALUES(%s,%s,%s,%s,%s) "
                "ON DUPLICATE KEY UPDATE name=VALUES(name),member=VALUES(member)",
                (ident(), name, claims["member"], account, now),
            )
            uid = db.one("SELECT id FROM $users WHERE yz_account=%s", (account,))["id"]
            return {"token": token(db, "player", uid)}
