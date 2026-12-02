import base64
import binascii
import io
import json
from pathlib import Path
from PIL import Image, ImageOps
from flask import Response, request, send_from_directory
from werkzeug.security import generate_password_hash
from common.auth import auth_routes
from common.ai_catalog import product, save_product
from common.core import (
    application,
    audit,
    encode,
    endpoint,
    flag,
    ident,
    integer,
    need,
    payload,
    string,
)
from common.customize import entry_cards, level_progress, levels, save_levels
from . import sheets
from common.models import (
    DEFAULT_BANNER_SECONDS,
    banners,
    check_capacity,
    question,
    question_input,
    rule_input,
    rules,
)

STATIC = Path(__file__).parent / "static"
app = application("workbench", str(STATIC))
auth_routes(app, "admin")


@app.get("/")
def index():
    return send_from_directory(STATIC, "index.html")


@app.get("/api/staff")
@endpoint("admin")
def staff(db, u):
    return {"name": u["login"], "role": u["role"]}


@app.get("/api/dashboard")
@endpoint("admin")
def dashboard(db, u):
    return {
        k: db.one(sql)["n"]
        for k, sql in {
            "users": "SELECT COUNT(*) n FROM $users",
            "answers": "SELECT COALESCE(SUM(answered),0) n FROM $rounds",
            "passed": "SELECT COUNT(*) n FROM $clear",
            "pending": "SELECT COUNT(*) n FROM $rewards WHERE state<>'sent'",
            "questions": "SELECT COUNT(*) n FROM $questions WHERE live=1",
        }.items()
    }


@app.get("/api/config")
@endpoint("admin")
def config(db, u):
    return rules(db)


@app.post("/api/config")
@endpoint("admin", True)
def edit_config(db, u):
    b = payload()
    cfg = rules(db, True)
    need(b.get("revision") == cfg["revision"], "规则已被修改，请刷新", 409)
    data = rule_input(b)
    if "banner_seconds" in cfg:
        data["banner_seconds"] = cfg["banner_seconds"]
    check_capacity(db, data["count"])
    db.run(
        "UPDATE $settings SET revision=revision+1,body=%s WHERE id=1", (encode(data),)
    )
    audit(db, u["id"], "发布规则", str(cfg["revision"] + 1))
    return rules(db)


@app.get("/api/questions")
@endpoint("admin")
def questions(db, u):
    return {
        "items": [
            question(r) for r in db.all("SELECT * FROM $questions ORDER BY stage,id")
        ]
    }


@app.post("/api/questions")
@app.put("/api/questions/<qid>")
@app.delete("/api/questions/<qid>")
@endpoint("admin", True)
def change_question(db, u, qid=None):
    cfg = rules(db, True)
    b = payload()
    if qid:
        row = db.one("SELECT * FROM $questions WHERE id=%s FOR UPDATE", (qid,))
        need(row, "题目不存在", 404)
        need(b.get("rev") == row["revision"], "版本冲突，请刷新", 409)
    if request.method == "DELETE":
        db.run("DELETE FROM $questions WHERE id=%s", (qid,))
    else:
        data = question_input(b)
        stage = integer(b, "stage", 1, 3)
        live = flag(b, "live")
        duplicate = db.one(
            "SELECT id FROM $questions WHERE stage=%s AND JSON_UNQUOTE(JSON_EXTRACT(body,'$.stem'))=%s "
            "AND id<>%s LIMIT 1",
            (stage, data["stem"], qid or ""),
        )
        need(not duplicate, "本关已有相同题面", 409)
        if qid:
            db.run(
                "UPDATE $questions SET stage=%s,live=%s,body=%s,revision=revision+1 WHERE id=%s",
                (stage, live, encode(data), qid),
            )
        else:
            qid = ident()
            db.run(
                "INSERT INTO $questions VALUES(%s,%s,%s,1,%s)",
                (qid, stage, live, encode(data)),
            )
    check_capacity(db, cfg["count"])
    audit(db, u["id"], request.method + " 题库", qid)
    return {"id": qid}


