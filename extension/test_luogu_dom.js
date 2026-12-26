/*
 * 洛谷扩展抓取逻辑自测（Node，无外部依赖）
 * 模拟视频中的洛谷记录详情页 R900000001：
 *   评测状态 Unaccepted / 评测分数 70 / 提交时间 2026-12-23 19:46:08
 *   测试点 #1-#7 AC，#8-#10 TLE；所属题目 P17104 [入门赛 #49] 奇怪的不等式题
 * 运行：node extension/test_luogu_dom.js
 */
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

let seq = 0;
class El {
  constructor(tagName, text) {
    this.tagName = (tagName || "div").toUpperCase();
    this._text = text == null ? "" : String(text);
    this.children = [];
    this.parentElement = null;
    this.nextElementSibling = null;
    this.attrs = {};
    this.className = "";
    this.id = "";
    this.value = null;
    this.style = {};
    this._listeners = {};
    seq += 1;
  }
  get textContent() {
    if (this.children.length) return this.children.map((c) => c.textContent).join(" ");
    return this._text;
  }
  set textContent(v) { this._text = String(v); this.children = []; }
  appendChild(child) {
    if (this.children.length) this.children[this.children.length - 1].nextElementSibling = child;
    child.parentElement = this;
    this.children.push(child);
    return child;
  }
  getAttribute(k) { return this.attrs[k] == null ? null : this.attrs[k]; }
  addEventListener(ev, fn) { (this._listeners[ev] = this._listeners[ev] || []).push(fn); }
  click() { (this._listeners.click || []).forEach((fn) => fn({ target: this })); }
  matches(sel) { return matchSimple(this, sel); }
  querySelectorAll(sel) { return walk(this).filter((e) => matchSimple(e, sel)); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}
function walk(root, out) {
  out = out || [];
  for (const c of root.children) { out.push(c); walk(c, out); }
  return out;
}
function matchSimple(el, sel) {
  sel = sel.trim();
  if (sel === "*") return true;
  const attr = sel.match(/^\[([^\]=]+)(?:=([^\]]+))?\]$/);
  if (attr) {
    const key = attr[1];
    if (key === "data-verdict" || key === "data-tag" || key === "datetime") return el.attrs[key] != null;
    if (key.startsWith("class*")) return el.className.indexOf(attr[2].replace(/^['"]|['"]$/g, "")) !== -1;
    return el.attrs[key] != null;
  }
  if (sel.startsWith("#")) return el.id === sel.slice(1);
  if (sel.startsWith(".")) return (" " + el.className + " ").indexOf(" " + sel.slice(1) + " ") !== -1;
  if (sel.includes(" ")) return sel.split(/\s+/).every((part) => matchSimple(el, part));
  return el.tagName === sel.toUpperCase();
}
function box(children, className) {
  const b = new El("div");
  if (className) b.className = className;
  children.forEach((c) => b.appendChild(typeof c === "string" ? new El("span", c) : c));
  return b;
}
function leaf(tag, text, className, attrs) {
  const e = new El(tag, text);
  if (className) e.className = className;
  if (attrs) Object.assign(e.attrs, attrs);
  return e;
}

// ---------- 构造视频中的洛谷记录详情页 ----------
const root = new El("body");
const header = box([
  leaf("h1", "R900000001 记录详情"),
  box([
    box([leaf("span", "编程语言"), leaf("span", "C++14 (GCC 9) O2")]),
    box([leaf("span", "代码长度"), leaf("span", "272B")]),
    box([leaf("span", "用时"), leaf("span", "3.63s")]),
    box([leaf("span", "内存"), leaf("span", "792.00KB")]),
  ]),
  leaf("span", "评测信息"), leaf("span", "源代码"),
], "header");
root.appendChild(header);

const testpoints = box([leaf("div", "测试点信息")], "testpoints");
for (let i = 1; i <= 10; i++) {
  const st = i <= 7 ? "AC" : "TLE";
  const cost = i <= 7 ? "4ms/788.00KB" : "1.20s/788.00KB";
  testpoints.appendChild(box([leaf("span", "#" + i), leaf("span", st), leaf("span", cost)]));
}
root.appendChild(testpoints);

const infoCard = box([
  leaf("span", "demo_user"),
  box([leaf("span", "所属题目"), leaf("a", "P17104 [入门赛 #49] 奇怪的不等式题")], "row"),
  box([leaf("span", "评测状态"), leaf("span", "Unaccepted", "status")], "row"),
  box([leaf("span", "评测分数"), leaf("span", "70")], "row"),
  box([leaf("span", "提交时间"), leaf("span", "2026-12-23 19:46:08", "time")], "row"),
], "card");
root.appendChild(infoCard);

root.appendChild(leaf("pre", "#include<bits/stdc++.h>\nusing namespace std;\nint main(){int n;cin>>n;cout<<n;return 0;}"));

// ---------- 最小 document / chrome 桩 ----------
const document = {
  body: root,
  documentElement: root,
  head: new El("head"),
  getElementById(id) { return walk(root).concat(walk(this.head)).find((e) => e.id === id) || null; },
  createElement(tag) { return new El(tag); },
  querySelectorAll(sel) { return walk(root).filter((e) => matchSimple(e, sel)); },
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; },
};
let captured = null;
const sandbox = {
  document,
  location: { pathname: "/record/900000001", href: "https://www.luogu.com.cn/record/900000001" },
  chrome: {
    runtime: {
      lastError: null,
      sendMessage(msg, cb) { events.push("collect"); captured = msg.payload; cb({ ok: true, data: { import: { status: "archived" } } }); },
    },
  },
  setInterval() { return 1; },
  clearInterval() {},
  setTimeout() { return 1; },
  clearTimeout() {},
  console: { info(...a) { events.push("stats"); /* 统计记录留痕 */ }, warn() {}, error() {} },
};
const events = [];
const js = fs.readFileSync(path.join(__dirname, "content", "luogu.js"), "utf8");
vm.runInNewContext(js, sandbox);

// 触发浮动按钮点击（走完整 scrapeSubmission -> postSubmission 链路）
const btn = document.getElementById("codetrace-float-btn");
if (!btn) throw new Error("浮动按钮未挂载");
btn.click();

console.log("=== 抓取结果 ===");
console.log(JSON.stringify(captured, null, 2));

const assert = require("assert");
const sameObj = (a, b) => JSON.stringify(a) === JSON.stringify(b);
assert.strictEqual(captured.problem_id, "P17104", "题号应为 P17104");
assert.strictEqual(captured.verdict, "TLE", "测试点 #8-#10 TLE 应推断为 TLE");
assert.strictEqual(captured.submitted_at, "2026-12-23T19:46:08+08:00", "提交时间应为洛谷北京时间带 +08:00");
assert.ok(captured.problem_name.includes("奇怪的不等式题"), "题名应来自所属题目");
assert.ok(captured.language.includes("C++14"), "语言应来自编程语言标签");
assert.ok(captured.raw_verdict.includes("Unaccepted") && captured.raw_verdict.includes("TLE×3"), "raw_verdict 应保留原始状态与测试点分布");
assert.ok(captured.source_code.includes("int main"), "应抓到源码");
assert.ok(!(captured.tags || []).includes("TLE"), "测试点状态不应混入题目标签");
// 收藏前先统计并记录，再执行收藏：顺序必须是 stats -> collect。
assert.ok(sameObj(events, ["stats", "collect"]), "统计必须先于收藏触发，且各一次");
assert.strictEqual(captured.stats.testpoints.total, 10, "应记录测试点总数");
assert.ok(sameObj(captured.stats.testpoints.counts, { AC: 7, TLE: 3 }), "应记录测试点判定分布");
assert.strictEqual(captured.stats.status_raw, "Unaccepted", "应记录评测状态原文");
assert.strictEqual(captured.stats.score, 70, "应记录评测分数");

// ---------- 场景二：CE（编译错误）详情页 ----------
const ceRoot = new El("body");
ceRoot.appendChild(box([
  leaf("h1", "R900000002 记录详情"),
  box([leaf("span", "编程语言"), leaf("span", "C++14 (GCC 9) O2")]),
], "header"));
ceRoot.appendChild(box([
  leaf("div", "编译信息"),
  leaf("pre", "main.cpp:5: error: expected ';' before 'return'"),
], "compile-error"));
ceRoot.appendChild(box([
  box([leaf("span", "所属题目"), leaf("a", "P1001 A+B Problem")], "row"),
  box([leaf("span", "评测状态"), leaf("span", "Compile Error", "status")], "row"),
  box([leaf("span", "评测分数"), leaf("span", "0")], "row"),
  box([leaf("span", "提交时间"), leaf("span", "2026-12-24 10:05:30", "time")], "row"),
], "card"));
ceRoot.appendChild(leaf("pre", "#include<cstdio>\nint main(){int a,b;scanf(\"%d%d\",&a,&b)\nprintf(\"%d\",a+b);return 0;}"));
const ceDoc = {
  body: ceRoot, documentElement: ceRoot, head: new El("head"),
  getElementById(id) { return walk(ceRoot).concat(walk(this.head)).find((e) => e.id === id) || null; },
  createElement(tag) { return new El(tag); },
  querySelectorAll(sel) { return walk(ceRoot).filter((e) => matchSimple(e, sel)); },
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; },
};
let ceCaptured = null;
vm.runInNewContext(js, {
  document: ceDoc,
  location: { pathname: "/record/900000002", href: "https://www.luogu.com.cn/record/900000002" },
  chrome: { runtime: { lastError: null, sendMessage(msg, cb) { ceCaptured = msg.payload; cb({ ok: true, data: {} }); } } },
  setInterval() { return 1; }, clearInterval() {}, setTimeout() { return 1; }, clearTimeout() {}, console,
});
ceDoc.getElementById("codetrace-float-btn").click();
console.log("\n=== CE 场景抓取结果 ===");
console.log(JSON.stringify(ceCaptured, null, 2));
assert.strictEqual(ceCaptured.verdict, "CE", "Compile Error 应识别为 CE");
assert.strictEqual(ceCaptured.submitted_at, "2026-12-24T10:05:30+08:00", "CE 场景时间也应带 +08:00");
assert.strictEqual(ceCaptured.problem_id, "P1001", "CE 场景题号应为 P1001");

