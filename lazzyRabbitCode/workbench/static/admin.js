"use strict";
const $ = (id) => document.getElementById(id),
  view = $("view");
const pages = {
  dashboard: "运营总览",
  users: "学员",
  questions: "题库",
  banners: "首页轮播",
  entrycards: "首页卡片",
  levels: "等级阶梯",
  aiproducts: "AI 商品推荐",
  config: "闯关与道具",
  rounds: "答题记录",
  rewards: "积分对账",
  audit: "操作记录",
};
const states = {
  queued: "待转入",
  sending: "转入中",
  blocked: "受阻",
  unknown: "待核对",
  sent: "已到账",
  timeout: "超时",
  active: "进行中",
  passed: "通关",
  failed: "未通过",
};
const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const link = (text, url) =>
  '<a class="button" href="#' + esc(url) + '">' + esc(text) + "</a>";
const btn = (text, act, id = "", off = false) =>
  '<button type="button" data-act="' +
  act +
  '" data-id="' +
  esc(id) +
  '" ' +
  (off ? "disabled" : "") +
  ">" +
  esc(text) +
  "</button>";
const stamp = (n) =>
  new Date(n).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai" });
const field = (label, name, v = "", type = "text", extra = "required") =>
  "<label>" +
  esc(label) +
  "<input " +
  extra +
  ' type="' +
  type +
  '" name="' +
  name +
  '" value="' +
  esc(v) +
  '"></label>';
const area = (label, name, v, required = true) =>
  "<label>" +
  esc(label) +
  "<textarea " +
  (required ? "required" : "") +
  ' name="' +
  name +
  '">' +
  esc(v) +
  "</textarea></label>";
const num = (label, name, v, min, max) =>
  field(
    label,
    name,
    v,
    "number",
    'required step="1" min="' + min + '" max="' + max + '"',
  );
const sel = (label, name, choices, val) =>
  "<label>" +
  esc(label) +
  '<select name="' +
  name +
  '">' +
  choices
    .map(
      ([k, v]) =>
        '<option value="' +
        esc(k) +
        '" ' +
        (String(k) === String(val) ? "selected" : "") +
        ">" +
        esc(v) +
        "</option>",
    )
    .join("") +
  "</select></label>";
const yesno = [
  [1, "是"],
  [0, "否"],
];
const submit = (text) =>
  '<button class="primary" type="submit">' + esc(text) + "</button>";
const form = (id, body, text) =>
  '<form id="' + id + '">' + body + submit(text) + "</form>";
const box = (body) => '<section class="box">' + body + "</section>";
const table = (names, rows) =>
  '<div class="table"><table><thead><tr>' +
  names.map((n) => "<th>" + esc(n) + "</th>").join("") +
  "</tr></thead><tbody>" +
  rows
    .map((r) => "<tr>" + r.map((c) => "<td>" + c + "</td>").join("") + "</tr>")
    .join("") +
  "</tbody></table></div>" +
  (rows.length ? "" : "<p>暂无记录</p>");
let role = null,
  token = sessionStorage.getItem("lr-admin"),
  items = [],
  cfg,
  selected,
  search = "",
  busy = false,
  generation = 0;