@app.get("/api/banners")
@endpoint("admin")
def list_banners(db, u):
    config = rules(db)
    return {
        "items": banners(db, False),
        "seconds": config.get("banner_seconds", DEFAULT_BANNER_SECONDS),
        "revision": config["revision"],
    }


@app.post("/api/banners/timing")
@endpoint("admin", True)
def update_banner_timing(db, u):
    b = payload()
    config = rules(db, True)
    rev = config.pop("revision")
    need(b.get("revision") == rev, "设置已被修改，请刷新", 409)
    seconds = integer(b, "seconds", 2, 60)
    config["banner_seconds"] = seconds
    db.run(
        "UPDATE $settings SET revision=revision+1,body=%s WHERE id=1", (encode(config),)
    )
    audit(db, u["id"], "设置轮播间隔", note=f"{seconds} 秒")
    return {"seconds": seconds, "revision": rev + 1}


@app.post("/api/banners")
@endpoint("admin", True)
def upload(db, u):
    b = payload()
    title = string(b, "title", 80)
    photo = image_data(b)
    bid = ident()
    rules(db, True)
    pos = db.one("SELECT COALESCE(MAX(pos),-1)+1 n FROM $banners")["n"]
    db.run(
        "INSERT INTO $banners VALUES(%s,%s,'image/jpeg',%s,%s,1)",
        (bid, title, photo, pos),
    )
    audit(db, u["id"], "上传轮播", bid)
    return {"id": bid}


def image_data(b):
    try:
        raw = base64.b64decode(b.get("data", ""), validate=True)
        need(len(raw) <= 5 * 1024 * 1024, "图片超过 5 MB")
        with Image.open(io.BytesIO(raw)) as im:
            need(
                im.format in ("PNG", "JPEG", "WEBP")
                and im.width * im.height <= 16000000,
                "图片格式或尺寸无效",
            )
            im = ImageOps.exif_transpose(im)
            need(im.width > im.height, "请上传横图")
            im.thumbnail((1500, 900))
            buf = io.BytesIO()
            im.convert("RGB").save(buf, format="JPEG", quality=84)
    except (
        TypeError,
        binascii.Error,
        OSError,
        ValueError,
        Image.DecompressionBombError,
    ):
        need(False, "文件无法解析为图片")
    return buf.getvalue()


@app.post("/api/banners/<bid>")
@endpoint("admin", True)
def banner_action(db, u, bid):
    rules(db, True)
    rows = banners(db, False)
    index = next((i for i, r in enumerate(rows) if r["id"] == bid), None)
    need(index is not None, "轮播不存在", 404)
    b = payload()
    action = string(b, "action", 12)
    if action == "delete":
        db.run("DELETE FROM $banners WHERE id=%s", (bid,))
    elif action == "live":
        db.run("UPDATE $banners SET live=%s WHERE id=%s", (flag(b, "live"), bid))
    else:
        need(action in ("up", "down"), "动作无效")
        j = index + (-1 if action == "up" else 1)
        need(0 <= j < len(rows), "已到边界")
        db.run("UPDATE $banners SET pos=%s WHERE id=%s", (rows[j]["pos"], bid))
        db.run(
            "UPDATE $banners SET pos=%s WHERE id=%s",
            (rows[index]["pos"], rows[j]["id"]),
        )
    audit(db, u["id"], "轮播 " + action, bid)
    return {"ok": True}


@app.get("/api/users")
@endpoint("admin")
def users(db, u):
    search = request.args.get("q", "")[:70]
    page = max(0, min(request.args.get("page", 0, type=int), 100000))
    rows = db.all(
        "SELECT u.id,u.name,u.login,u.member,u.stock,u.clears,(SELECT COALESCE(SUM(r.answered),0) FROM $rounds r "
        "WHERE r.uid=u.id) AS answers FROM $users u WHERE LOCATE(%s,u.name)>0 OR u.id=%s OR u.login=%s "
        "ORDER BY u.created DESC,u.id LIMIT 50 OFFSET %s",
        (search, search, search, page * 50),
    )
    ladder = levels(db)["items"]
    for r in rows:
        r.update(level_progress(ladder, int(r["answers"])))
    return {"items": rows}