// ---------- 场景三：用户截图 R900000003（Unaccepted，AC×1 + WA×19，分数 5） ----------
const waRoot = new El("body");
waRoot.appendChild(box([
  leaf("h1", "R900000003 记录详情"),
  box([
    box([leaf("span", "编程语言"), leaf("span", "C++14 (GCC 9) O2")]),
    box([leaf("span", "代码长度"), leaf("span", "281B")]),
    box([leaf("span", "用时"), leaf("span", "81ms")]),
    box([leaf("span", "内存"), leaf("span", "1.04MB")]),
  ]),
], "header"));
const waPoints = box([leaf("div", "测试点信息")], "testpoints");
for (let i = 1; i <= 20; i++) {
  const st = i === 1 ? "AC" : "WA";
  waPoints.appendChild(box([leaf("span", "#" + i), leaf("span", st), leaf("span", "4ms/788.00KB")]));
}
waRoot.appendChild(waPoints);
waRoot.appendChild(box([
  box([leaf("span", "所属题目"), leaf("a", "P1000 超级玛丽游戏")], "row"),
  box([leaf("span", "评测状态"), leaf("span", "Unaccepted", "status")], "row"),
  box([leaf("span", "评测分数"), leaf("span", "5")], "row"),
  box([leaf("span", "提交时间"), leaf("span", "2026-12-23 19:53:25", "time")], "row"),
], "card"));
waRoot.appendChild(leaf("pre", "#include<bits/stdc++.h>\nusing namespace std;\nint main(){int n;cin>>n;return 0;}"));
const waDoc = {
  body: waRoot, documentElement: waRoot, head: new El("head"),
  getElementById(id) { return walk(waRoot).concat(walk(this.head)).find((e) => e.id === id) || null; },
  createElement(tag) { return new El(tag); },
  querySelectorAll(sel) { return walk(waRoot).filter((e) => matchSimple(e, sel)); },
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; },
};
let waCaptured = null;
vm.runInNewContext(js, {
  document: waDoc,
  location: { pathname: "/record/900000003", href: "https://www.luogu.com.cn/record/900000003" },
  chrome: { runtime: { lastError: null, sendMessage(msg, cb) { waCaptured = msg.payload; cb({ ok: true, data: {} }); } } },
  setInterval() { return 1; }, clearInterval() {}, setTimeout() { return 1; }, clearTimeout() {}, console,
});
waDoc.getElementById("codetrace-float-btn").click();
console.log("\n=== 截图场景 R900000003 抓取结果 ===");
console.log(JSON.stringify(waCaptured, null, 2));
assert.strictEqual(waCaptured.verdict, "WA", "19 个 WA + 1 个 AC 应推断为 WA");
assert.strictEqual(waCaptured.problem_id, "P1000", "题号应为 P1000");
assert.strictEqual(waCaptured.submitted_at, "2026-12-23T19:53:25+08:00", "提交时间应带 +08:00");
assert.strictEqual(waCaptured.stats.testpoints.total, 20, "测试点总数应为 20");
assert.ok(sameObj(waCaptured.stats.testpoints.counts, { AC: 1, WA: 19 }), "测试点分布应为 AC×1 WA×19");
assert.strictEqual(waCaptured.stats.score, 5, "评测分数应为 5");
assert.strictEqual(waCaptured.stats.time_used, "81ms", "应记录用时");
assert.strictEqual(waCaptured.stats.memory, "1.04MB", "应记录内存");

