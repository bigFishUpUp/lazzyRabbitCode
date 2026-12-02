"use strict";
const base = window.LANTU_API.replace(/\/$/, "");
const root = document.querySelector("#app"),
  dock = document.querySelector("#actions");
const ratingNames = { again: "不认识", maybe: "有点模糊", know: "记住了" };
const statuses = {
  active: "进行中",
  passed: "已通关",
  failed: "未通过",
  timeout: "已超时",
  queued: "待转入",
  sending: "转入中",
  sent: "转入成功",
  unknown: "待核对",
  blocked: "转入受阻",
};
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const button = (label, action, value = "", cls = "sub", disabled = false) =>
  `<button type="button" class="${cls}" data-act="${action}" data-val="${esc(value)}" ${disabled ? "disabled" : ""}>${esc(label)}</button>`;
const link = (label, to, cls = "line") =>
  `<a class="${cls}" href="#${esc(to)}">${esc(label)}</a>`;
const group = (html) => '<section class="box">' + html + "</section>";
const badge = (s) => '<span class="badge">' + esc(s) + "</span>";
const clock = (s) =>
  String(Math.floor(Math.max(0, s) / 60)).padStart(2, "0") +
  ":" +
  String(Math.max(0, s) % 60).padStart(2, "0");
const stamp = (ms) =>
  new Date(ms).toLocaleString("zh-CN", {
    timeZone: "Asia/Shanghai",
    hour12: false,
  });
const where = () => location.hash.slice(1).split("/");
function save(k, v) {
  try {
    if (v === null) localStorage.removeItem(k);
    else localStorage.setItem(k, v);
  } catch {}
}
function read(k) {
  try {
    return localStorage.getItem(k);
  } catch {
    return null;
  }
}
let key = read("lr-player-v1"),
  publicData,
  me,
  round,
  study,
  library = [],
  wrong = [],
  rewards = [],
  review,
  answer = null;
let libFilter = "all",
  query = "",
  singleBack = false,
  tabWrong = false,
  locked = false,
  renderVersion = 0,
  deadline = 0;
