import logging
import time
from common.core import transaction
from common.points import deliver_one
from .rounds import active


def sweep():
    with transaction() as db:
        ids = db.all(
            "SELECT uid FROM $rounds WHERE status='active' AND deadline<=%s ORDER BY deadline LIMIT 50",
            (db.now(),),
        )
    for row in ids:
        with transaction() as db:
            user = db.one("SELECT * FROM $users WHERE id=%s FOR UPDATE", (row["uid"],))
            active(db, user)
    with transaction() as db:
        t = db.now()
        for table, col, cutoff in (
            ("$tokens", "expires", t),
            ("$limits", "until_ms", t),
            ("$tickets", "expires", t),
            ("$requests", "created", t - 30 * 86400000),
        ):
            db.run(
                "DELETE FROM " + table + " WHERE " + col + "<%s LIMIT 500", (cutoff,)
            )


if __name__ == "__main__":
    last = 0
    while True:
        try:
            deliver_one()
            if time.monotonic() - last >= 15:
                sweep()
                last = time.monotonic()
        except Exception as exc:
            logging.error("后台任务稍后重试 (%s)", type(exc).__name__)
        time.sleep(2)
