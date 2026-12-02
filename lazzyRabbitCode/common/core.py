import hashlib
import json
import logging
import os
import re
import secrets
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from uuid import UUID, uuid4

import pymysql
from flask import Flask, Response, g, jsonify, request
from pymysql.cursors import DictCursor
from werkzeug.exceptions import HTTPException

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads(
    Path(os.getenv("LAZY_CONFIG", str(ROOT / ".private/config.json"))).read_text(
        "utf-8-sig"
    )
)
PREFIX = CONFIG["table_prefix"]
if not re.fullmatch(r"[a-z][a-z0-9_]{1,24}_", PREFIX):
    raise ValueError("非法数据库表前缀")


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def ident():
    return uuid4().hex


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Problem(Exception):
    def __init__(self, message, status=422):
        super().__init__(message)
        self.status = status


def need(test, message, status=422):
    if not test:
        raise Problem(message, status)


def string(body, key, limit, optional=False):
    v = body.get(key, "" if optional else None)
    need(
        isinstance(v, str) and len(v.strip()) <= limit and (optional or v.strip()),
        "请检查字段 " + key,
    )
    return v.strip()


def integer(body, key, lo, hi):
    v = body.get(key)
    need(type(v) is int and lo <= v <= hi, "数字超出范围 " + key)
    return v


def flag(body, key):
    need(type(body.get(key)) is bool, "开关值不正确 " + key)
    return body[key]


class DB:
    def __init__(self):
        opts = dict(CONFIG["mysql"])
        ca = opts.pop("tls_ca", "")
        if ca:
            opts.update(ssl_ca=ca, ssl_verify_cert=True, ssl_verify_identity=True)
        self.conn = pymysql.connect(
            **opts,
            charset="utf8mb4",
            cursorclass=DictCursor,
            init_command="SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED",
            connect_timeout=7,
            read_timeout=15,
            write_timeout=15,
            autocommit=False,
        )
        self.cur = self.conn.cursor()

    def run(self, sql, args=()):
        sql = re.sub(r"\$([a-z]+)", lambda m: "`" + PREFIX + m[1] + "`", sql)
        return self.cur.execute(sql, args)

    def all(self, sql, args=()):
        self.run(sql, args)
        return self.cur.fetchall()

    def one(self, sql, args=()):
        self.run(sql, args)
        return self.cur.fetchone()

    def now(self):
        return self.one(
            "SELECT CAST(UNIX_TIMESTAMP(CURRENT_TIMESTAMP(3))*1000 AS UNSIGNED) AS t"
        )["t"]


@contextmanager
def transaction():
    db = DB()
    try:
        yield db
        db.conn.commit()
    except BaseException:
        db.conn.rollback()
        raise
    finally:
        db.conn.close()


def payload():
    obj = request.get_json() if request.is_json else {}
    need(isinstance(obj, dict), "需要 JSON 对象")
    return obj


def token(db, realm, owner):
    key = secrets.token_urlsafe(36)
    span = 8 * 3600 if realm == "admin" else 30 * 86400
    db.run(
        "INSERT INTO $tokens VALUES (%s,%s,%s,%s)",
        (digest(key), realm, owner, db.now() + 1000 * span),
    )
    return key


def throttle(subject, maximum=25):
    with transaction() as db:
        now = db.now()
        slot = now // 600000
        bucket = digest(str(slot) + ":" + subject)
        db.run(
            "INSERT INTO $limits VALUES (%s,%s,1) ON DUPLICATE KEY UPDATE hits=hits+1",
            (bucket, (slot + 1) * 600000),
        )
        hits = db.one("SELECT hits FROM $limits WHERE bucket=%s", (bucket,))["hits"]
    need(hits <= maximum, "操作过于频繁，请稍后再试", 429)


def audit(db, actor, action, target="", note=""):
    db.run(
        "INSERT INTO $audit(actor,action,target,note,created) VALUES(%s,%s,%s,%s,%s)",
        (actor, action, target, note, db.now()),
    )