const retries = new Map();
function msg(t) {
  $("msg").textContent = t;
  clearTimeout(msg.timer);
  msg.timer = setTimeout(() => ($("msg").textContent = ""), 4000);
}
async function api(url, body, method = body === undefined ? "GET" : "POST") {
  const headers = {},
    data = body === undefined ? undefined : JSON.stringify(body),
    key = method + url + data;
  if (token) headers.Authorization = "Bearer " + token;
  if (data !== undefined) {
    headers["Content-Type"] = "application/json";
    if (!retries.has(key)) retries.set(key, crypto.randomUUID());
    headers["Idempotency-Key"] = retries.get(key);
  }
  const r = await fetch("api/" + url, {
      method,
      headers,
      body: data,
      cache: "no-store",
    }),
    out = await r.json();
  if (r.status < 500) retries.delete(key);
  if (!r.ok) {
    if (r.status === 401) {
      token = null;
      sessionStorage.removeItem("lr-admin");
      login();
    }
    throw Error(out.error || "请求失败");
  }
  return out;
}
function login() {
  $("menu").innerHTML = "";
  $("exit").hidden = true;
  view.innerHTML =
    "<h1>工作台登录</h1>" +
    form(
      "login",
      field("账号", "login", "admin") +
        field("密码", "password", "", "password"),
      "登录",
    );
}
function route() {
  return location.hash.slice(1).split("/");
}
function go(h) {
  if (location.hash === "#" + h) draw();
  else location.hash = h;
}
function pager(section, n, page) {
  return (
    '<div class="actions">' +
    (page ? link("上一页", section + "/" + (page - 1)) : "") +
    (n === 50 ? link("下一页", section + "/" + (page + 1)) : "") +
    "</div>"
  );
}
async function downloadQuestions(kind) {
  const res = await fetch("api/questions/" + kind, {
    headers: { Authorization: "Bearer " + token },
    cache: "no-store",
  });
  if (!res.ok) throw Error((await res.json()).error || "下载失败");
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = kind === "template" ? "题库模板.xlsx" : "题库导出.xlsx";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 15000);
}
function levelRow(idx, item = {}) {
  return (
    '<div class="fields levelRow">' +
    field(
      "名称",
      "levelName",
      item.name || "",
      "text",
      "required maxlength=24",
    ) +
    num("累计答题门槛", "levelAnswers", item.answers ?? "", 0, 1000000) +
    btn("移除", "removeLevel", "", idx === 0) +
    "</div>"
  );
}
async function page(k, id) {
  if (k === "entrycards") {
    const { items: cards } = await api("entrycards");
    return (
      await Promise.all(
        Object.entries({ study: "开始学习", game: "立即闯关" }).map(
          async ([slot, name]) => {
            let preview = "";
            if (cards[slot]) {
              const res = await fetch("api/entrycards/" + slot + "/preview", {
                headers: { Authorization: "Bearer " + token },
                cache: "no-store",
              });
              if (res.ok) preview = await photoData(await res.blob());
            }
            return box(
              "<h2>" +
                name +
                "</h2>" +
                (preview
                  ? '<img class="entryPreview" alt="" src="data:image/jpeg;base64,' +
                    preview +
                    '">'
                  : "<p>默认背景</p>") +
                form(
                  "entryPhoto-" + slot,
                  '<input type="hidden" name="slot" value="' +
                    slot +
                    '">' +
                    '<input type="hidden" name="version" value="' +
                    esc(cards[slot] || "") +
                    '">' +
                    field(
                      "替换背景",
                      "photo",
                      "",
                      "file",
                      'required accept="image/jpeg,image/png,image/webp"',
                    ) +
                    '<p class="uploadHint">建议 1240 × 800 像素（31:20），5 MB 以内</p>' +
                    (cards[slot] ? btn("恢复默认", "resetEntry", slot) : ""),
                  "保存背景",
                ),
            );
          },
        ),
      )
    ).join("");
  }
  if (k === "aiproducts") {
    const item = await api("aiproducts");
    return form(
      "aiProduct",
      "<h2>陈皮</h2>" +
        '<input type="hidden" name="revision" value="' +
        item.revision +
        '">' +
        sel("显示商品卡", "enabled", yesno, +item.enabled) +
        field("商品名", "title", item.title, "text", "required maxlength=60") +
        field("微信分享口令", "share", item.share, "text", "maxlength=256") +
        field(
          "有赞或微信 HTTPS 商品链接",
          "url",
          item.url,
          "url",
          "maxlength=1000",
        ) +
        '<p class="uploadHint">有 HTTPS 链接时显示「查看商品」。只有分享口令时显示「复制商品口令」。</p>',
      "保存商品卡",
    );
  }
  if (k === "levels") {
    const data = await api("levels");
    return form(
      "rankForm",
      '<input type="hidden" name="revision" value="' +
        data.revision +
        '">' +
        '<div id="levelRows">' +
        data.items.map((item, idx) => levelRow(idx, item)).join("") +
        "</div>" +
        btn("添加等级", "addLevel"),
      "发布等级",
    );
  }
  if (k === "dashboard") {
    const d = await api("dashboard");
    return (
      '<div class="metrics">' +
      Object.entries({
        users: "学员",
        answers: "累计答题",
        passed: "首次通关",
        pending: "待处理积分",
        questions: "上架题目",
      })
        .map(([a, b]) => box("<span>" + b + "</span><b>" + d[a] + "</b>"))
        .join("") +
      "</div>"
    );
  }
  if (k === "config") {
    cfg = await api("config");
    const values = [
      ["每组知识点", "study", 1, 30],
      ["每局题数", "count", 1, 30],
      ["每局秒数", "seconds", 5, 1800],
      ["通关所需题数", "need", 1, 30],
      ["每日正式次数", "daily", 1, 30],
      ["首通积分", "reward", 0, 10000],
      ["护符单局上限", "cap", 1, 30],
    ];
    return form(
      "rule",
      '<div class="fields">' +
        values.map(([s, n, l, h]) => num(s, n, cfg[n], l, h)).join("") +
        sel("启用护符", "shield", yesno, +cfg.shield) +
        '</div><p class="note">生效版本 ' +
        cfg.revision +
        " · 新局采用新规则</p>",
      "发布规则",
    );
  }
  if (k === "questions") {
    items = (await api("questions")).items;
    if (id) {
      selected =
        id === "new"
          ? {
              stage: 1,
              live: false,
              theme: "本草入门",
              opts: ["", "", ""],
              key: 0,
            }
          : items.find((q) => q.id === id);
      if (!selected) throw Error("题目不存在");
      const q = selected;
      return (
        link("返回题库", "questions") +
        form(
          "question",
          field("知识点", "title", q.title) +
            field("卡片主题", "theme", q.theme) +
            num("所属关卡", "stage", q.stage, 1, 3) +
            field("拼音", "py", q.py, "text", "") +
            area("记忆句", "lead", q.lead, false) +
            area("扩展说明", "extra", q.extra, false) +
            area("闯关题面", "stem", q.stem) +
            q.opts
              .map((x, i) =>
                field("选项 " + String.fromCharCode(65 + i), "o" + i, x),
              )
              .join("") +
            sel(
              "正确选项",
              "key",
              [
                [0, "A"],
                [1, "B"],
                [2, "C"],
              ],
              q.key,
            ) +
            area("知识解析", "why", q.why) +
            sel("上架", "live", yesno, +q.live),
          "保存知识点",
        )
      );
    }
    return (
      '<div class="actions questionTools">' +
      '<a class="button primary" href="#questions/new">新增知识点</a>' +
      btn("下载模板", "sheetDownload", "template") +
      btn("导出题库", "sheetDownload", "export") +
      "</div>" +
      form(
        "sheetImport",
        field("导入题库", "sheet", "", "file", 'required accept=".xlsx"'),
        "导入表格",
      ) +
      form(
        "search",
        field("查找题目", "search", search, "search", ""),
        "查找",
      ) +
      box(
        table(
          ["知识点", "关卡", "状态", "操作"],
          items
            .filter((q) => (q.title + q.stem).includes(search))
            .map((q) => [
              esc(q.title),
              q.stage,
              q.live ? "上架" : "草稿",
              link("编辑", "questions/" + q.id) +
                " " +
                btn("删除", "askQuestion", q.id),
            ]),
        ),
      )
    );
  }
  if (k === "banners") {
    const data = await api("banners");
    items = data.items;
    return (
      form(
        "bannerTiming",
        '<div class="bannerTiming">' +
          num("轮播间隔（秒）", "seconds", data.seconds, 2, 60) +
          '<input type="hidden" name="revision" value="' +
          data.revision +
          '"></div>',
        "保存间隔",
      ) +
      form(
        "upload",
        field("图片名称", "title") +
          '<label>轮播图片<input type="file" accept="image/jpeg,image/png,image/webp" required name="photo"></label><p class="uploadHint">建议 1400 × 500 像素（14:5），5 MB 以内</p>',
        "上传并展示",
      ) +
      box(
        items
          .map(
            (v, i) =>
              '<div class="line"><b>' +
              esc(v.title) +
              "</b>　" +
              (v.live ? "展示中" : "已隐藏") +
              '<div class="actions">' +
              btn("上移", "up", v.id, !i) +
              btn("下移", "down", v.id, i === items.length - 1) +
              btn(v.live ? "隐藏" : "展示", "live", v.id) +
              btn("删除", "askBanner", v.id) +
              "</div></div>",
          )
          .join(""),
      )
    );
  }
  if (k === "users") {
    if (id === "new")
      return (
        link("返回学员", "users") +
        form(
          "newUser",
          field("昵称", "name") +
            field("学员登录账号", "login") +
            field(
              "初始密码（至少 12 位）",
              "password",
              "",
              "password",
              'required minlength="12"',
            ) +
            sel("已核验为店铺会员", "member", yesno, 0) +
            field("已核验的有赞账户标识", "account", "", "text", "") +
            '<p class="note">发分前请核对该标识与店铺的账号类型。</p>',
          "创建学员",
        )
      );
    const pg = Number(id) || 0;
    items = (await api("users?q=" + encodeURIComponent(search) + "&page=" + pg))
      .items;
    return (
      link("创建学员", "users/new") +
      form(
        "search",
        field("姓名、账号或完整学员号", "search", search, "search", ""),
        "查找",
      ) +
      box(
        table(
          ["学员", "账号", "等级", "答题", "护符", "操作"],
          items.map((u) => [
            esc(u.name),
            esc(u.login || u.id),
            esc(u.rank),
            u.answers,
            u.stock,
            btn("发护符", "grant", u.id) + " " + link("记录", "rounds/" + u.id),
          ]),
        ),
      ) +
      pager("users", items.length, pg)
    );
  }
  if (k === "rounds") {
    const user = id?.length === 32 ? id : "",
      pg = user ? Number(route()[2]) || 0 : Number(id) || 0;
    items = (await api("rounds?uid=" + user + "&page=" + pg)).items;
    return (
      box(
        table(
          ["学员", "关卡", "模式", "实际答对 / 已答", "状态", ""],
          items.map((r) => [
            esc(r.name),
            r.stage,
            r.practice ? "练习" : "正式",
            r.correct + " / " + r.answered,
            esc(states[r.status]),
            btn("逐题查看", "detail", r.id),
          ]),
        ),
      ) + pager("rounds" + (user ? "/" + user : ""), items.length, pg)
    );
  }
  if (k === "rewards") {
    const pg = Number(id) || 0;
    items = (await api("rewards?page=" + pg)).items;
    return (
      box(
        table(
          ["学员", "积分", "状态", "业务号 / 凭据", ""],
          items.map((r) => [
            esc(r.name),
            r.amount,
            esc(states[r.state]),
            esc(r.id) + "<br>" + esc(r.evidence || r.detail),
            ["blocked", "unknown"].includes(r.state)
              ? btn(r.proposer ? "复核" : "核对", "proof", r.id) +
                (r.proposer ? btn("撤回提议", "withdraw", r.id) : "")
              : "",
          ]),
        ),
      ) + pager("rewards", items.length, pg)
    );
  }
  const logs = (await api("audit")).items;
  return box(
    table(
      ["时间", "操作", "目标", "原因 / 凭据"],
      logs.map((x) => [
        stamp(x.created),
        esc(x.action),
        esc(x.target),
        esc(x.note),
      ]),
    ),
  );
}
async function draw() {
  if (!token) {
    role = null;
    login();
    return;
  }
  if (!role) {
    try {
      role = (await api("staff")).role;
    } catch (e) {
      msg(e.message);
      return;
    }
  }
  const version = ++generation,
    [raw, id] = route(),
    k = pages[raw] ? raw : "dashboard";
  $("exit").hidden = false;
  $("menu").innerHTML = Object.entries(pages)
    .filter(
      ([v]) =>
        role === "admin" ||
        role === "viewer" ||
        (
          {
            editor: [
              "dashboard",
              "questions",
              "config",
              "banners",
              "entrycards",
              "levels",
              "aiproducts",
            ],
            support: ["dashboard", "users", "rounds"],
            finance: ["dashboard", "rewards", "audit"],
          }[role] || []
        ).includes(v),
    )
    .map(
      ([v, n]) =>
        '<a class="' +
        (v === k ? "on" : "") +
        '" href="#' +
        v +
        '">' +
        n +
        "</a>",
    )
    .join("");
  try {
    const html = await page(k, id);
    if (version === generation) {
      view.innerHTML =
        "<h1>" + pages[k] + '</h1><div id="inline"></div>' + html;
      if (role === "viewer" || role === "support") {
        view
          .querySelectorAll(
            "form:not(#search) input,form:not(#search) select,form:not(#search) textarea,form:not(#search) button",
          )
          .forEach((el) => (el.disabled = true));
        view
          .querySelectorAll(
            'button[data-act]:not([data-act="detail"]):not([data-act="sheetDownload"]),a[href="#users/new"],a[href="#questions/new"]',
          )
          .forEach((el) => (el.hidden = true));
      }
    }
  } catch (e) {
    if (token) view.innerHTML = box(esc(e.message) + btn("重试", "redraw"));
  }
}
function inline(html) {
  $("inline").innerHTML = html;
  $("inline").scrollIntoView({ block: "start" });
}
view.addEventListener("click", async (e) => {
  const el = e.target.closest("[data-act]");
  if (!el || busy) return;
  const { act, id } = el.dataset;
  busy = true;
  try {
    if (act === "sheetDownload") return await downloadQuestions(id);
    if (act === "addLevel") {
      const rows = $("levelRows");
      if (rows.children.length >= 30) throw Error("最多可设置 30 级");
      rows.insertAdjacentHTML("beforeend", levelRow(rows.children.length));
      rows.lastElementChild.querySelector("input").focus();
      return;
    }
    if (act === "removeLevel") {
      el.closest(".levelRow").remove();
      return;
    }
    if (act === "resetEntry") {
      const version = el.closest("form").elements.version.value;
      await api("entrycards/" + id, { version, reset: true });
      return await draw();
    }
    if (act === "redraw") return await draw();
    if (act === "cancel") {
      inline("");
      return;
    }
    if (act === "askQuestion" || act === "askBanner") {
      inline(
        '<div class="confirm">确认删除「' +
          esc(items.find((x) => x.id === id).title) +
          "」？ " +
          btn("确认删除", act === "askQuestion" ? "deleteQ" : "deleteB", id) +
          btn("取消", "cancel") +
          "</div>",
      );
      return;
    }
    if (act === "grant") {
      selected = { id };
      inline(
        form(
          "grant",
          num("发放枚数", "qty", 1, 1, 100) + field("发放原因", "reason"),
          "确认发放",
        ),
      );
      return;
    }
    if (act === "withdraw") {
      await api("rewards/" + id + "/withdraw", {});
      await draw();
      return;
    }
    if (act === "proof") {
      selected = items.find((r) => r.id === id);
      inline(
        form(
          "proof",
          sel(
            "有赞外账核对结果",
            "decision",
            [
              ["confirmed", "已确认同笔到账"],
              ["not_received", "已证实未受理"],
            ],
            selected.proposed || "confirmed",
          ) + field("核对凭据或工单号", "proof", selected.evidence || ""),
          "提交核对",
        ),
      );
      return;
    }
    if (act === "detail") {
      const r = await api("rounds/" + id);
      inline(
        box(
          table(
            ["题面", "正确答案", "学员作答", "抵消"],
            r.items.map((q) => [
              esc(q.stem),
              esc(q.right),
              esc(q.answer),
              q.shield ? "是" : "否",
            ]),
          ),
        ),
      );
      return;
    }
    if (act === "deleteQ")
      await api(
        "questions/" + id,
        { rev: items.find((x) => x.id === id).rev },
        "DELETE",
      );
    else
      await api("banners/" + id, {
        action: act === "deleteB" ? "delete" : act,
        ...(act === "live"
          ? { live: !items.find((x) => x.id === id).live }
          : {}),
      });
    await draw();
  } catch (err) {
    msg(err.message);
  } finally {
    busy = false;
  }
});
function photoData(file) {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(r.result.split(",")[1]);
    r.onerror = () => reject(Error("读取文件失败"));
    r.readAsDataURL(file);
  });
}
view.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (busy) return;
  busy = true;
  const f = e.target,
    d = Object.fromEntries(new FormData(f));
  try {
    switch (f.id.split("-")[0]) {
      case "entryPhoto":
        if (d.photo.size > 5 * 1024 * 1024) throw Error("图片超过 5 MB");
        await api("entrycards/" + d.slot, {
          version: d.version || null,
          data: await photoData(d.photo),
        });
        break;
      case "aiProduct":
        await api("aiproducts", {
          ...d,
          revision: Number(d.revision),
          enabled: d.enabled === "1",
        });
        break;
      case "rankForm": {
        const items = [...f.querySelectorAll(".levelRow")].map((row) => ({
          name: row.querySelector('[name="levelName"]').value,
          answers: Number(row.querySelector('[name="levelAnswers"]').value),
        }));
        await api("levels", { revision: Number(d.revision), items });
        break;
      }
      case "sheetImport": {
        if (!d.sheet.size || d.sheet.size > 5 * 1024 * 1024)
          throw Error("请选择不超过 5 MB 的 XLSX 表格");
        const result = await api("questions/import", {
          data: await photoData(d.sheet),
        });
        await draw();
        msg(
          `已导入 · 新增 ${result.added} · 更新 ${result.updated} · 未变更 ${result.unchanged}`,
        );
        return;
      }
      case "login": {
        const out = await api("login", d);
        token = out.token;
        sessionStorage.setItem("lr-admin", token);
        break;
      }
      case "search":
        search = d.search;
        break;
      case "rule": {
        const b = { revision: cfg.revision };
        for (const [k, v] of Object.entries(d))
          b[k] = k === "shield" ? v === "1" : Number(v);
        await api("config", b);
        break;
      }
      case "question": {
        const b = {
          ...d,
          stage: +d.stage,
          key: +d.key,
          live: d.live === "1",
          opts: [d.o0, d.o1, d.o2],
          rev: selected.rev,
        };
        await api(
          "questions" + (selected.id ? "/" + selected.id : ""),
          b,
          selected.id ? "PUT" : "POST",
        );
        go("questions");
        return;
      }
      case "bannerTiming":
        await api("banners/timing", {
          seconds: Number(d.seconds),
          revision: Number(d.revision),
        });
        break;
      case "upload":
        if (d.photo.size > 5 * 1024 * 1024) throw Error("图片超过 5 MB");
        await api("banners", {
          title: d.title,
          data: await photoData(d.photo),
        });
        break;
      case "newUser":
        await api("users", { ...d, member: d.member === "1" });
        go("users");
        return;
      case "grant":
        await api("users/" + selected.id + "/grant", {
          qty: +d.qty,
          reason: d.reason,
        });
        break;
      case "proof":
        await api("rewards/" + selected.id + "/reconcile", d);
        break;
    }
    await draw();
    if (!["login", "search"].includes(f.id)) msg("已保存");
  } catch (err) {
    msg(err.message);
  } finally {
    busy = false;
  }
});
$("exit").onclick = async () => {
  try {
    await api("logout", {});
    sessionStorage.removeItem("lr-admin");
    token = null;
    login();
  } catch (e) {
    msg(e.message);
  }
};
window.addEventListener("hashchange", () => {
  search = "";
  draw();
});
draw();
