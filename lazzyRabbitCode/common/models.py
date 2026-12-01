import json
from .core import flag, integer, need, string

STAGES = ["识字入门", "节令拾趣", "典籍寻踪"]
RANKS = ["初学者", "识草人", "节令通", "典籍达人"]
RATINGS = {"again": 1, "maybe": 3, "know": 7}


def rules(db, lock=False):
    row = db.one("SELECT * FROM $settings WHERE id=1" + (" FOR UPDATE" if lock else ""))
    return dict(json.loads(row["body"]), revision=row["revision"])


def rule_input(b):
    bounds = {
        "study": (1, 30),
        "count": (1, 30),
        "seconds": (5, 1800),
        "need": (1, 30),
        "daily": (1, 30),
        "reward": (0, 10000),
        "cap": (1, 30),
    }
    out = {k: integer(b, k, *limits) for k, limits in bounds.items()}
    out["shield"] = flag(b, "shield")
    need(out["need"] <= out["count"], "门槛不能超过题量")
    return out


def question(row):
    return dict(
        json.loads(row["body"]),
        id=row["id"],
        stage=row["stage"],
        live=bool(row["live"]),
        rev=row["revision"],
    )


def question_input(b):
    data = {
        k: string(b, k, limit, k in ("py", "lead", "extra"))
        for k, limit in (
            ("title", 48),
            ("theme", 40),
            ("py", 100),
            ("lead", 180),
            ("extra", 600),
            ("stem", 1200),
            ("why", 1200),
        )
    }
    opts = b.get("opts")
    need(
        isinstance(opts, list)
        and len(opts) == 3
        and all(isinstance(x, str) and 0 < len(x.strip()) <= 180 for x in opts),
        "请填写三个选项",
    )
    data["opts"] = [x.strip() for x in opts]
    need(len(set(data["opts"])) == 3, "选项不能重复")
    data["key"] = integer(b, "key", 0, 2)
    return data


def check_capacity(db, count):
    totals = db.all(
        "SELECT stage,COUNT(*) AS n FROM $questions WHERE live=1 GROUP BY stage"
    )
    need(
        len(totals) == len(STAGES) and all(r["n"] >= count for r in totals),
        "上架题量不足，请先补题",
    )


def card(q):
    return {
        k: q[k]
        for k in ("id", "stage", "rev", "theme", "title", "py", "lead", "extra", "why")
    }


def banners(db, live=True):
    return db.all(
        "SELECT id,title,pos,live,(mime<>'') AS has_photo FROM $banners "
        + ("WHERE live=1 " if live else "")
        + "ORDER BY pos,id"
    )


def banner_bytes(db, id, live):
    return db.one(
        "SELECT mime,photo FROM $banners WHERE id=%s AND mime<>''"
        + (" AND live=1" if live else ""),
        (id,),
    )
