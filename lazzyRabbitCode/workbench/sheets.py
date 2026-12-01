import base64
import binascii
from io import BytesIO
from zipfile import ZipFile, BadZipFile

from flask import send_file
from openpyxl import Workbook, load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from defusedxml.common import DefusedXmlException
from xml.etree.ElementTree import ParseError

from common.core import Problem, encode, ident, integer, need, string
from common.models import check_capacity, question, question_input, rules

COLUMNS = (
    ("id", "题目编号"),
    ("rev", "版本"),
    ("stage", "关卡"),
    ("live", "上架（是/否）"),
    ("title", "知识点"),
    ("theme", "卡片主题"),
    ("py", "拼音"),
    ("lead", "记忆句"),
    ("extra", "扩展说明"),
    ("stem", "闯关题面"),
    ("A", "选项 A"),
    ("B", "选项 B"),
    ("C", "选项 C"),
    ("key", "正确选项"),
    ("why", "知识说明"),
)
LIMIT = 5000
MAX_FILE = 5 * 1024**2


def download(db, template=False):
    book = Workbook()
    sheet = book.active
    sheet.title = "题库"
    sheet.append([label for _, label in COLUMNS])
    sheet.freeze_panes = "E2"
    for col in sheet.columns:
        sheet.column_dimensions[col[0].column_letter].width = 20
    if not template:
        for row in db.all("SELECT * FROM $questions ORDER BY stage,id"):
            q = question(row)
            q.update(zip("ABC", q["opts"]))
            q.update(key="ABC"[q["key"]], live="是" if q["live"] else "否")
            sheet.append([q[k] for k, _ in COLUMNS])
            for cell in sheet[sheet.max_row]:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
    guide = book.create_sheet("填写说明")
    for line in (
        "从题库页第二行开始填写，一行一道题。",
        "新增题目留空编号和版本；导出的题目保留编号和版本，可修改后导入。",
        "关卡填 1、2 或 3，上架填 是 或 否，正确选项填 A、B 或 C。",
        "拼音、记忆句和扩展说明可留空；其余内容必填。",
        "导入不会删除表内未列出的题目。任何一行不合格时整批回滚。",
    ):
        guide.append([line])
    guide.column_dimensions["A"].width = 85
    out = BytesIO()
    book.save(out)
    out.seek(0)
    return send_file(
        out,
        as_attachment=True,
        download_name="题库模板.xlsx" if template else "题库导出.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


def read_rows(data):
    try:
        raw = base64.b64decode(data, validate=True)
        need(0 < len(raw) <= MAX_FILE, "表格须小于 5 MB")
        with ZipFile(BytesIO(raw)) as archive:
            need(
                len(archive.infolist()) <= 150
                and sum(x.file_size for x in archive.infolist()) <= 24 * 1024**2,
                "表格解压后过大",
            )
        book = load_workbook(BytesIO(raw), read_only=True, keep_links=False)
        try:
            need("题库" in book.sheetnames, "缺少「题库」工作表，请使用模板")
            sheet = book["题库"]
            sheet.reset_dimensions()
            rows = sheet.iter_rows(max_col=len(COLUMNS) + 1)
            header = next(rows)
            need(
                [c.value for c in header] == [label for _, label in COLUMNS] + [None],
                "表头不匹配，请下载模板",
            )
            out = []
            for n, row in enumerate(rows, 2):
                need(n <= LIMIT + 1, f"单次最多 {LIMIT} 行")
                if all(c.value is None for c in row):
                    continue
                need(
                    row[-1].value is None
                    and not any(c.data_type in ("f", "e") for c in row),
                    f"第 {n} 行包含公式、错误值或多余列",
                )
                out.append(
                    (n, dict(zip((k for k, _ in COLUMNS), (c.value for c in row))))
                )
            need(out, "表格没有题目")
            return out
        finally:
            book.close()
    except (
        TypeError,
        ValueError,
        OSError,
        KeyError,
        IndexError,
        StopIteration,
        binascii.Error,
        BadZipFile,
        InvalidFileException,
        DefusedXmlException,
        ParseError,
    ):
        raise Problem("无法读取表格，请上传使用模板填写的 XLSX 文件") from None


def import_questions(db, data):
    rows = read_rows(data)
    cfg = rules(db, True)
    stored = {q["id"]: q for q in map(question, db.all("SELECT * FROM $questions"))}
    changes = {}
    for n, cells in rows:
        try:
            qid = cells["id"]
            if qid is not None:
                need(
                    isinstance(qid, str) and qid in stored and qid not in changes,
                    "题目编号无效或重复",
                )
                need(
                    type(cells["rev"]) is int and cells["rev"] == stored[qid]["rev"],
                    "题目版本已过期，请重新导出",
                    409,
                )
            else:
                need(cells["rev"] is None, "新增题目请留空版本")
                qid = ident()
            stage = integer(cells, "stage", 1, 3)
            live = string(cells, "live", 1)
            key = string(cells, "key", 1).upper()
            need(
                live in ("是", "否") and key in ("A", "B", "C"),
                "请检查上架状态和正确选项",
            )
            b = {
                k: "" if v is None else str(v) if type(v) in (int, float) else v
                for k, v in cells.items()
            }
            b.update(opts=[b[k] for k in "ABC"], key="ABC".index(key))
            changes[qid] = (n, stage, live == "是", question_input(b))
        except Problem as err:
            raise Problem(f"第 {n} 行：{err}", err.status) from None

    keys = {
        (q["stage"], q["stem"].casefold())
        for qid, q in stored.items()
        if qid not in changes
    }
    new = edited = 0
    for qid, (n, stage, live, body) in changes.items():
        key = stage, body["stem"].casefold()
        need(key not in keys, f"第 {n} 行：本关已有相同题面", 409)
        keys.add(key)
        if qid in stored:
            old = stored[qid]
            if (
                old["stage"] != stage
                or old["live"] != live
                or any(old[k] != v for k, v in body.items())
            ):
                db.run(
                    "UPDATE $questions SET stage=%s,live=%s,body=%s,revision=revision+1 WHERE id=%s",
                    (stage, live, encode(body), qid),
                )
                edited += 1
        else:
            db.run(
                "INSERT INTO $questions VALUES(%s,%s,%s,1,%s)",
                (qid, stage, live, encode(body)),
            )
            new += 1
    check_capacity(db, cfg["count"])
    return {"added": new, "updated": edited, "unchanged": len(rows) - new - edited}