const pending = new Map();
function notice(msg) {
  const el = document.querySelector("#notice");
  el.textContent = msg;
  clearTimeout(notice.timer);
  notice.timer = setTimeout(() => (el.textContent = ""), 3500);
}
async function api(path, data, method = data === undefined ? "GET" : "POST") {
  const body = data === undefined ? undefined : JSON.stringify(data),
    headers = {};
  if (key) headers.Authorization = "Bearer " + key;
  const retryId = key + "|" + method + "|" + path + "|" + body;
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    if (path !== "/ai") {
      if (!pending.has(retryId)) pending.set(retryId, crypto.randomUUID());
      headers["Idempotency-Key"] = pending.get(retryId);
    }
  }
  let res;
  try {
    res = await fetch(base + path, {
      method,
      headers,
      body,
      cache: "no-store",
      credentials: "omit",
    });
  } catch {
    throw Error("连接不到学堂服务，请检查网络后重试");
  }
  const out = await res.json().catch(() => ({ error: "服务响应异常" }));
  if (res.status < 500) pending.delete(retryId);
  if (!res.ok) {
    if (res.status === 401 && path !== "/login" && key) {
      if (path === "/ai") aiTurns = [];
      key = null;
      save("lr-player-v1", null);
    }
    throw Error(out.error || "请求失败");
  }
  return out;
}
let guestRequest = null;
async function ensureAccount() {
  if (key) return;
  if (!guestRequest)
    guestRequest = api("/guest", {})
      .then((r) => storeToken(r.token))
      .finally(() => (guestRequest = null));
  await guestRequest;
}
function storeToken(t) {
  if (key !== t) resetAI();
  key = t;
  save("lr-player-v1", t);
  pending.clear();
}
function go(path) {
  if (location.hash === "#" + path) render();
  else location.hash = path;
}
function setNav(route) {
  const tab = ["library", "study", "card"].includes(route)
    ? "library"
    : ["map", "round", "brief"].includes(route)
      ? "map"
      : route === "home"
        ? "home"
        : "me";
  document
    .querySelectorAll("nav a")
    .forEach((a) => a.classList.toggle("on", a.hash === "#" + tab));
}
function entryBackground(slot) {
  const version = publicData.entry_cards?.[slot];
  return /^[a-f0-9]{32}$/.test(version)
    ? ' style="--card-image:url(' +
        esc(base + "/entry-media/" + slot + "/" + version) +
        ')"'
    : "";
}
function levelCard(full = false) {
  const { answers, current, next, items } = me.progress;
  return group(
    '<div class="row"><h2>等级进度</h2>' +
      badge("Lv." + me.level + " " + me.rank) +
      "</div>" +
      "<p>已答 " +
      answers +
      " 题" +
      (next
        ? " · 距 " +
          esc(next.name) +
          " 还差 " +
          (next.answers - answers) +
          " 题"
        : " · 已达最高等级") +
      "</p>" +
      '<progress aria-label="当前等级进度" max="' +
      (next ? next.answers - current : 1) +
      '" value="' +
      (next ? answers - current : 1) +
      '"></progress>' +
      (full
        ? '<ol class="rankSteps">' +
          items
            .map(
              (item, i) =>
                "<li" +
                (i + 1 === me.level ? ' aria-current="step"' : "") +
                "><b>" +
                esc(item.name) +
                "</b><span>" +
                item.answers +
                " 题</span></li>",
            )
            .join("") +
          "</ol>"
        : link("查看等级阶梯", "levels")),
  );
}
function carouselDots(count) {
  if (count < 2) return "";
  return (
    '<div class="carouselDots" aria-hidden="true">' +
    Array.from(
      { length: Math.min(count, 3) },
      (_, i) => "<span" + (i === 0 ? ' class="on"' : "") + "></span>",
    ).join("") +
    "</div>"
  );
}
function home() {
  const list = publicData.banners;
  const banners = list.length
    ? `<div class="slider"><div class="strip" tabindex="0" role="region" aria-label="学堂轮播图">${list.map((x) => `<div class="banner">${x.has_photo ? '<img draggable="false" src="' + base + "/media/" + x.id + '" alt="' + esc(x.title) + '">' : "<h2>" + esc(x.title) + "</h2>"}</div>`).join("")}</div>${carouselDots(list.length)}</div>`
    : "";
  return (
    "<h1>懒兔子的中医学堂</h1>" +
    banners +
    '<div class="tiles"><a class="entry studyEntry" href="#study"' +
    entryBackground("study") +
    "><b>开始学习</b><small>" +
    publicData.rules.study +
    ' 张知识卡</small></a><a class="entry gameEntry" href="#map"' +
    entryBackground("game") +
    "><b>立即闯关</b><small>" +
    publicData.rules.count +
    " 题 · " +
    clock(publicData.rules.seconds) +
    "</small></a></div>" +
    group(
      '<div class="row"><h2>我的进度</h2>' +
        '<a class="badge" href="#levels">' +
        esc(me.rank) +
        "</a>" +
        "</div>" +
        link("知识卡库 · 已学 " + me.stats.learned + " 张", "library") +
        link("闯关手册 · 已通 " + me.clears + " 关", "map") +
        (me.active ? link("继续未完成的挑战", "round/" + me.active) : ""),
    )
  );
}
function flash(q, back, session, fav) {
  const toolbar =
    '<div class="toolbar">' +
    link("‹ 卡库", "library", "") +
    "<h1>学习卡片</h1><span>" +
    (session ? session.pos + 1 + " / " + session.total : "") +
    "</span>" +
    button(fav ? "★ 已收藏" : "☆ 收藏", "fav", q.id, "star") +
    "</div>";
  const art =
    q.id === "K05"
      ? '<img src="assets/chenpi.webp" alt="陈皮">'
      : esc(q.title[0]);
  const face = back
    ? '<div class="row">' +
      badge(q.theme) +
      button("看正面", "flip") +
      "</div><h2>" +
      esc(q.title) +
      "</h2>" +
      (q.lead ? "<blockquote>" + esc(q.lead) + "</blockquote>" : "") +
      '<h3>记住这一点</h3><p class="core">' +
      esc(q.why) +
      "</p>" +
      (q.extra ? "<h3>多知道一点</h3><p>" + esc(q.extra) + "</p>" : "")
    : badge(q.theme) +
      '<div class="plate">' +
      art +
      "</div><h2>" +
      esc(q.title) +
      "</h2><div>" +
      esc(q.py) +
      "</div><p>" +
      esc(q.lead) +
      "</p>";
  dock.innerHTML = back
    ? session
      ? Object.entries(ratingNames)
          .map(([k, v]) => button(v, "rate", k, k))
          .join("")
      : ""
    : button("翻开知识卡", "flip", "", "");
  return (
    toolbar +
    (session
      ? '<div class="bar"><i style="width:' +
        Math.round((session.pos / session.total) * 100) +
        '%"></i></div>'
      : "") +
    '<article class="card ' +
    (back ? "back" : "front") +
    '" data-act="flip">' +
    face +
    "</article>"
  );
}
function studyPage() {
  if (study.done)
    return (
      "<h1>本组已完成</h1>" +
      group(
        study.summary
          .map(
            (s) =>
              '<div class="row line"><b>' +
              esc(s.title) +
              "</b>" +
              badge(ratingNames[s.rating]) +
              "</div>",
          )
          .join("") +
          button("再学一组", "newStudy", "", "") +
          link("去闯关", "map"),
      )
    );
  return flash(study.card, study.back, study, study.favorite);
}
function libRows() {
  const list = library.filter(
    (q) =>
      (q.title + (q.py || "") + q.theme).includes(query) &&
      (libFilter === "all" || (libFilter === "fav" ? q.favorite : !q.rating)),
  );
  const themes = [...new Set(list.map((q) => q.theme))];
  return (
    themes
      .map((t) =>
        group(
          "<h2>" +
            esc(t) +
            "</h2>" +
            list
              .filter((q) => q.theme === t)
              .map((q) =>
                q.available
                  ? link(
                      q.title + "　" + (ratingNames[q.rating] || "未学"),
                      "card/" + q.id,
                    )
                  : "<p>" + esc(q.title) + " · 第 " + q.stage + " 关开放</p>",
              )
              .join(""),
        ),
      )
      .join("") || group("没有匹配的知识卡")
  );
}
function libPage() {
  return (
    '<div class="row"><h1>我的知识卡库</h1>' +
    link("开始学习", "study", "btn") +
    '</div><input id="filter" aria-label="搜索知识卡" placeholder="找一味药、一个概念" value="' +
    esc(query) +
    '"><div class="controls">' +
    [
      ["all", "全部"],
      ["fav", "我的收藏"],
      ["new", "还没学过"],
    ]
      .map(([k, v]) => button(v, "filter", k, libFilter === k ? "on" : "sub"))
      .join("") +
    '</div><div id="cards">' +
    libRows() +
    "</div>"
  );
}
function mapPage() {
  return (
    "<h1>闯关手册</h1>" +
    badge("今日正式挑战 " + me.daily_used + " / " + publicData.rules.daily) +
    (me.active ? link("继续挑战", "round/" + me.active, "btn") : "") +
    publicData.stages
      .map((n, i) =>
        i + 1 <= me.open_stage
          ? link(
              "第 " +
                (i + 1) +
                " 关　" +
                n +
                (i + 1 <= me.clears ? " · 已通关" : "　›"),
              "brief/" + (i + 1),
            )
          : group("第 " + (i + 1) + " 关　" + esc(n) + " · 待解锁"),
      )
      .join("")
  );
}
function brief(i) {
  const g = publicData.rules;
  if (!(i >= 1 && i <= me.open_stage)) return mapPage();
  return (
    link("‹ 闯关手册", "map", "") +
    "<h1>" +
    esc(publicData.stages[i - 1]) +
    "</h1>" +
    group(
      "<h2>" +
        g.count +
        " 题 · " +
        clock(g.seconds) +
        "</h2><p>答完并达到 " +
        g.need +
        " 题即可通关，首通奖励 " +
        g.reward +
        " 积分。</p>" +
        (g.shield && g.need > 1
          ? "<p>本局可用 " + Math.min(g.cap, g.need - 1) + " 枚护符</p>"
          : "") +
        '<div class="controls">' +
        (me.active
          ? link("继续当前挑战", "round/" + me.active, "btn")
          : (i > me.clears
              ? button(
                  me.member ? "正式挑战" : "需会员账号",
                  "start",
                  i + "|rank",
                  "",
                  !me.member || me.daily_used >= g.daily,
                )
              : "") + button("自由练习", "start", i + "|practice")) +
        "</div>",
    )
  );
}
function roundPage() {
  const r = round;
  if (r.status !== "active")
    return (
      "<h1>" +
      esc(statuses[r.status]) +
      "</h1>" +
      group(
        "<h2>" +
          r.correct +
          " / " +
          r.total +
          "</h2><p>实际答对 " +
          r.correct +
          " 题 · 护符抵消 " +
          r.used +
          " 题</p>" +
          (r.reward
            ? link(
                "首通 +" +
                  r.reward.amount +
                  " 积分 · " +
                  statuses[r.reward.state],
                "wallet",
              )
            : "") +
          link("返回闯关手册", "map"),
      ) +
      r.review
        .map(
          (q, i) =>
            '<details class="box"><summary>第 ' +
            (i + 1) +
            " 题 · " +
            (!q.answer
              ? "未答"
              : q.answer.ok
                ? "答对"
                : q.answer.shield
                  ? "已抵消"
                  : "答错") +
            "</summary><p>" +
            esc(q.stem) +
            "</p><p>正确答案　" +
            esc(q.opts[q.key]) +
            "</p>" +
            esc(q.why) +
            "</details>",
        )
        .join("")
    );
  const q = r.question,
    f = r.feedback;
  return (
    '<div class="row"><h1>' +
    esc(publicData.stages[r.stage - 1]) +
    '</h1><b id="timer" class="stat">' +
    clock(Math.ceil((deadline - performance.now()) / 1000)) +
    "</b></div>" +
    group(
      badge("第 " + (r.pos + 1) + " / " + r.total + " 题") +
        "<h2>" +
        esc(q.stem) +
        "</h2>" +
        q.opts
          .map((v, i) =>
            button(
              String.fromCharCode(65 + i) +
                "　" +
                v +
                (f && i === f.key ? " ✓" : ""),
              "choice",
              i,
              "choice " + ((f ? f.choice : answer) === i ? "sel" : ""),
              !!f,
            ),
          )
          .join("") +
        (f
          ? "<p>" +
            esc(f.why) +
            "</p>" +
            (f.shield ? badge("已抵消") : "") +
            '<div class="controls">' +
            (r.can_shield ? button("使用护符", "shield") : "") +
            button(
              r.pos === r.total - 1 ? "结算本局" : "下一题",
              "next",
              "",
              "",
            ) +
            "</div>"
          : button("确认答案", "submit", "", "", answer === null)),
    )
  );
}
function personal() {
  const s = me.stats;
  return (
    "<h1>个人中心</h1>" +
    group(
      '<div class="row"><h2>' +
        esc(me.name) +
        "</h2>" +
        link("切换账号", "account", "") +
        "</div><small>" +
        esc(me.login || me.id) +
        " · " +
        (me.member ? "店铺会员" : "访客") +
        "</small>",
    ) +
    '<a class="box balance" href="#wallet">学堂已转入有赞<b class="number">' +
    s.points +
    " 积分</b>查看明细 ›</a>" +
    group(
      '<div class="row"><h2>学习足迹</h2>' +
        badge("Lv." + me.level + " " + me.rank) +
        '</div><div class="tiles">' +
        [
          [s.learned, "已学知识点"],
          [s.games, "累计闯关"],
          [me.clears, "已通关卡"],
        ]
          .map(
            ([v, l]) => '<span><b class="number">' + v + "</b>" + l + "</span>",
          )
          .join("") +
        "</div>",
    ) +
    levelCard() +
    group("<h2>转入动态</h2>" + rewardRows(rewards.slice(0, 2), false)) +
    link("答题历史", "history") +
    link("错题本", "wrong") +
    group("抵错护符　" + me.stock + " 枚")
  );
}
function rewardRows(items, details) {
  return (
    items
      .map(
        (r) =>
          '<div class="line"><div class="row"><b>+' +
          r.amount +
          " 积分</b>" +
          badge(statuses[r.state]) +
          "</div><small>" +
          esc(publicData.stages[r.stage - 1]) +
          " · " +
          stamp(r.created) +
          "</small>" +
          (details
            ? r.events
                .map(
                  (e) =>
                    "<div>" +
                    stamp(e.t) +
                    "　" +
                    esc(statuses[e.state]) +
                    "</div>",
                )
                .join("")
            : "") +
          "</div>",
      )
      .join("") || '<p class="muted">暂无转入记录</p>'
  );
}
function wrongPage() {
  if (review) {
    const q = review.q,
      f = review.feedback;
    return (
      "<h1>错题重练</h1>" +
      group(
        "<h2>" +
          esc(q.stem) +
          "</h2>" +
          q.opts
            .map((v, i) =>
              button(
                v + (f && f.key === i ? " ✓" : ""),
                "reviewAnswer",
                i,
                "choice",
                !!f,
              ),
            )
            .join("") +
          (f ? "<p>" + esc(f.why) + "</p>" : "") +
          button("返回错题本", "closeReview"),
      )
    );
  }
  return (
    '<h1>错题本</h1><div class="controls">' +
    button("待复习", "wrongTab", "0", !tabWrong ? "on" : "sub") +
    button("已掌握", "wrongTab", "1", tabWrong ? "on" : "sub") +
    "</div>" +
    (wrong
      .filter((q) => !!q.mastered === tabWrong)
      .map((q) =>
        group(
          '<div class="row"><b>' +
            esc(q.title) +
            " · " +
            q.misses +
            " 次</b>" +
            button("重练", "review", q.qid) +
            "</div>",
        ),
      )
      .join("") || group("暂无记录"))
  );
}
function account() {
  return (
    '<h1>登录学堂</h1><form class="box" id="loginForm"><label>学员账号<input name="login" required autocomplete="username"></label><label>密码<input name="password" type="password" required autocomplete="current-password"></label><button>登录</button></form>' +
    (publicData.login_url && publicData.login_url.startsWith("https://")
      ? '<a class="btn" href="' +
        esc(publicData.login_url) +
        '">店铺授权登录</a>'
      : "") +
    button("退出当前账号", "logout")
  );
}
async function render() {
  const version = ++renderVersion,
    [route = "home", id] = where(),
    p = route || "home";
  dock.innerHTML = "";
  setNav(p);
  document.querySelector("#askAI").hidden = p !== "home";
  try {
    await ensureAccount();
    const [pub, user] = await Promise.all([api("/public"), api("/me")]);
    if (version !== renderVersion) return;
    publicData = pub;
    me = user;
    let html;
    switch (p) {
      case "home":
        html = home();
        break;
      case "account":
        html = account();
        break;
      case "map":
        html = mapPage();
        break;
      case "brief":
        html = brief(Number(id));
        break;
      case "study": {
        const data = await api("/study", {});
        if (version !== renderVersion) return;
        study = data;
        html = studyPage();
        break;
      }
      case "library":
      case "card": {
        const data = await api("/library");
        if (version !== renderVersion) return;
        library = data.items;
        const q = library.find((x) => x.id === id && x.available);
        html =
          p === "card" && q
            ? flash(q, singleBack, null, q.favorite)
            : libPage();
        break;
      }
      case "round": {
        const r = await api("/rounds/" + id);
        if (version !== renderVersion) return;
        round = r;
        deadline = performance.now() + r.deadline - r.server_now;
        html = roundPage();
        break;
      }
      case "levels":
        html = link("‹ 个人中心", "me", "") + levelCard(true);
        break;
      case "me":
      case "wallet": {
        const data = await api("/rewards");
        if (version !== renderVersion) return;
        rewards = data.items;
        me.stats.points = data.confirmed;
        html =
          p === "me"
            ? personal()
            : "<h1>我的积分</h1>" +
              group("学堂已转入有赞　" + me.stats.points + " 积分") +
              rewardRows(rewards, true);
        break;
      }
      case "history": {
        const page = Math.max(0, Number(id) || 0),
          data = await api("/history?page=" + page);
        html =
          "<h1>答题历史</h1>" +
          (data.items
            .map((r) =>
              link(
                publicData.stages[r.stage - 1] +
                  " · " +
                  statuses[r.status] +
                  " · " +
                  stamp(r.started),
                "round/" + r.id,
              ),
            )
            .join("") || group("暂无记录")) +
          (page ? link("上一页", "history/" + (page - 1)) : "") +
          (data.items.length === 50
            ? link("下一页", "history/" + (page + 1))
            : "");
        break;
      }
      case "wrong": {
        const data = await api("/wrong");
        if (version !== renderVersion) return;
        wrong = data.items;
        html = wrongPage();
        break;
      }
      default:
        html = home();
    }
    if (version === renderVersion) {
      root.innerHTML = html;
      scheduleCarousel(root.querySelector(".strip"));
    }
  } catch (e) {
    if (version === renderVersion) {
      root.innerHTML = group(
        esc(e.message) +
          '<div class="controls">' +
          button("重试", "reload") +
          "</div>",
      );
      dock.innerHTML = "";
    }
  }
}
async function act(k, v) {
  const [route, id] = where();
  switch (k) {
    case "reload":
      return render();
    case "filter":
      libFilter = v;
      root.innerHTML = libPage();
      return;
    case "newStudy":
      study = await api("/study", { new: true });
      root.innerHTML = studyPage();
      scrollTo(0, 0);
      return;
    case "flip":
      if (route === "card") {
        singleBack = !singleBack;
        const q = library.find((x) => x.id === id);
        root.innerHTML = flash(q, singleBack, null, q.favorite);
        return;
      }
      study = await api("/study/face", {
        batch: study.batch,
        pos: study.pos,
        back: !study.back,
      });
      root.innerHTML = studyPage();
      return;
    case "fav": {
      const q = route === "study" ? study : library.find((x) => x.id === v);
      q.favorite = (
        await api("/favorites/" + v, { favorite: !q.favorite })
      ).favorite;
      root.innerHTML =
        route === "study"
          ? studyPage()
          : flash(q, singleBack, null, q.favorite);
      return;
    }
    case "rate":
      study = await api("/study/rate", {
        batch: study.batch,
        pos: study.pos,
        rating: v,
      });
      dock.innerHTML = "";
      root.innerHTML = studyPage();
      scrollTo(0, 0);
      return;
    case "start": {
      const [stage, mode] = v.split("|");
      const r = await api("/rounds", {
        stage: Number(stage),
        practice: mode === "practice",
      });
      go("round/" + r.id);
      return;
    }
    case "choice":
      answer = Number(v);
      root.innerHTML = roundPage();
      return;
    case "submit":
    case "next":
    case "shield": {
      const r = await api(
        "/rounds/" + round.id + "/" + (k === "submit" ? "answer" : k),
        { pos: round.pos, ...(k === "submit" ? { choice: answer } : {}) },
      );
      answer = null;
      round = r;
      deadline = performance.now() + r.deadline - r.server_now;
      root.innerHTML = roundPage();
      return;
    }
    case "wrongTab":
      tabWrong = v === "1";
      root.innerHTML = wrongPage();
      return;
    case "review":
      review = { q: wrong.find((q) => q.qid === v) };
      root.innerHTML = wrongPage();
      return;
    case "reviewAnswer":
      review.feedback = await api("/wrong/" + review.q.qid, {
        choice: Number(v),
      });
      root.innerHTML = wrongPage();
      return;
    case "closeReview":
      review = null;
      return render();
    case "logout":
      await api("/logout", {});
      storeToken((await api("/guest", {})).token);
      go("me");
      return;
  }
}
document.addEventListener("click", async (e) => {
  const el = e.target.closest("[data-act]");
  if (!el || el.disabled || locked) return;
  if (el.matches(".card") && getSelection()?.toString()) return;
  locked = true;
  const before = location.hash;
  try {
    await act(el.dataset.act, el.dataset.val);
  } catch (err) {
    notice(err.message);
  } finally {
    locked = false;
    if (location.hash !== before) render();
  }
});
document.addEventListener("input", (e) => {
  if (e.target.id === "filter") {
    query = e.target.value;
    document.querySelector("#cards").innerHTML = libRows();
  }
});
document.addEventListener("submit", async (e) => {
  if (e.target.id !== "loginForm") return;
  e.preventDefault();
  if (locked) return;
  locked = true;
  try {
    const data = Object.fromEntries(new FormData(e.target));
    storeToken((await api("/login", data)).token);
    go("me");
  } catch (err) {
    notice(err.message);
  } finally {
    locked = false;
  }
});
const aiPanel = document.querySelector("#aiPanel"),
  aiLog = document.querySelector("#aiLog"),
  aiInput = document.querySelector("#aiInput"),
  aiSend = document.querySelector("#aiSend"),
  aiStatus = document.querySelector("#aiStatus");