// ---------- 场景四：真实记录页默认停在「评测信息」，DOM 无源码，源码在 lentille-context 内嵌数据中 ----------
const ctxRoot = new El("body");
ctxRoot.appendChild(box([leaf("h1", "R900000003 记录详情")], "header"));
const ctxPoints = box([leaf("div", "测试点信息")], "testpoints");
for (let i = 1; i <= 20; i++) {
  const st = i === 1 ? "AC" : "WA";
  ctxPoints.appendChild(box([leaf("span", "#" + i), leaf("span", st), leaf("span", "4ms/788.00KB")]));
}
ctxRoot.appendChild(ctxPoints);
ctxRoot.appendChild(box([
  box([leaf("span", "所属题目"), leaf("a", "P1000 超级玛丽游戏")], "row"),
  box([leaf("span", "评测状态"), leaf("span", "Unaccepted", "status")], "row"),
  box([leaf("span", "评测分数"), leaf("span", "5")], "row"),
  box([leaf("span", "提交时间"), leaf("span", "2026-12-23 19:53:25", "time")], "row"),
], "card"));
const ctxData = {
  instance: "main", template: "record.show", status: 200,
  data: {
    record: {
      id: 900000003,
      language: 2,
      sourceCode: "#include<bits/stdc++.h>\nusing namespace std;\nint main(){int n;cin>>n;cout<<n;return 0;}",
      status: 7,
      score: 5,
    },
  },
};
const ctxScript = new El("script", JSON.stringify(ctxData));
ctxScript.id = "lentille-context";
ctxScript.attrs.type = "application/json";
ctxRoot.appendChild(ctxScript);
// 故意不添加任何 <pre>/<code>：模拟未点开「源代码」标签
const ctxDoc = {
  body: ctxRoot, documentElement: ctxRoot, head: new El("head"),
  getElementById(id) { return walk(ctxRoot).concat(walk(this.head)).find((e) => e.id === id) || null; },
  createElement(tag) { return new El(tag); },
  querySelectorAll(sel) { return walk(ctxRoot).filter((e) => matchSimple(e, sel)); },
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; },
};
let ctxCaptured = null;
vm.runInNewContext(js, {
  document: ctxDoc,
  location: { pathname: "/record/900000003", href: "https://www.luogu.com.cn/record/900000003" },
  chrome: { runtime: { lastError: null, sendMessage(msg, cb) { ctxCaptured = msg.payload; cb({ ok: true, data: {} }); } } },
  setInterval() { return 1; }, clearInterval() {}, setTimeout() { return 1; }, clearTimeout() {}, console,
});
ctxDoc.getElementById("codetrace-float-btn").click();
assert.ok(ctxCaptured, "应从内嵌数据取到源码并提交");
assert.ok(ctxCaptured.source_code.includes("int main"), "源码应来自 lentille-context 的 record.sourceCode");
assert.strictEqual(ctxCaptured.problem_id, "P1000", "题号仍应从 DOM 信息卡抓取");
assert.strictEqual(ctxCaptured.stats.testpoints.total, 20, "测试点统计仍正常");

