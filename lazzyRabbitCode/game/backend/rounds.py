import json
import random
from datetime import datetime, timedelta, timezone
from common.core import encode, endpoint, flag, ident, integer, need, payload
from common.models import STAGES, question, rules


def day_key(ms):
    return datetime.fromtimestamp(ms / 1000, timezone(timedelta(hours=8))).date()


def decode_round(row):
    if row:
        for key in ("rules", "cards", "answers"):
            row[key] = json.loads(row[key])
    return row


def per_day(db, uid, t):
    row = db.one(
        "SELECT used FROM $quota WHERE uid=%s AND day_key=%s", (uid, day_key(t))
    )
    return row["used"] if row else 0


def finish(db, u, r, status, t):
    if r["status"] != "active":
        return
    if status == "complete":
        passed = (
            r["answered"] == len(r["cards"])
            and r["correct"] + r["used"] >= r["rules"]["need"]
        )
        status = "passed" if passed else "failed"
    r.update(status=status, finished=min(t, r["deadline"]))
    db.run(
        "UPDATE $rounds SET status=%s,finished=%s,active_uid=NULL WHERE id=%s",
        (status, r["finished"], r["id"]),
    )
    if status == "passed" and not r["practice"]:
        # All state changes share the user row lock and transaction.
        db.run("INSERT INTO $clear VALUES(%s,%s,%s)", (u["id"], r["stage"], r["id"]))
        db.run("UPDATE $users SET clears=clears+1 WHERE id=%s", (u["id"],))
        u["clears"] += 1
        amount = r["rules"]["reward"]
        if amount:
            db.run(
                "INSERT INTO $rewards VALUES(%s,%s,%s,%s,%s,'queued',%s,%s,'',%s)",
                (
                    r["id"],
                    u["id"],
                    r["stage"],
                    u["yz_account"],
                    amount,
                    t,
                    t,
                    encode([{"state": "queued", "t": t}]),
                ),
            )


def active(db, u):
    r = decode_round(
        db.one("SELECT * FROM $rounds WHERE active_uid=%s FOR UPDATE", (u["id"],))
    )
    if r and db.now() >= r["deadline"]:
        finish(db, u, r, "timeout", r["deadline"])
        return None
    return r


def can_shield(u, r):
    a = r["answers"][-1] if len(r["answers"]) > r["pos"] else None
    return bool(
        a
        and not a["ok"]
        and not a["shield"]
        and not r["practice"]
        and r["rules"]["shield"]
        and u["stock"] > 0
        and r["used"] < min(r["rules"]["cap"], r["rules"]["need"] - 1)
    )


def view(db, u, r):
    out = {
        k: r[k]
        for k in (
            "id",
            "stage",
            "status",
            "practice",
            "pos",
            "correct",
            "used",
            "answered",
            "started",
            "deadline",
            "finished",
            "rules",
        )
    }
    out.update(total=len(r["cards"]), server_now=db.now())
    if r["status"] == "active":
        q = r["cards"][r["pos"]]
        out["question"] = {k: q[k] for k in ("stem", "opts")}
        a = r["answers"][r["pos"]] if r["answered"] > r["pos"] else None
        if a is not None:
            out["feedback"] = dict(a, key=q["key"], why=q["why"])
        out["can_shield"] = can_shield(u, r)
    else:
        out["review"] = [
            dict(
                stem=q["stem"],
                opts=q["opts"],
                key=q["key"],
                why=q["why"],
                answer=r["answers"][i] if i < r["answered"] else None,
            )
            for i, q in enumerate(r["cards"])
        ]
        out["reward"] = db.one(
            "SELECT amount,state FROM $rewards WHERE id=%s", (r["id"],)
        )
    return out


