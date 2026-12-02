import json
import re
from urllib.parse import urlsplit

from .core import encode, flag, need, string

DEFAULT_PRODUCT = {
    "enabled": True,
    "title": "2023 年新会陈皮",
    "share": "#小程序://三千琉璃美食/商品/nLFsavy0JhUdtAC",
    "url": "",
}
ANCIENT = {
    "陈皮": "宋代《太平惠民和剂局方》的平胃散记载了陈皮配伍。此处只说明方书来源，商品与方剂的用途分别理解。",
}
CLINICAL = re.compile(
    r"痰多|有痰|抽烟|喝酒|备孕|怀孕|孕妇|哺乳|婴儿|小孩|孩子|宝宝|咳|胃痛|胃疼|疼|发烧|不舒服|不适|"
    r"高血压|糖尿病|肝病|肾病|吃药|服药|用药|药物|剂量|几克|多少克|怎么用药|怎么治|能治|能不能吃|能喝吗|能吃吗"
)
REFERENCE = re.compile(r"陈皮")
SHOP_INTENT = re.compile(
    r"在哪里买|哪里买|在哪买|怎么买|哪里能买|怎么买到|哪有卖|有卖吗|购买|链接"
)
GENERAL_INTENT = re.compile(
    r"什么|作用|功效|场景|人群|古方|依据|用途|怎么泡|区别|介绍|了解"
)
POINTER = re.compile(
    r"^(?:那|请问|请|所以|所以说|嗯|好)?(?:这个|它|这种|这款|那款)?[，, ]*(?:在哪里买|哪里买|在哪买|怎么买|哪里能买|怎么买到|哪有卖|有卖吗|购买链接|商品链接|发个链接|给个链接|有链接吗)[呀啊呢吗？?。！! ]*$"
)


def allowed_url(url):
    if not url or any(ord(c) <= 32 or c == "\\" for c in url):
        return False
    try:
        parts = urlsplit(url)
        return (
            parts.scheme == "https"
            and not parts.username
            and not parts.password
            and parts.port in (None, 443)
            and parts.hostname
            in ("h5.youzan.com", "shop.youzan.com", "wxaurl.cn", "wxmpurl.cn")
            and len(parts.path) > 1
        )
    except ValueError:
        return False


def product(db, lock=False):
    row = db.one(
        "SELECT revision,body FROM $aiproducts WHERE id=1"
        + (" FOR UPDATE" if lock else "")
    )
    return {"revision": row["revision"], **json.loads(row["body"])}


def save_product(db, data):
    current = product(db, True)
    need(data.get("revision") == current["revision"], "商品设置已更新，请刷新", 409)
    out = {
        k: string(data, k, n, k != "title")
        for k, n in (("title", 60), ("share", 256), ("url", 1000))
    }
    out["enabled"] = flag(data, "enabled")
    need(
        not out["share"]
        or re.fullmatch(r"#小程序://[^/\s]+/[^/\s]+/[A-Za-z0-9_-]+", out["share"]),
        "请填写完整的小程序分享口令",
    )
    need(
        not out["url"] or allowed_url(out["url"]),
        "请使用允许的有赞或微信 HTTPS 商品链接",
    )
    need(
        not out["enabled"] or out["url"] or out["share"], "启用商品卡前请填写链接或口令"
    )
    db.run(
        "UPDATE $aiproducts SET revision=revision+1,body=%s WHERE id=1", (encode(out),)
    )
    return product(db)


def eligible_topic(messages):
    # Only user messages can establish the topic. The immediately preceding
    # user question is used for a short, elliptical shopping follow-up.
    question = messages[-1]["content"]
    if CLINICAL.search(question):
        return None
    if REFERENCE.search(question) and (
        question in ("陈皮", "新会陈皮")
        or GENERAL_INTENT.search(question)
        or SHOP_INTENT.search(question)
    ):
        return "陈皮"
    if len(messages) >= 3 and POINTER.fullmatch(question):
        return eligible_topic([messages[-3]])
    return None
