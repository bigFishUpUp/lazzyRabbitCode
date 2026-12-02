"""Run HTTP and browser acceptance against an isolated prefix in the configured MySQL database."""

import argparse
import base64
import concurrent.futures
from io import BytesIO
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
RESULTS = []


def passed(label):
    RESULTS.append(label)
    print("PASS", label, flush=True)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def request(
    base, path, data=None, token=None, method=None, rid=None, headers=None, status=200
):
    h = dict(headers or {})
    if token:
        h["Authorization"] = "Bearer " + token
    body = json.dumps(data, ensure_ascii=False).encode() if data is not None else None
    if body is not None:
        h.update(
            {"Content-Type": "application/json", "Idempotency-Key": rid or str(uuid4())}
        )
    req = Request(
        base + path,
        data=body,
        headers=h,
        method=method or ("POST" if body is not None else "GET"),
    )
    try:
        with urlopen(req, timeout=25) as r:
            code, raw, mime = r.status, r.read(), r.headers.get_content_type()
    except HTTPError as e:
        code, raw, mime = e.code, e.read(), e.headers.get_content_type()
    out = json.loads(raw) if mime == "application/json" else raw
    assert code == status, (path, status, code, out if isinstance(out, dict) else mime)
    return out


def run(args):
    original = json.loads(Path(args.config).read_text("utf-8-sig"))
    prefix = "lrz_test_" + secrets.token_hex(5) + "_"
    cfg = dict(
        original,
        table_prefix=prefix,
        game_bind="127.0.0.1",
        workbench_bind="127.0.0.1",
        game_port=1818 if args.deployment_ports else free_port(),
        workbench_port=1819 if args.deployment_ports else free_port(),
        login_bridge_secret=secrets.token_urlsafe(40),
        youzan={"enabled": False, "shop_id": "test-shop", "account_type": 2},
    )
    admin_pw = secrets.token_urlsafe(20)
    user_pw = secrets.token_urlsafe(20)
    game = "http://127.0.0.1:" + str(cfg["game_port"])
    ops = "http://127.0.0.1:" + str(cfg["workbench_port"])
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "config.json"
        path.write_text(json.dumps(cfg), encoding="utf8")
        os.environ["LAZY_CONFIG"] = str(path)
        from common.core import ident, transaction
        from common.init import initialize
        from game.backend.worker import sweep
        from common import points
        from openpyxl import load_workbook

        procs = []
        try:
            initialize(admin_pw)
            initialize(admin_pw)
            with transaction() as db:
                assert db.one("SELECT COUNT(*) AS n FROM $questions")["n"] == 18
            passed("MySQL 初始化、重复执行与默认 18 道题")
            for role, base in (("workbench", ops), ("game", game)):
                proc = subprocess.Popen([sys.executable, "serve.py", role], cwd=ROOT)
                procs.append(proc)
                for _ in range(80):
                    try:
                        if request(base, "/api/health")["ok"]:
                            break
                    except OSError:
                        time.sleep(0.12)
                else:
                    raise RuntimeError("服务未启动")
            assert "工作台".encode() in request(ops, "/")
            request(
                ops,
                "/api/login",
                {"login": "admin", "password": "incorrect"},
                status=401,
            )
            admin = request(
                ops, "/api/login", {"login": "admin", "password": admin_pw}
            )["token"]

            def A(path, data=None, **kw):
                return request(ops, "/api/" + path, data, admin, **kw)

            assert A("dashboard")["questions"] == 18
            item = A("aiproducts")
            assert item["enabled"] and item["share"].endswith("/nLFsavy0JhUdtAC")
            A(
                "aiproducts",
                dict(item, url="https://h5.youzan.com.evil.invalid/goods"),
                status=422,
            )
            changed = A("aiproducts", dict(item, enabled=False))
            assert not changed["enabled"]
            A("aiproducts", item, status=409)
            assert A("aiproducts", dict(changed, enabled=True))["enabled"]
            passed("陈皮商品卡默认口令、链接校验、启停与版本保护")
            template = A("questions")["items"][0]
            q = dict(template, title="验收知识点", stem="验收题面是哪条？")
            qid = A("questions", q)["id"]
            q.update(rev=1, lead="更新后的正面")
            A("questions/" + qid, q, method="PUT")
            A("questions/" + qid, q, method="PUT", status=409)
            A("questions/" + qid, {"rev": 2}, method="DELETE")
            assert all(x["id"] != qid for x in A("questions")["items"])
            passed("工作台登录、概览、题目增查改删与旧版本冲突")
            original_rules = A("config")
            A("config", dict(original_rules, count=25), status=422)
            timing = A("banners")
            assert (
                timing["seconds"] == request(game, "/api/public")["banner_seconds"] == 6
            )
            A(
                "banners/timing",
                {"seconds": 1, "revision": timing["revision"]},
                status=422,
            )
            A("banners/timing", {"seconds": 4, "revision": timing["revision"]})
            A(
                "banners/timing",
                {"seconds": 5, "revision": timing["revision"]},
                status=409,
            )
            A("config", dict(A("config"), daily=10))
            assert request(game, "/api/public")["banner_seconds"] == 4
            assert A("config")["banner_seconds"] == 4
            passed("轮播间隔默认值、发布、越界和版本保护，修改闯关规则后仍保留")
            photo = base64.b64encode(
                (ROOT / "game/frontend/assets/study.jpg").read_bytes()
            ).decode()
            bid = A("banners", dict(title="验收横图", data=photo))["id"]
            A("banners/" + bid, {"action": "up"})
            assert request(game, "/api/media/" + bid).startswith(b"\xff\xd8")
            A("banners/" + bid, {"action": "live", "live": False})
            request(game, "/api/media/" + bid, status=404)
            A("banners/" + bid, {"action": "delete"})
            passed("规则校验发布、轮播上传排序停用删除与图片读取")
            for slot in ("study", "game"):
                new = A("entrycards/" + slot, {"version": None, "data": photo})[
                    "items"
                ][slot]
                assert request(game, "/api/public")["entry_cards"][slot] == new
                uri = f"/api/entry-media/{slot}/{new}"
                assert request(game, uri) == A(f"entrycards/{slot}/preview")
                A("entrycards/" + slot, {"version": None, "reset": True}, status=409)
                A("entrycards/" + slot, {"version": new, "reset": True})
                request(game, uri, status=404)
            passed("两个首页卡片独立上传、预览、发布、冲突校验与恢复默认")

            def workbook_upload(book):
                buf = BytesIO()
                book.save(buf)
                return {"data": base64.b64encode(buf.getvalue()).decode()}

            book = load_workbook(BytesIO(A("questions/template")))
            sheet = book["题库"]
            assert sheet["A2"].value == "示例行" and sheet["E2"].value == "桑叶"
            assert sheet["E1"].comment.text.startswith("必填")
            assert sheet["G1"].comment.text.startswith("选填")
            A("questions/import", workbook_upload(book), status=422)
            sheet["E2"] = "修改示例"
            assert (
                "清空题目编号"
                in A("questions/import", workbook_upload(book), status=422)["error"]
            )
            sheet["E2"] = "桑叶"
            sheet.append(
                [
                    None,
                    None,
                    1,
                    "否",
                    "验收表格卡",
                    "入门",
                    None,
                    None,
                    None,
                    "从表格导入的题面",
                    "甲",
                    "乙",
                    "丙",
                    "A",
                    "知识说明",
                ]
            )
            sheet.append([None, None, 2, "否", "错误行"])
            assert (
                "第 4 行"
                in A("questions/import", workbook_upload(book), status=422)["error"]
            )
            assert len(A("questions")["items"]) == 18
            sheet.delete_rows(4)
            assert A("questions/import", workbook_upload(book))["added"] == 1
            A("questions/import", workbook_upload(book), status=409)
            exported = load_workbook(BytesIO(A("questions/export")))
            assert A("questions/import", workbook_upload(exported))["unchanged"] == 19
            for row in exported["题库"].iter_rows(min_row=2):
                if row[4].value == "验收表格卡":
                    row[4].value = "导出回填改名"
            assert A("questions/import", workbook_upload(exported))["updated"] == 1
            A("questions/import", workbook_upload(exported), status=409)
            row = next(
                q for q in A("questions")["items"] if q["title"] == "导出回填改名"
            )
            A("questions/" + row["id"], {"rev": row["rev"]}, method="DELETE")
            passed("XLSX 模板、导出、全量回填、校验回滚、重复和旧版本保护")

            ladder = A("levels")
            A(
                "levels",
                {
                    "revision": ladder["revision"],
                    "items": [
                        {"name": "初学", "answers": 0},
                        {"name": "首阶", "answers": 0},
                    ],
                },
                status=422,
            )
            changed = A(
                "levels",
                {
                    "revision": ladder["revision"],
                    "items": [
                        {"name": "初学", "answers": 0},
                        {"name": "首阶", "answers": 1},
                        {"name": "二阶", "answers": 3},
                    ],
                },
            )
            initialize(admin_pw)
            assert A("levels") == changed
            A("levels", ladder, status=409)
            passed("等级阶梯门槛、编辑冲突及重复部署保留")
            uid = A(
                "users",
                dict(
                    name="验收学员",
                    login="learner",
                    password=user_pw,
                    member=True,
                    account="test-only-account",
                ),
            )["id"]
            grant = {"qty": 2, "reason": "验收发放"}
            same = str(uuid4())
            A("users/" + uid + "/grant", grant, rid=same)
            A("users/" + uid + "/grant", grant, rid=same)
            A("users/" + uid + "/grant", dict(grant, qty=3), rid=same, status=409)
            player = request(
                game, "/api/login", {"login": "learner", "password": user_pw}
            )["token"]
            guest = request(game, "/api/guest", {})["token"]

            def G(path, data=None, **kw):
                return request(game, "/api/" + path, data, player, **kw)

            assert G("me")["stock"] == 2
            assert G("me")["progress"]["next"]["answers"] == 1
            G(
                "ai",
                {"messages": [{"role": "assistant", "content": "验证角色"}]},
                status=422,
            )
            if not cfg.get("deepseek", {}).get("api_key") and not os.getenv(
                "DEEPSEEK_API_KEY"
            ):
                G(
                    "ai",
                    {"messages": [{"role": "user", "content": "什么是节气？"}]},
                    status=503,
                )
            request(ops, "/api/dashboard", token=player, status=401)
            request(game, "/api/me", token=admin, status=401)
            request(
                game, "/api/rounds", {"stage": 1, "practice": False}, guest, status=403
            )
            request(
                game,
                "/api/me",
                token=player,
                headers={"Origin": "https://elsewhere.invalid"},
                status=403,
            )
            req = Request(
                game + "/api/study",
                method="OPTIONS",
                headers={
                    "Origin": "null",
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "Authorization,Idempotency-Key",
                },
            )
            with urlopen(req) as res:
                assert res.headers["Access-Control-Allow-Origin"] == "null"
            passed("角色隔离、游客正式局拦截、鉴权、CORS 与道具重复发放保护")
            claim = dict(
                nonce=ident(),
                shop="test-shop",
                member=True,
                account="signed-test",
                name="票据学员",
                exp=int(time.time() * 1000) + 90000,
            )
            raw = (
                base64.urlsafe_b64encode(json.dumps(claim).encode())
                .decode()
                .rstrip("=")
            )
            ticket = (
                raw
                + "."
                + hmac.new(
                    cfg["login_bridge_secret"].encode(), raw.encode(), hashlib.sha256
                ).hexdigest()
            )
            request(game, "/api/exchange", {"ticket": ticket})
            request(game, "/api/exchange", {"ticket": ticket}, status=409)
            passed("受信店铺票据交换与一次性消费")
            s = G("study", {})
            s2 = G("study", {})
            assert s2["batch"] == s["batch"] and s["total"] == 5
            qid = s["card"]["id"]
            G("favorites/" + qid, {"favorite": True})
            for i in range(5):
                pos = {"pos": i, "batch": s["batch"]}
                state = G("study/face", dict(pos, back=True))
                assert state["back"]
                s = G("study/rate", dict(pos, rating="know"))
            assert s["done"] and G("me")["stats"]["learned"] == 5
            assert any(q["favorite"] for q in G("library")["items"])
            passed("翻卡、收藏、续学、5 张评价及个人中心已学统计")
            with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
                starts = list(
                    pool.map(
                        lambda _: G("rounds", {"stage": 1, "practice": False}), range(3)
                    )
                )
            rid = starts[0]["id"]
            assert all(x["id"] == rid for x in starts) and G("me")["daily_used"] == 1
            with transaction() as db:
                cards = json.loads(
                    db.one("SELECT cards FROM $rounds WHERE id=%s", (rid,))["cards"]
                )
            request(game, "/api/rounds/" + rid, token=guest, status=404)
            g = A("config")
            A("config", dict(g, count=3, need=3, seconds=5))
            for i, q in enumerate(cards):
                body = {
                    "choice": q["key"] if i in (1, 2, 3) else (q["key"] + 1) % 3,
                    "pos": i,
                }
                if i == 0:
                    G("rounds/" + rid + "/answer", dict(body, choice=8), status=422)
                    rq = str(uuid4())
                    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                        same = list(
                            pool.map(
                                lambda _: G("rounds/" + rid + "/answer", body, rid=rq),
                                range(2),
                            )
                        )
                    assert same[0] == same[1]
                    G("rounds/" + rid + "/shield", {"pos": i})
                    G("rounds/" + rid + "/shield", {"pos": i}, status=409)
                else:
                    r = G("rounds/" + rid + "/answer", body)
                if i < 4:
                    G("rounds/" + rid + "/next", {"pos": i})
            assert r["status"] == "passed" and r["correct"] == 3 and r["used"] == 1
            assert (
                G("me")["clears"] == 1
                and G("me")["stock"] == 1
                and G("me")["stats"]["points"] == 0
            )
            assert len(G("rewards")["items"]) == 1
            assert len(G("wrong")["items"]) == 2
            G("wrong/" + cards[0]["id"], {"choice": cards[0]["key"]})
            assert any(w["mastered"] for w in G("wrong")["items"])
            assert len(A("rounds/" + rid)["items"]) == 5
            assert G("history")["items"][0]["status"] == "passed"
            passed(
                "并发开局、重复提交、真实准确率、抵消与错题、局内版本冻结、晋级与唯一奖励"
            )
            rr = G("rounds", {"stage": 2, "practice": False})
            time.sleep(rr["rules"]["seconds"] + 0.2)
            sweep()
            assert G("rounds/" + rr["id"])["status"] == "timeout"
            assert len(G("rewards")["items"]) == 1
            passed("到期任务、零超时奖励、原局历史")
            # No request reaches Youzan. Replace both transport functions for the test process only.
            points.CONFIG["youzan"].update(
                enabled=True, client_id="fixture", client_secret="fixture"
            )
            points.access_token = lambda cfg: "test-token"

            def ambiguous(url, body):
                raise TimeoutError()

            points.post = ambiguous
            points.deliver_one()
            assert G("rewards")["items"][0]["state"] == "unknown"
            points.deliver_one()
            assert G("me")["stats"]["points"] == 0
            A(
                "rewards/" + rid + "/reconcile",
                {"decision": "confirmed", "proof": "TEST-EXTERNAL-RECEIPT-001"},
            )
            assert G("me")["stats"]["points"] == 0
            A(
                "rewards/" + rid + "/reconcile",
                {"decision": "confirmed", "proof": "TEST-EXTERNAL-RECEIPT-001"},
                status=409,
            )
            from common.staff import provision

            provision("finance", admin_pw, "finance")
            finance = request(
                ops, "/api/login", {"login": "finance", "password": admin_pw}
            )["token"]
            request(ops, "/api/users", token=finance, status=403)
            request(
                ops,
                "/api/rewards/" + rid + "/reconcile",
                {"decision": "confirmed", "proof": "TEST-EXTERNAL-RECEIPT-001"},
                finance,
            )
            assert G("me")["stats"]["points"] == G("rewards")["confirmed"] == 50
            A(
                "rewards/" + rid + "/reconcile",
                {"decision": "confirmed", "proof": "TEST-EXTERNAL-RECEIPT-001"},
                status=409,
            )
            assert A("dashboard")["passed"] == 1 and int(A("dashboard")["answers"]) == 5
            assert len(A("audit")["items"]) > 5
            passed("模拟有赞丢失响应、停重发、核对后一次到账、统计与审计")
            long_cfg = A("config")
            A("config", dict(long_cfg, seconds=120))

            def play(stage, rescue=False):
                session = G("rounds", {"stage": stage, "practice": False})
                sid = session["id"]
                with transaction() as db:
                    bank = json.loads(
                        db.one("SELECT cards FROM $rounds WHERE id=%s", (sid,))["cards"]
                    )
                for i, card in enumerate(bank):
                    choice = (
                        (card["key"] + 1) % 3
                        if rescue and i == len(bank) - 1
                        else card["key"]
                    )
                    result = G("rounds/" + sid + "/answer", dict(pos=i, choice=choice))
                    if i < len(bank) - 1:
                        G("rounds/" + sid + "/next", dict(pos=i))
                if rescue:
                    assert result["can_shield"] and result["status"] == "active"
                    result = G("rounds/" + sid + "/shield", dict(pos=len(bank) - 1))
                assert result["status"] == "passed"
                return sid

            sid = play(2, True)
            calls = []

            def confirmed(url, body):
                calls.append(json.loads(body["params"])["biz_value"])
                return {
                    "success": True,
                    "code": 200,
                    "data": {"is_success": True},
                    "trace_id": "fixture",
                }

            points.post = confirmed
            points.deliver_one()
            points.deliver_one()
            assert calls == [sid] and G("me")["stats"]["points"] == 100
            play(3)
            assert G("me")["clears"] == 3
            assert G("me")["level"] == 3 and G("me")["progress"]["next"] is None
            G("rounds", {"stage": 3, "practice": False}, status=409)
            G("rounds", {"stage": 4, "practice": False}, status=422)
            passed("末题护符救回、所有等级、成功业务回执与重复领取保护")
            if args.browser:
                env = dict(
                    os.environ,
                    LR_GAME_TEST_URL=game,
                    LR_OPS_TEST_URL=ops,
                    LR_ADMIN_TEST_PASSWORD=admin_pw,
                    LR_USER_TEST_PASSWORD=user_pw,
                    LR_VERIFY_LIVE_AI="1"
                    if (
                        cfg.get("deepseek", {}).get("api_key")
                        or os.getenv("DEEPSEEK_API_KEY")
                    )
                    else "0",
                )
                subprocess.run(
                    ["node", str(ROOT / "tests/browser.cjs")], env=env, check=True
                )
                passed("浏览器工作台与 file:// H5 交互")
        finally:
            for proc in procs:
                proc.terminate()
                proc.wait(timeout=10)
            assert re.fullmatch("lrz_test_[0-9a-f]{10}_", prefix)
            tables = re.findall(
                r"CREATE TABLE IF NOT EXISTS \$([a-z]+)",
                (ROOT / "common/schema.sql").read_text("utf8"),
            )
            with transaction() as db:
                for table in reversed(tables):
                    db.run("DROP TABLE IF EXISTS $" + table)
            print("仅本轮隔离测试表已清理", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=str(ROOT / ".private/config.json"))
    parser.add_argument("--browser", action="store_true")
    parser.add_argument(
        "--deployment-ports",
        action="store_true",
        help="使用 1818/1819 验证实际监听端口",
    )
    run(parser.parse_args())