def routes(app):
    @app.post("/api/rounds")
    @endpoint("player", True)
    def start(db, u):
        b = payload()
        stage = integer(b, "stage", 1, len(STAGES))
        practice = flag(b, "practice")
        r = active(db, u)
        if r:
            need(
                (stage, practice) == (r["stage"], bool(r["practice"])),
                "请先完成当前挑战",
                409,
            )
            return view(db, u, r)
        cfg = rules(db)
        need(stage <= u["clears"] + 1, "关卡尚未解锁", 403)
        t = db.now()
        if not practice:
            need(u["member"], "正式挑战需要店铺会员", 403)
            need(stage == u["clears"] + 1, "已通关关卡可选择练习", 409)
            need(per_day(db, u["id"], t) < cfg["daily"], "今日正式挑战次数已用完", 409)
        pool = db.all(
            "SELECT q.*,s.seen FROM $questions q LEFT JOIN $seen s ON q.id=s.qid AND s.uid=%s "
            "WHERE q.stage=%s AND q.live=1",
            (u["id"], stage),
        )
        need(len(pool) >= cfg["count"], "本关题库暂时不足", 409)
        random.SystemRandom().shuffle(pool)
        pool.sort(key=lambda q: q["seen"] or 0)
        cards = []
        for row in pool[: cfg["count"]]:
            q = question(row)
            order = random.SystemRandom().sample(range(len(q["opts"])), len(q["opts"]))
            q["opts"] = [q["opts"][i] for i in order]
            q["key"] = order.index(q["key"])
            cards.append(q)
            db.run(
                "INSERT INTO $seen VALUES(%s,%s,%s) ON DUPLICATE KEY UPDATE seen=VALUES(seen)",
                (u["id"], q["id"], t),
            )
        if not practice:
            db.run(
                "INSERT INTO $quota VALUES(%s,%s,1) ON DUPLICATE KEY UPDATE used=used+1",
                (u["id"], day_key(t)),
            )
        rid = ident()
        db.run(
            "INSERT INTO $rounds(id,uid,stage,practice,status,active_uid,started,deadline,rules,cards,answers) "
            "VALUES(%s,%s,%s,%s,'active',%s,%s,%s,%s,%s,'[]')",
            (
                rid,
                u["id"],
                stage,
                practice,
                u["id"],
                t,
                t + cfg["seconds"] * 1000,
                encode(cfg),
                encode(cards),
            ),
        )
        return view(
            db, u, decode_round(db.one("SELECT * FROM $rounds WHERE id=%s", (rid,)))
        )

    def fetch(db, u, rid):
        r = decode_round(
            db.one(
                "SELECT * FROM $rounds WHERE id=%s AND uid=%s FOR UPDATE",
                (rid, u["id"]),
            )
        )
        need(r, "找不到挑战", 404)
        if r["status"] == "active" and db.now() >= r["deadline"]:
            finish(db, u, r, "timeout", r["deadline"])
        return r

    @app.get("/api/rounds/<rid>")
    @endpoint("player")
    def get(db, u, rid):
        return view(db, u, fetch(db, u, rid))

    @app.post("/api/rounds/<rid>/<action>")
    @endpoint("player", True)
    def change(db, u, rid, action):
        need(action in ("answer", "shield", "next"), "动作不存在", 404)
        r = fetch(db, u, rid)
        if r["status"] != "active":
            return view(db, u, r)
        b = payload()
        i = integer(b, "pos", 0, len(r["cards"]) - 1)
        need(i == r["pos"], "题位已改变", 409)
        q = r["cards"][i]
        last = i + 1 == len(r["cards"])
        t = db.now()
        if t >= r["deadline"]:
            finish(db, u, r, "timeout", t)
            return view(db, u, r)
        settle = False
        if action == "answer":
            need(r["answered"] == i, "本题已经作答", 409)
            choice = integer(b, "choice", 0, len(q["opts"]) - 1)
            ok = choice == q["key"]
            r["answers"].append(dict(choice=choice, ok=ok, shield=False))
            r["correct"] += int(ok)
            r["answered"] += 1
            if not ok:
                db.run(
                    "INSERT INTO $wrong VALUES(%s,%s,1,0,%s,%s) ON DUPLICATE KEY UPDATE misses=misses+1,"
                    "mastered=0,card=VALUES(card),changed=VALUES(changed)",
                    (u["id"], q["id"], encode(q), t),
                )
            rescue = r["correct"] + r["used"] == r["rules"]["need"] - 1 and can_shield(
                u, r
            )
            settle = last and not rescue
        elif action == "shield":
            need(can_shield(u, r), "当前无法使用护符", 409)
            db.run(
                "UPDATE $users SET stock=stock-1 WHERE id=%s AND stock>0", (u["id"],)
            )
            u["stock"] -= 1
            r["answers"][i]["shield"] = True
            r["used"] += 1
            settle = last
        else:
            need(r["answered"] == i + 1, "请先确认答案", 409)
            if last:
                settle = True
            else:
                r["pos"] += 1
        db.run(
            "UPDATE $rounds SET pos=%s,answered=%s,correct=%s,used=%s,answers=%s WHERE id=%s",
            (
                r["pos"],
                r["answered"],
                r["correct"],
                r["used"],
                encode(r["answers"]),
                rid,
            ),
        )
        if settle:
            finish(db, u, r, "complete", t)
        return view(db, u, r)