let aiTurns = [],
  aiGeneration = 0,
  aiBusy = false;
async function copyProduct(share, field) {
  try {
    await navigator.clipboard.writeText(share);
    aiStatus.textContent = "已复制。可在微信聊天里粘贴并打开。";
  } catch {
    field.hidden = false;
    field.focus();
    field.select();
    aiStatus.textContent = "请长按复制，再粘贴到微信聊天中。";
  }
}

function showProduct(item) {
  const card = document.createElement("aside");
  card.className = "aiProduct";
  const label = document.createElement("small");
  label.textContent = "店铺相关商品";
  const name = document.createElement("strong");
  name.textContent = item.title;
  card.append(label, name);
  if (item.url && item.url.startsWith("https://")) {
    const link = document.createElement("a");
    link.className = "btn";
    link.href = item.url;
    link.textContent = "查看商品";
    card.append(link);
  } else if (item.share) {
    const action = document.createElement("button");
    action.type = "button";
    action.textContent = "复制商品口令";
    const field = document.createElement("input");
    field.setAttribute("aria-label", "商品口令");
    field.value = item.share;
    field.hidden = true;
    field.readOnly = true;
    action.addEventListener("click", () => copyProduct(item.share, field));
    card.append(action, field);
  }
  return card;
}

function showAI() {
  aiLog.replaceChildren();
  if (!aiTurns.length) {
    const hint = document.createElement("p");
    hint.className = "aiHint";
    hint.textContent = "聊聊中医知识。请勿输入个人病历或联系方式。";
    aiLog.append(hint);
  }
  for (const turn of aiTurns) {
    const row = document.createElement(turn.sections?.length ? "div" : "p");
    row.className = "aiBubble " + turn.role;
    if (turn.sections?.length) {
      for (const item of turn.sections) {
        const section = document.createElement("section");
        const heading = document.createElement("strong");
        heading.textContent = item.title;
        const content = document.createElement("p");
        content.textContent = item.text;
        section.append(heading, content);
        row.append(section);
      }
    } else row.textContent = turn.content;
    aiLog.append(row);
    if (turn.product) aiLog.append(showProduct(turn.product));
  }
  aiLog.scrollTop = aiLog.scrollHeight;
}
function resetAI() {
  aiGeneration++;
  aiTurns = [];
  aiInput.value = "";
  aiStatus.textContent = "";
  aiBusy = aiSend.disabled = false;
  showAI();
}
document.querySelector("#askAI").addEventListener("click", () => {
  showAI();
  aiPanel.showModal();
});
document
  .querySelector("#aiClose")
  .addEventListener("click", () => aiPanel.close());