@app.post("/api/users")
@endpoint("admin", True)
def create_user(db, u):
    b = payload()
    name = string(b, "name", 60)
    login = string(b, "login", 64)
    password = string(b, "password", 256)
    need(len(password) >= 12, "初始密码至少 12 个字符")
    account = string(b, "account", 128, True) or None
    member = flag(b, "member")
    uid = ident()
    db.run(
        "INSERT INTO $users(id,name,login,passhash,member,yz_account,created) VALUES(%s,%s,%s,%s,%s,%s,%s)",
        (uid, name, login, generate_password_hash(password), member, account, db.now()),
    )
    audit(db, u["id"], "建学员", uid)
    return {"id": uid}


@app.post("/api/users/<uid>/grant")
@endpoint("admin", True)
def grant(db, u, uid):
    b = payload()
    qty = integer(b, "qty", 1, 100)
    reason = string(b, "reason", 100)
    need(
        db.run("UPDATE $users SET stock=stock+%s WHERE id=%s", (qty, uid)),
        "学员不存在",
        404,
    )
    db.run(
        "INSERT INTO $grants VALUES(%s,%s,%s,%s,%s,%s)",
        (u["id"], request.headers["Idempotency-Key"], uid, qty, reason, db.now()),
    )
    audit(db, u["id"], "发放护符", uid, str(qty) + " · " + reason)
    return {"ok": True}


@app.get("/api/rounds")
@endpoint("admin")
def history(db, u):
    uid = request.args.get("uid", "")
    page = max(0, min(request.args.get("page", 0, type=int), 100000))
    return {
        "items": db.all(
            "SELECT r.id,r.stage,r.started,r.practice,r.status,r.correct,r.used,r.answered,u.name FROM $rounds r "
            "JOIN $users u ON u.id=r.uid WHERE (%s='' OR u.id=%s) ORDER BY r.started DESC,r.id LIMIT 50 OFFSET %s",
            (uid, uid, page * 50),
        )
    }


@app.get("/api/rounds/<rid>")
@endpoint("admin")
def detail(db, u, rid):
    r = db.one("SELECT * FROM $rounds WHERE id=%s", (rid,))
    need(r, "记录不存在", 404)
    cards = json.loads(r["cards"])
    answers = json.loads(r["answers"])
    return {
        "rules": json.loads(r["rules"]),
        "items": [
            dict(
                stem=q["stem"],
                right=q["opts"][q["key"]],
                answer=q["opts"][answers[i]["choice"]] if i < len(answers) else "未答",
                shield=i < len(answers) and answers[i]["shield"],
            )
            for i, q in enumerate(cards)
        ],
    }


@app.get("/api/rewards")
@endpoint("admin")
def rewards(db, u):
    page = max(0, min(request.args.get("page", 0, type=int), 100000))
    return {
        "items": db.all(
            "SELECT r.id,u.name,r.stage,r.amount,r.state,r.detail,r.changed,(SELECT v.proposer FROM $reviews v WHERE v.reward_id=r.id) AS proposer,(SELECT v.proof FROM $reviews v WHERE v.reward_id=r.id) AS evidence,(SELECT v.decision FROM $reviews v WHERE v.reward_id=r.id) AS proposed FROM $rewards r "
            "JOIN $users u ON u.id=r.uid ORDER BY r.created DESC,r.id LIMIT 50 OFFSET %s",
            (page * 50,),
        )
    }


