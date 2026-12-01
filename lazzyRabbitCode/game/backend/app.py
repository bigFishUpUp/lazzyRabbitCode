import json
import random
from flask import Response, request
from common.auth import auth_routes
from common.core import (
    CONFIG,
    application,
    encode,
    endpoint,
    flag,
    ident,
    integer,
    need,
    payload,
    string,
    transaction,
)
from common.customize import entry_cards, level_progress, levels
from common.models import (
    DEFAULT_BANNER_SECONDS,
    RATINGS,
    STAGES,
    banner_bytes,
    banners,
    card,
    question,
    rules,
)
from . import ai, rounds

app = application("game")
auth_routes(app, "player")
rounds.routes(app)
ai.routes(app)


@app.get("/api/public")
def public():
    with transaction() as db:
        config = rules(db)
        return {
            "banners": banners(db),
            "banner_seconds": config.get("banner_seconds", DEFAULT_BANNER_SECONDS),
            "entry_cards": entry_cards(db),
            "rules": config,
            "stages": STAGES,
            "login_url": CONFIG.get("login_url", ""),
        }


@app.get("/api/entry-media/<slot>/<version>")
def entry_media(slot, version):
    with transaction() as db:
        row = db.one(
            "SELECT photo FROM $entrycards WHERE slot=%s AND version=%s",
            (slot, version),
        )
        need(row, "图片不存在", 404)
    return Response(row["photo"], mimetype="image/jpeg")


@app.get("/api/media/<bid>")
def media(bid):
    with transaction() as db:
        row = banner_bytes(db, bid, True)
        need(row, "图片不存在", 404)
        return Response(row["photo"], mimetype=row["mime"])


@app.get("/api/me")
@endpoint("player")
def me(db, u):
    r = rounds.active(db, u)
    uid = u["id"]
    stats = db.one(
        "SELECT COUNT(CASE WHEN status<>'active' THEN 1 END) AS games,COALESCE(SUM(answered),0) AS answers FROM $rounds WHERE uid=%s",
        (uid,),
    )
    stats["learned"] = db.one(
        "SELECT COUNT(*) AS n FROM $marks WHERE uid=%s AND rating IS NOT NULL", (uid,)
    )["n"]
    stats["points"] = int(
        db.one(
            "SELECT COALESCE(SUM(amount),0) AS n FROM $rewards WHERE uid=%s AND state='sent'",
            (uid,),
        )["n"]
    )
    return dict(
        id=uid,
        name=u["name"],
        login=u["login"],
        member=bool(u["member"]),
        stock=u["stock"],
        clears=u["clears"],
        **level_progress(levels(db)["items"], int(stats["answers"])),
        open_stage=min(len(STAGES), u["clears"] + 1),
        stats=stats,
        active=r["id"] if r else None,
        daily_used=rounds.per_day(db, uid, db.now()),
    )


@app.get("/api/library")
@endpoint("player")
def library(db, u):
    rows = db.all(
        "SELECT q.*,m.rating,m.favorite FROM $questions q LEFT JOIN $marks m ON m.uid=%s AND m.qid=q.id "
        "WHERE q.live=1 ORDER BY q.stage,q.id",
        (u["id"],),
    )
    out = []
    for row in rows:
        q = question(row)
        available = q["stage"] <= u["clears"] + 1
        visible = (
            card(q)
            if available
            else {k: q[k] for k in ("id", "theme", "stage", "title")}
        )
        out.append(
            dict(
                visible,
                available=available,
                rating=row["rating"],
                favorite=bool(row["favorite"]),
            )
        )
    return {"items": out}


@app.post("/api/favorites/<qid>")
@endpoint("player", True)
def favorite(db, u, qid):
    val = flag(payload(), "favorite")
    need(
        db.one(
            "SELECT id FROM $questions WHERE id=%s AND live=1 AND stage<=%s",
            (qid, u["clears"] + 1),
        ),
        "卡片不可用",
        404,
    )
    db.run(
        "INSERT INTO $marks(uid,qid,favorite) VALUES(%s,%s,%s) ON DUPLICATE KEY UPDATE favorite=VALUES(favorite)",
        (u["id"], qid, val),
    )
    return {"favorite": val}


def study_view(db, u, s):
    cards = json.loads(s["cards"])
    pos = s["pos"]
    out = dict(
        batch=s["batch"],
        pos=pos,
        total=len(cards),
        done=pos == len(cards),
        back=bool(s["flipped"]),
    )
    if out["done"]:
        out["summary"] = [
            dict(title=q["title"], rating=v)
            for q, v in zip(cards, json.loads(s["ratings"]))
        ]
    else:
        q = cards[pos]
        mark = db.one(
            "SELECT favorite FROM $marks WHERE uid=%s AND qid=%s", (u["id"], q["id"])
        )
        out.update(card=q, favorite=bool(mark and mark["favorite"]))
    return out


