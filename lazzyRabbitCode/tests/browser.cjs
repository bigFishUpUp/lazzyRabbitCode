const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");

(async () => {
  const browser = await chromium.launch({
    headless: true,
    ...(process.env.CHROMIUM_PATH
      ? { executablePath: process.env.CHROMIUM_PATH }
      : {}),
  });
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "ltz-h5-test-"));
  try {
    const errors = [];
    const context = await browser.newContext({
      viewport: { width: 390, height: 690 },
      hasTouch: true,
      reducedMotion: "reduce",
    });
    context.setDefaultTimeout(12000);
    const p = await context.newPage();
    p.on("pageerror", (e) => errors.push(e.message));
    const ops = process.env.LR_OPS_TEST_URL + "/";
    await p.goto(ops);
    await p.locator("[name=password]").fill(process.env.LR_ADMIN_TEST_PASSWORD);
    await p.getByRole("button", { name: "登录", exact: true }).click();
    await p.locator(".metrics").waitFor();
    await p.locator('nav a[href="#questions"]').click();
    await p.locator(".questionTools").waitFor();
    const toolbar = await p
      .locator(".questionTools")
      .locator("a,button")
      .evaluateAll((els) =>
        els.map((el) => ({
          x: el.getBoundingClientRect().x,
          y: el.getBoundingClientRect().y,
        })),
      );
    assert.equal(toolbar.length, 3);
    assert(toolbar[0].x < toolbar[1].x && toolbar[1].x < toolbar[2].x);
    assert(toolbar.every((el) => Math.abs(el.y - toolbar[0].y) < 1));
    const download = p.waitForEvent("download");
    await p.getByRole("button", { name: "下载模板" }).click();
    assert.equal((await download).suggestedFilename(), "题库模板.xlsx");
    await p.getByRole("link", { name: "新增知识点" }).click();
    const title = "浏览器验收卡";
    for (const [k, v] of Object.entries({
      title,
      theme: "基础概念",
      stem: "这是哪张卡？",
      o0: "第一张",
      o1: "第二张",
      o2: "第三张",
      why: "浏览器验收解析",
    })) {
      await p.locator("[name=" + k + "]").fill(v);
    }
    await p.getByRole("button", { name: "保存知识点" }).click();
    let row = p.locator("tr").filter({ hasText: title });
    await row.getByRole("link", { name: "编辑" }).click();
    await p.locator("[name=lead]").fill("修改后的卡面");
    await p.getByRole("button", { name: "保存知识点" }).click();
    await row.getByRole("button", { name: "删除" }).click();
    await p.getByRole("button", { name: "确认删除" }).click();
    await row.waitFor({ state: "detached" });
    await p.locator('nav a[href="#config"]').click();
    await p.locator("[name=seconds]").fill("180");
    await p.getByRole("button", { name: "发布规则" }).click();
    await p.waitForResponse(
      (r) => r.url().endsWith("/api/config") && r.request().method() === "GET",
    );
    await p.locator('nav a[href="#banners"]').click();
    await p.locator("#bannerTiming [name=seconds]").fill("2");
    await Promise.all([
      p.waitForResponse(
        (r) => r.url().endsWith("/api/banners/timing") && r.ok(),
      ),
      p.getByRole("button", { name: "保存间隔" }).click(),
    ]);
    await p.waitForFunction(
      () =>
        document.querySelector("#bannerTiming [name=seconds]")?.defaultValue ===
        "2",
    );
    await p.locator("[name=title]").fill("浏览器轮播");
    await p
      .locator("[type=file]")
      .setInputFiles(path.join(__dirname, "../game/frontend/assets/game.jpg"));
    await p.getByRole("button", { name: "上传并展示" }).click();
    await p.locator(".line").filter({ hasText: "浏览器轮播" }).waitFor();
    await p.getByText("建议 1400 × 500 像素", { exact: false }).waitFor();
    await p.locator('nav a[href="#entrycards"]').click();
    const studyPhoto = p.locator("#entryPhoto-study");
    await studyPhoto
      .getByText("建议 1240 × 800 像素", { exact: false })
      .waitFor();
    await studyPhoto
      .locator("[type=file]")
      .setInputFiles(path.join(__dirname, "../game/frontend/assets/study.jpg"));
    await studyPhoto.getByRole("button", { name: "保存背景" }).click();
    await p.locator(".entryPreview").waitFor();
    await p.locator('nav a[href="#levels"]').click();
    await p.getByRole("button", { name: "添加等级" }).click();
    await p.locator("[name=levelName]").last().fill("浏览器新阶");
    await p.locator("[name=levelAnswers]").last().fill("200");
    await Promise.all([
      p.waitForResponse(
        (r) =>
          r.url().endsWith("/api/levels") &&
          r.request().method() === "POST" &&
          r.ok(),
      ),
      p.getByRole("button", { name: "发布等级" }).click(),
    ]);
    await p.locator('nav a[href="#users"]').click();
    await p
      .locator("tr")
      .filter({ hasText: "learner" })
      .getByRole("button", { name: "发护符" })
      .click();
    await p.locator("[name=reason]").fill("页面验收");
    await p.getByRole("button", { name: "确认发放" }).click();
    await p.locator("#grant").waitFor({ state: "detached" });
    const front = path.join(temp, "frontend");
    fs.cpSync(path.join(__dirname, "../game/frontend"), front, {
      recursive: true,
    });
    fs.writeFileSync(
      path.join(front, "config.js"),
      "window.LANTU_API=" +
        JSON.stringify(process.env.LR_GAME_TEST_URL + "/api") +
        ";",
    );
    const h = await context.newPage();
    h.on("pageerror", (e) => errors.push(e.message));
    const url = pathToFileURL(path.join(front, "index.html")).href;
    await h.goto(url);
    await h.locator(".studyEntry").waitFor();
    assert.equal(await h.locator(".banner").count(), 3);
    assert.equal(await h.locator(".carouselDots span").count(), 3);
    assert.equal(await h.locator(".pause").count(), 0);
    const dots = h.locator(".carouselDots span");
    assert(await dots.nth(0).evaluate((el) => el.classList.contains("on")));
    await h.emulateMedia({ reducedMotion: "no-preference" });
    await h
      .locator(".carouselDots span:nth-child(2).on")
      .waitFor({ timeout: 4700 });
    await h.emulateMedia({ reducedMotion: "reduce" });
    assert.match(
      await h
        .locator(".studyEntry")
        .evaluate((el) => getComputedStyle(el).backgroundImage),
      /entry-media\/study/,
    );
    await h
      .locator(".strip")
      .evaluate((el) =>
        el.scrollTo({ left: 2 * el.clientWidth, behavior: "instant" }),
      );
    await h.locator(".carouselDots span:nth-child(3).on").waitFor();
    await h.getByRole("button", { name: "问AI" }).click();
    await h.getByRole("dialog").waitFor();
    if (process.env.LR_VERIFY_LIVE_AI === "1") {
      for (const [index, question] of [
        "用一句话介绍二十四节气。",
        "刚才说的是什么，用四个字概括。",
      ].entries()) {
        await h.locator("#aiInput").fill(question);
        await h.getByRole("button", { name: "发送" }).click();
        await h
          .locator(".aiBubble.assistant")
          .nth(index)
          .waitFor({ timeout: 32000 });
      }
      await h.getByRole("button", { name: "新对话" }).click();
      assert.equal(await h.locator(".aiBubble").count(), 0);
      for (const question of [
        "陈皮有什么作用？",
        "这个在哪里买？",
        "我胃疼，能喝陈皮吗？",
      ]) {
        const replies = await h.locator(".aiBubble.assistant").count();
        await h.locator("#aiInput").fill(question);
        await h.getByRole("button", { name: "发送" }).click();
        await h
          .locator(".aiBubble.assistant")
          .nth(replies)
          .waitFor({ timeout: 32000 });
        if (replies !== 2) await h.locator(".aiProduct").nth(replies).waitFor();
        else assert.equal(await h.locator(".aiProduct").count(), 2);
      }
      assert.deepEqual(
        await h
          .locator(".aiBubble.assistant")
          .first()
          .locator("strong")
          .allTextContents(),
        ["是什么", "古方依据", "功效", "适用人群", "适用场景"],
      );
      await h.getByRole("button", { name: "复制商品口令" }).first().click();
      await h.waitForFunction(() =>
        document.querySelector("#aiStatus").textContent.includes("复制"),
      );
      await h.getByRole("button", { name: "新对话" }).click();
    }
    await h.getByRole("button", { name: "关闭", exact: true }).click();
    await h.locator(".studyEntry").click();
    await h.locator(".card.front").click();
    await h.locator(".rate.know,.know").first().waitFor();
    await h.reload();
    await h.locator(".card.back").waitFor();
    const hits = await h.locator(".know").boundingBox();
    assert(hits && hits.y + hits.height <= 690);
    await h.locator(".know").click();
    await h.locator(".card.front").waitFor();
    await h.locator('nav a[href="#me"]').click();
    await h.getByRole("link", { name: "切换账号" }).click();
    await h.locator("[name=login]").fill("learner");
    await h.locator("[name=password]").fill(process.env.LR_USER_TEST_PASSWORD);
    await h.getByRole("button", { name: "登录", exact: true }).click();
    await h.getByRole("heading", { name: "验收学员" }).waitFor();
    await h.locator('nav a[href="#map"]').click();
    await h.locator('a[href="#brief/1"]').click();
    await h.getByRole("button", { name: "自由练习" }).click();
    for (let i = 0; i < 3; i++) {
      await h.locator(".choice").first().click();
      await h.getByRole("button", { name: "确认答案" }).click();
      if (i < 2) await h.getByRole("button", { name: "下一题" }).click();
    }
    await h.getByRole("link", { name: "返回闯关手册" }).waitFor();
    await h.locator('nav a[href="#me"]').click();
    await h.getByRole("link", { name: "查看等级阶梯" }).click();
    await h.locator(".rankSteps").getByText("浏览器新阶").waitFor();
    await h.getByRole("link", { name: "‹ 个人中心" }).click();
    await h.getByRole("link", { name: "答题历史" }).click();
    await h.locator('a[href^="#round/"]').first().waitFor();
    assert(
      await h.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    assert.deepEqual(errors, []);
    console.log(
      "PASS 浏览器实际按钮：管理员登录、表格模板、尺寸标注、背景替换、三点轮播与后台调速、等级发布与查看、多轮 AI、翻卡、护符、练习与历史",
    );
  } finally {
    await browser.close();
    fs.rmSync(temp, { recursive: true, force: true });
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