@app.post("/api/rewards/<rid>/reconcile")
@endpoint("admin", True)
def reconcile(db, u, rid):
    from common.points import transition

    b = payload()
    decision = string(b, "decision", 16)
    need(decision in ("confirmed", "not_received"), "需选择核对结果")
    proof = string(b, "proof", 200)
    need(len(proof) >= 8, "请录入可追溯的外账凭据")
    row = db.one("SELECT * FROM $rewards WHERE id=%s FOR UPDATE", (rid,))
    need(row and row["state"] in ("unknown", "blocked"), "当前状态无法核对", 409)
    review = db.one("SELECT * FROM $reviews WHERE reward_id=%s", (rid,))
    if not review:
        db.run(
            "INSERT INTO $reviews VALUES(%s,%s,%s,%s,%s)",
            (rid, u["id"], decision, proof, db.now()),
        )
        audit(db, u["id"], "提交核对 " + decision, rid, proof)
        return {"awaiting_second": True}
    need(review["proposer"] != u["id"], "需由另一名财务或管理员独立复核", 409)
    need(
        review["decision"] == decision and review["proof"] == proof,
        "请核对同一笔外账证据",
        409,
    )
    db.run("DELETE FROM $reviews WHERE reward_id=%s", (rid,))
    transition(db, row, "sent" if decision == "confirmed" else "queued", proof)
    audit(db, u["id"], "积分核对 " + decision, rid, proof)
    return {"ok": True}


@app.post("/api/rewards/<rid>/withdraw")
@endpoint("admin", True)
def withdraw(db, u, rid):
    db.one("SELECT id FROM $rewards WHERE id=%s FOR UPDATE", (rid,))
    need(
        db.run("DELETE FROM $reviews WHERE reward_id=%s", (rid,)), "没有待复核提议", 409
    )
    audit(db, u["id"], "撤回核对提议", rid)
    return {"ok": True}


@app.get("/api/entrycards")
@endpoint("admin")
def entry_card_list(db, u):
    return {"items": entry_cards(db)}


@app.get("/api/entrycards/<slot>/preview")
@endpoint("admin")
def preview_entry_card(db, u, slot):
    row = db.one("SELECT photo FROM $entrycards WHERE slot=%s", (slot,))
    need(row, "图片不存在", 404)
    return Response(row["photo"], mimetype="image/jpeg")


@app.post("/api/entrycards/<slot>")
@endpoint("admin", True)
def change_entry_card(db, u, slot):
    need(slot in ("study", "game"), "卡片不存在", 404)
    b = payload()
    rules(db, True)
    old = entry_cards(db).get(slot)
    need("version" in b and b["version"] == old, "背景已修改，请刷新", 409)
    if b.get("reset") is True:
        db.run("DELETE FROM $entrycards WHERE slot=%s", (slot,))
    else:
        db.run(
            "REPLACE INTO $entrycards VALUES(%s,%s,%s)", (slot, ident(), image_data(b))
        )
    audit(db, u["id"], "更新首页背景", slot)
    return {"items": entry_cards(db)}


@app.get("/api/levels")
@endpoint("admin")
def list_levels(db, u):
    return levels(db)


@app.post("/api/levels")
@endpoint("admin", True)
def publish_levels(db, u):
    result = save_levels(db, payload())
    audit(db, u["id"], "发布等级阶梯", str(result["revision"]))
    return result


@app.get("/api/questions/template")
@app.get("/api/questions/export")
@endpoint("admin")
def export_questions(db, u):
    return sheets.download(db, template=request.path.endswith("/template"))


@app.post("/api/questions/import")
@endpoint("admin", True)
def import_questions(db, u):
    result = sheets.import_questions(db, payload().get("data"))
    audit(db, u["id"], "导入题库", note=encode(result))
    return result


@app.get("/api/aiproducts")
@endpoint("admin")
def ai_product(db, u):
    return product(db)


@app.post("/api/aiproducts")
@endpoint("admin", True)
def edit_ai_product(db, u):
    result = save_product(db, payload())
    audit(db, u["id"], "更新AI商品卡", "陈皮")
    return result


@app.get("/api/audit")
@endpoint("admin")
def audits(db, u):
    return {
        "items": db.all(
            "SELECT action,target,note,created FROM $audit ORDER BY id DESC LIMIT 150"
        )
    }