@app.post("/api/study")
@endpoint("player", True)
def study(db, u):
    b = payload()
    s = db.one("SELECT * FROM $study WHERE uid=%s", (u["id"],))
    if s:
        state = study_view(db, u, s)
        if not state["done"] or not b.get("new"):
            return state
    pool = db.all(
        "SELECT q.*,m.due FROM $questions q LEFT JOIN $marks m ON m.uid=%s AND m.qid=q.id "
        "WHERE live=1 AND stage<=%s",
        (u["id"], u["clears"] + 1),
    )
    need(pool, "暂无上架知识卡", 409)
    now = db.now()
    random.SystemRandom().shuffle(pool)
    pool.sort(
        key=lambda x: (
            1 if x["due"] is None else 0 if x["due"] <= now else 2,
            x["due"] or 0,
            x["id"] != "K05",
        )
    )
    cards = [card(question(row)) for row in pool[: rules(db)["study"]]]
    db.run(
        "INSERT INTO $study VALUES(%s,%s,0,0,%s,'[]') ON DUPLICATE KEY UPDATE batch=VALUES(batch),"
        "pos=0,flipped=0,cards=VALUES(cards),ratings='[]'",
        (u["id"], ident(), encode(cards)),
    )
    return study_view(db, u, db.one("SELECT * FROM $study WHERE uid=%s", (u["id"],)))


@app.post("/api/study/<action>")
@endpoint("player", True)
def study_change(db, u, action):
    s = db.one("SELECT * FROM $study WHERE uid=%s", (u["id"],))
    b = payload()
    need(
        s and b.get("batch") == s["batch"] and b.get("pos") == s["pos"],
        "学习进度已更新",
        409,
    )
    cards = json.loads(s["cards"])
    need(s["pos"] < len(cards), "本组已完成", 409)
    if action == "face":
        s["flipped"] = flag(b, "back")
    elif action == "rate":
        rating = string(b, "rating", 10)
        need(s["flipped"] and rating in RATINGS, "请先翻开当前卡片", 409)
        q = cards[s["pos"]]
        due = db.now() + RATINGS[rating] * 86400000
        db.run(
            "INSERT INTO $marks(uid,qid,rating,due) VALUES(%s,%s,%s,%s) ON DUPLICATE KEY UPDATE "
            "rating=VALUES(rating),due=VALUES(due)",
            (u["id"], q["id"], rating, due),
        )
        s["ratings"] = encode(json.loads(s["ratings"]) + [rating])
        s["pos"] += 1
        s["flipped"] = False
    else:
        need(False, "动作不存在", 404)
    db.run(
        "UPDATE $study SET pos=%s,flipped=%s,ratings=%s WHERE uid=%s",
        (s["pos"], s["flipped"], s["ratings"], u["id"]),
    )
    return study_view(db, u, s)


@app.get("/api/history")
@endpoint("player")
def history(db, u):
    rounds.active(db, u)
    page = max(0, min(request.args.get("page", 0, type=int), 100000))
    return {
        "items": db.all(
            "SELECT id,stage,practice,status,started,correct,answered,used FROM $rounds "
            "WHERE uid=%s ORDER BY started DESC,id LIMIT 50 OFFSET %s",
            (u["id"], page * 50),
        )
    }


@app.get("/api/wrong")
@endpoint("player")
def wrong(db, u):
    rows = db.all(
        "SELECT qid,misses,mastered,card FROM $wrong WHERE uid=%s ORDER BY changed DESC",
        (u["id"],),
    )
    for row in rows:
        q = json.loads(row.pop("card"))
        row.update(title=q["title"], stem=q["stem"], opts=q["opts"])
    return {"items": rows}


@app.post("/api/wrong/<qid>")
@endpoint("player", True)
def review(db, u, qid):
    row = db.one("SELECT card FROM $wrong WHERE uid=%s AND qid=%s", (u["id"], qid))
    need(row, "未找到错题", 404)
    q = json.loads(row["card"])
    choice = integer(payload(), "choice", 0, len(q["opts"]) - 1)
    ok = choice == q["key"]
    db.run("UPDATE $wrong SET mastered=%s WHERE uid=%s AND qid=%s", (ok, u["id"], qid))
    return dict(ok=ok, key=q["key"], why=q["why"])


@app.get("/api/rewards")
@endpoint("player")
def rewards(db, u):
    rows = db.all(
        "SELECT id,stage,amount,state,created,events FROM $rewards WHERE uid=%s ORDER BY created DESC",
        (u["id"],),
    )
    for r in rows:
        r["events"] = json.loads(r["events"])
    confirmed = sum(row["amount"] for row in rows if row["state"] == "sent")
    return {"items": rows, "confirmed": confirmed}
