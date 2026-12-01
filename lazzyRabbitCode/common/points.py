"""Durable outbox. An ambiguous remote outcome never triggers an automatic resend."""

import json
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from .core import CONFIG, encode, transaction

_token = None
_expiry = 0


def transition(db, row, state, detail):
    events = json.loads(row["events"])
    t = db.now()
    events.append({"state": state, "t": t})
    db.run(
        "UPDATE $rewards SET state=%s,changed=%s,detail=%s,events=%s WHERE id=%s",
        (state, t, detail[:250], encode(events), row["id"]),
    )


def post(url, body):
    req = Request(
        url,
        data=encode(body).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(req, timeout=10) as response:
        return json.loads(response.read(1024 * 1024))


def access_token(cfg):
    global _token, _expiry
    if _token and time.time() < _expiry - 120:
        return _token
    result = post(
        "https://open.youzanyun.com/auth/token",
        {
            "authorize_type": "silent",
            "client_id": cfg["client_id"],
            "client_secret": cfg["client_secret"],
            "grant_id": cfg["shop_id"],
            "refresh": False,
        },
    )
    if result.get("success") is not True or str(
        result["data"].get("authority_id")
    ) != str(cfg["shop_id"]):
        raise ValueError("店铺授权核验失败")
    _token = result["data"]["access_token"]
    _expiry = result["data"]["expires"] / 1000
    return _token


def deliver_one():
    cfg = CONFIG["youzan"]
    with transaction() as db:
        t = db.now()
        old = db.one(
            "SELECT * FROM $rewards WHERE state='sending' AND changed<%s ORDER BY changed LIMIT 1 FOR UPDATE",
            (t - 120000,),
        )
        if old:
            transition(db, old, "unknown", "发送过程曾中断，请查外账")
        if not cfg.get("enabled"):
            return
        row = db.one(
            "SELECT * FROM $rewards WHERE state='queued' ORDER BY created LIMIT 1 FOR UPDATE"
        )
        if not row:
            return
        u = db.one("SELECT member,yz_account FROM $users WHERE id=%s", (row["uid"],))
        if not row["account"] or not u["member"] or u["yz_account"] != row["account"]:
            transition(db, row, "blocked", "会员绑定待核实")
            return
        if (
            not all(cfg.get(k) for k in ("client_id", "client_secret", "shop_id"))
            or type(cfg.get("account_type")) is not int
        ):
            transition(db, row, "blocked", "有赞配置不完整")
            return
        transition(db, row, "sending", "")
    try:
        token = access_token(cfg)
    except Exception:
        state, detail = "blocked", "获取店铺令牌失败，未提交积分"
    else:
        try:
            params = {
                "user": {
                    "account_type": cfg["account_type"],
                    "account_id": row["account"],
                },
                "points": row["amount"],
                "reason": "中医学堂首次通关",
                "biz_value": row["id"],
                "check_customer": True,
            }
            url = (
                "https://open.youzanyun.com/api/youzan.crm.customer.points.increase/4.0.0?"
                + urlencode({"access_token": token})
            )
            result = post(url, {"params": encode(params)})
            if (
                result.get("success") is True
                and result.get("code") == 200
                and (result.get("data") or {}).get("is_success") is True
            ):
                state, detail = (
                    "sent",
                    "有赞业务成功 " + str(result.get("trace_id", ""))[:80],
                )
            else:
                state, detail = (
                    "unknown",
                    "业务回执待核对 " + str(result.get("code", ""))[:16],
                )
        except Exception:
            state, detail = "unknown", "响应不确定，请凭原业务号核对"
    with transaction() as db:
        current = db.one("SELECT * FROM $rewards WHERE id=%s FOR UPDATE", (row["id"],))
        if current["state"] == "sending":
            transition(db, current, state, detail)