document.querySelector("#aiNew").addEventListener("click", resetAI);
document.querySelector("#aiForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const content = aiInput.value.trim();
  if (aiBusy || !content) return;
  const startingToken = key;
  try {
    await ensureAccount();
  } catch (err) {
    aiStatus.textContent = err.message;
    return;
  }
  if (
    aiBusy ||
    !aiPanel.open ||
    (startingToken && aiInput.value.trim() !== content)
  )
    return;
  const epoch = aiGeneration;
  const user = { role: "user", content };
  aiBusy = aiSend.disabled = true;
  aiInput.value = "";
  aiStatus.textContent = "正在回复…";
  const context = aiTurns
    .slice(-8)
    .map(({ role, content }) => ({ role, content }));
  aiTurns.push(user);
  showAI();
  try {
    const result = await api("/ai", { messages: [...context, user] });
    if (epoch !== aiGeneration) return;
    aiTurns.push({
      role: "assistant",
      content: result.reply,
      sections: result.sections,
      product: result.product,
    });
    aiStatus.textContent = "";
    showAI();
  } catch (err) {
    if (epoch !== aiGeneration) return;
    aiTurns.pop();
    if (!aiInput.value) aiInput.value = content;
    aiStatus.textContent = err.message;
    showAI();
  } finally {
    if (epoch === aiGeneration) aiBusy = aiSend.disabled = false;
  }
});
addEventListener("hashchange", () => {
  if (aiPanel.open) aiPanel.close();
  singleBack = false;
  answer = null;
  review = null;
  scrollTo(0, 0);
  render();
});
let refreshing = false;
async function refresh() {
  if (refreshing || locked) return;
  refreshing = true;
  try {
    await render();
  } finally {
    refreshing = false;
  }
}
setInterval(() => {
  const t = document.querySelector("#timer");
  if (t && where()[0] === "round") {
    const sec = Math.ceil((deadline - performance.now()) / 1000);
    t.textContent = clock(sec);
    if (sec <= 0 && !document.hidden) refresh();
  }
}, 350);
setInterval(() => {
  if (
    !document.hidden &&
    ["wallet", "me"].includes(where()[0]) &&
    rewards.some((r) =>
      ["queued", "sending", "unknown", "blocked"].includes(r.state),
    )
  )
    refresh();
}, 3500);
let edgeTouch = null,
  carouselTimer;