// ---------- 场景五：SPA 切换后内嵌上下文是旧记录（id 不匹配），应改用桥接捕获的当前记录 ----------
function withEvents(doc) {
  doc._listeners = {};
  doc.addEventListener = function (type, fn) { (this._listeners[type] = this._listeners[type] || []).push(fn); };
  doc.dispatchEvent = function (ev) { (this._listeners[ev.type] || []).forEach((fn) => fn(ev)); };
  return doc;
}
class FakeCustomEvent {
  constructor(type, opts) { this.type = type; this.detail = opts && opts.detail; }
}
const staleRoot = new El("body");
staleRoot.appendChild(box([
  box([leaf("span", "所属题目"), leaf("a", "P1000 超级玛丽游戏")], "row"),
  box([leaf("span", "评测状态"), leaf("span", "Unaccepted", "status")], "row"),
  box([leaf("span", "提交时间"), leaf("span", "2026-12-23 19:53:25", "time")], "row"),
], "card"));
const staleScript = new El("script", JSON.stringify({ data: { record: { id: 111, sourceCode: "int old_code_only() { return 1; }" } } }));
staleScript.id = "lentille-context";
staleRoot.appendChild(staleScript);
const staleDoc = withEvents({
  body: staleRoot, documentElement: staleRoot, head: new El("head"),
  getElementById(id) { return walk(staleRoot).concat(walk(this.head)).find((e) => e.id === id) || null; },
  createElement(tag) { return new El(tag); },
  querySelectorAll(sel) { return walk(staleRoot).filter((e) => matchSimple(e, sel)); },
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; },
});
let bridgeCaptured = null;
vm.runInNewContext(js, {
  document: staleDoc,
  location: { pathname: "/record/900000004", href: "https://www.luogu.com.cn/record/900000004" },
  CustomEvent: FakeCustomEvent,
  chrome: { runtime: { lastError: null, sendMessage(msg, cb) { bridgeCaptured = msg.payload; cb({ ok: true, data: {} }); } } },
  setInterval() { return 1; }, clearInterval() {}, setTimeout() { return 1; }, clearTimeout() {}, console,
});
// 模拟 luogu-bridge.js 捕获到当前记录后派发的自定义事件
staleDoc.dispatchEvent(new FakeCustomEvent("codetrace:record-data", {
  detail: JSON.stringify({ id: "900000004", sourceCode: "#include<cstdio>\nint main(){int a,b;scanf(\"%d%d\",&a,&b);printf(\"%d\",a+b);return 0;}" }),
}));
staleDoc.getElementById("codetrace-float-btn").click();
assert.ok(bridgeCaptured, "应使用桥接捕获的当前记录");
assert.ok(bridgeCaptured.source_code.includes("int main"), "源码应来自桥接事件");
assert.ok(!bridgeCaptured.source_code.includes("old_code_only"), "不得误用 SPA 残留的旧记录源码");