def endpoint(realm, write=False, *, detached=False):
    assert not (write and detached)

    def decorator(fn):
        @wraps(fn)
        def view(**kwargs):
            auth = request.headers.get("Authorization", "")
            need(auth.startswith("Bearer "), "请登录", 401)
            with transaction() as db:
                session = db.one(
                    "SELECT owner FROM $tokens WHERE digest=%s AND realm=%s AND expires>%s",
                    (digest(auth[7:]), realm, db.now()),
                )
                need(session, "登录已过期", 401)
                actor = session["owner"]
                table = "$admins" if realm == "admin" else "$users"
                user = db.one(
                    "SELECT * FROM "
                    + table
                    + " WHERE id=%s"
                    + ("" if detached else " FOR UPDATE"),
                    (actor,),
                )
                need(user, "账户不可用", 401)
                if realm == "admin" and user["role"] != "admin":
                    group = request.path.split("/")[2]
                    roles = {
                        "editor": {
                            "questions",
                            "banners",
                            "config",
                            "dashboard",
                            "entrycards",
                            "levels",
                            "aiproducts",
                        },
                        "support": {"users", "rounds", "dashboard"},
                        "finance": {"rewards", "audit", "dashboard"},
                        "viewer": {
                            "users",
                            "rounds",
                            "questions",
                            "banners",
                            "config",
                            "rewards",
                            "dashboard",
                            "audit",
                            "entrycards",
                            "levels",
                            "aiproducts",
                        },
                    }
                    common = group in ("logout", "staff")
                    allowed = group in roles.get(user["role"], set())
                    if write and (user["role"] in ("support", "viewer")):
                        allowed = False
                    need(common or allowed, "该员工无此操作权限", 403)
                g.actor = actor
                if write:
                    req = request.headers.get("Idempotency-Key", "")
                    try:
                        need(
                            len(req) == 36 and str(UUID(req)) == req.lower(),
                            "无效请求编号",
                        )
                    except (ValueError, TypeError):
                        raise Problem("缺少有效请求编号")
                    fp = digest(
                        request.method
                        + request.path
                        + hashlib.sha256(request.get_data()).hexdigest()
                    )
                    old = db.one(
                        "SELECT fingerprint,result FROM $requests WHERE actor=%s AND request_id=%s",
                        (actor, req),
                    )
                    if old:
                        need(old["fingerprint"] == fp, "请求编号冲突", 409)
                        return jsonify(json.loads(old["result"]))
                result = None if detached else fn(db, user, **kwargs)
                if write:
                    db.run(
                        "INSERT INTO $requests VALUES(%s,%s,%s,%s,%s)",
                        (actor, req, fp, encode(result), db.now()),
                    )
            if detached:
                result = fn(user, **kwargs)
            return result if isinstance(result, Response) else jsonify(result)

        return view

    return decorator


def application(name, static=None):
    app = Flask(name, static_folder=static, static_url_path="/static")
    app.config["MAX_CONTENT_LENGTH"] = 7 * 1024 * 1024

    @app.before_request
    def validate_origin():
        origin = request.headers.get("Origin")
        if origin and request.path.startswith("/api/"):
            allowed = CONFIG["allowed_origins"] if name == "game" else []
            own = request.host_url.rstrip("/")
            need(
                origin in allowed
                or origin == own
                or (
                    name == "workbench"
                    and origin == CONFIG.get("admin_origin", CONFIG["public_origin"])
                ),
                "页面来源未获授权",
                403,
            )

    @app.after_request
    def headers(response):
        origin = request.headers.get("Origin")
        if name == "game" and origin in CONFIG["allowed_origins"]:
            response.headers.update(
                {
                    "Access-Control-Allow-Origin": origin,
                    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
                    "Access-Control-Allow-Headers": "Content-Type, Authorization, Idempotency-Key",
                    "Vary": "Origin",
                }
            )
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        if name == "workbench":
            response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.errorhandler(Exception)
    def errors(exc):
        if isinstance(exc, Problem):
            return jsonify(error=str(exc)), exc.status
        if isinstance(exc, HTTPException):
            return jsonify(error=exc.description), exc.code
        if isinstance(exc, pymysql.IntegrityError):
            return jsonify(error="记录已存在或状态冲突"), 409
        if isinstance(exc, pymysql.OperationalError):
            logging.warning("MySQL error %s", exc.args[0])
            return jsonify(error="数据库暂时不可用，请使用原请求号重试"), 503
        logging.exception("Unhandled request")
        return jsonify(error="服务暂时无法处理请求"), 500

    @app.get("/api/health")
    def health():
        with transaction() as db:
            db.one("SELECT revision FROM $settings WHERE id=1")
        return {"ok": True, "service": name}

    return app
