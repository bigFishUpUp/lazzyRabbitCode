from .core import encode, integer, need, string
import json

DEFAULT_LEVELS = [
    {"name": name, "answers": count}
    for name, count in (
        ("初学者", 0),
        ("识草人", 5),
        ("节令通", 15),
        ("典籍达人", 30),
        ("本草研习者", 60),
        ("学堂博学者", 120),
        ("中医知识达人", 250),
    )
]


def levels(db, lock=False):
    row = db.one("SELECT * FROM $levels WHERE id=1" + (" FOR UPDATE" if lock else ""))
    return {"revision": row["revision"], "items": json.loads(row["body"])}


def save_levels(db, data):
    rev = levels(db, True)["revision"]
    need(data.get("revision") == rev, "等级已修改，请刷新", 409)
    rows = data.get("items")
    need(isinstance(rows, list) and 2 <= len(rows) <= 30, "请设置 2 至 30 个等级")
    items = []
    last = -1
    for row in rows:
        need(isinstance(row, dict), "等级格式无效")
        count = integer(row, "answers", 0, 1000000)
        need(count > last and (items or count == 0), "首级须为 0，后续门槛须递增")
        items.append({"name": string(row, "name", 24), "answers": count})
        last = count
    need(len({r["name"] for r in items}) == len(items), "等级名称不能重复")
    db.run(
        "UPDATE $levels SET revision=revision+1,body=%s WHERE id=1", (encode(items),)
    )
    return levels(db)


def level_progress(items, answers):
    idx = max(i for i, row in enumerate(items) if row["answers"] <= answers)
    current = items[idx]
    upcoming = items[idx + 1] if idx + 1 < len(items) else None
    return {
        "level": idx + 1,
        "rank": current["name"],
        "progress": {
            "answers": answers,
            "current": current["answers"],
            "next": upcoming,
            "items": items,
        },
    }


def entry_cards(db):
    return {
        row["slot"]: row["version"]
        for row in db.all("SELECT slot,version FROM $entrycards")
    }