// ---------- 场景六：既无 DOM 源码、内嵌上下文也过期，应明确报错且不提交 ----------
const emptyRoot = new El("body");
emptyRoot.appendChild(box([
  box([leaf("span", "所属题目"), leaf("a", "P1000 超级玛丽游戏")], "row"),
  box([leaf("span", "评测状态"), leaf("span", "Unaccepted", "status")], "row"),
], "card"));
const staleOnlyScript = new El("script", JSON.stringify({ data: { record: { id: 111, sourceCode: "int old(){}" } } }));
staleOnlyScript.id = "lentille-context";
emptyRoot.appendChild(staleOnlyScript);
const emptyDoc = withEvents({
  body: emptyRoot, documentElement: emptyRoot, head: new El("head"),
  getElementById(id) { return walk(emptyRoot).concat(walk(this.head)).find((e) => e.id === id) || null; },
  createElement(tag) { return new El(tag); },
  querySelectorAll(sel) { return walk(emptyRoot).filter((e) => matchSimple(e, sel)); },
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; },
});
let emptySubmitted = false;
vm.runInNewContext(js, {
  document: emptyDoc,
  location: { pathname: "/record/900000005", href: "https://www.luogu.com.cn/record/900000005" },
  CustomEvent: FakeCustomEvent,
  chrome: { runtime: { lastError: null, sendMessage(msg, cb) { emptySubmitted = true; cb({ ok: true, data: {} }); } } },
  setInterval() { return 1; }, clearInterval() {}, setTimeout() { return 1; }, clearTimeout() {}, console,
});
emptyDoc.getElementById("codetrace-float-btn").click();
assert.strictEqual(emptySubmitted, false, "抓不到源码时不得提交");
const errToast = emptyDoc.getElementById("codetrace-toast");
assert.ok(errToast && errToast.textContent.includes("抓不到源码"), "应提示抓不到源码");

console.log("\n✅ 全部断言通过（TLE + CE + WA 截图 + 内嵌源码 + 桥接源码 + 统计先于收藏 + 时间 + 标签去重）");