document.addEventListener(
  "touchstart",
  (e) => {
    const strip = e.target.closest(".strip");
    if (!strip || e.touches.length !== 1) return;
    edgeTouch = {
      strip,
      x: e.touches[0].clientX,
      y: e.touches[0].clientY,
      first: strip.scrollLeft < 2,
      last: strip.scrollLeft + strip.clientWidth >= strip.scrollWidth - 2,
    };
  },
  { passive: true },
);
document.addEventListener(
  "touchend",
  (e) => {
    const edge = edgeTouch;
    edgeTouch = null;
    if (!edge || !edge.strip.isConnected) return;
    const dx = e.changedTouches[0].clientX - edge.x,
      dy = e.changedTouches[0].clientY - edge.y;
    if (Math.abs(dx) < 42 || Math.abs(dx) <= Math.abs(dy)) return;
    scheduleCarousel(edge.strip);
    if (edge.first && dx > 0)
      edge.strip.scrollTo({
        left: edge.strip.scrollWidth,
        behavior: "instant",
      });
    if (edge.last && dx < 0)
      edge.strip.scrollTo({ left: 0, behavior: "instant" });
  },
  { passive: true },
);
document.addEventListener("touchcancel", () => {
  edgeTouch = null;
});
function scheduleCarousel(strip) {
  clearTimeout(carouselTimer);
  if (!strip || strip.children.length < 2) return;
  carouselTimer = setTimeout(
    () => {
      if (!strip.isConnected) return;
      if (
        !edgeTouch &&
        !document.hidden &&
        !strip.matches(":focus-within") &&
        !matchMedia("(prefers-reduced-motion: reduce)").matches &&
        !(matchMedia("(hover:hover)").matches && strip.matches(":hover"))
      ) {
        const current = Math.round(strip.scrollLeft / strip.clientWidth);
        strip.scrollTo({
          left: ((current + 1) % strip.children.length) * strip.clientWidth,
          behavior: "smooth",
        });
      }
      scheduleCarousel(strip);
    },
    (publicData?.banner_seconds ?? 6) * 1000,
  );
}
root.addEventListener(
  "scroll",
  (event) => {
    const strip = event.target;
    if (!strip.matches(".strip") || !strip.clientWidth) return;
    const dots = strip.parentElement.querySelectorAll(".carouselDots span");
    if (!dots.length) return;
    const index = Math.round(strip.scrollLeft / strip.clientWidth);
    const nextDot =
      index > 0 &&
      index === strip.children.length - 1 &&
      index % dots.length === 0
        ? 1
        : index % dots.length;
    dots.forEach((dot, i) => dot.classList.toggle("on", i === nextDot));
    scheduleCarousel(strip);
  },
  { capture: true, passive: true },
);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) refresh();
});
(async () => {
  if (location.hash.startsWith("#ticket=")) {
    const ticket = decodeURIComponent(location.hash.slice(8));
    window.history.replaceState(
      null,
      "",
      location.pathname + location.search + "#me",
    );
    try {
      storeToken((await api("/exchange", { ticket })).token);
    } catch (err) {
      notice(err.message);
    }
  }
  await render();
})();
