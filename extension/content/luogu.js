/*
 * 题迹 CodeTrace · 洛谷只读收录脚本
 *
 * 合规边界（务必保持）：
 *  - 只读取当前页面已经渲染出来的 DOM / 页面内嵌 JSON 脚本，不写入页面、不改 DOM 内容（浮动按钮除外）。
 *  - 不向洛谷或任何站外地址发起请求；唯一的出站请求是用户主动点击后发往本机
 *    http://127.0.0.1:8787/api/import 的 POST。
 *  - 抓不到必填字段（题号、源码）时明确报错，不猜、不填占位数据。
 *  - 不模拟提交、不点击洛谷任何按钮。
 *
 * 注意：洛谷前端结构会调整，下方选择器是“尽力而为”的多路回退。如果某天抓不到，
 * 脚本会明确提示缺哪个字段，而不是上传错误数据——这正是设计上的安全退化。
 */
(function () {
  "use strict";

  // ---------- 通用工具 ----------
  function trim(text) {
    return String(text == null ? "" : text).replace(/\u00a0/g, " ").trim();
  }

  function allElements(root) {
    return Array.prototype.slice.call((root || document).querySelectorAll("*"));
  }

  // ---------- 记录数据结构（来自页面内嵌 JSON / 只读桥接） ----------
  // 洛谷新版记录页默认停在「评测信息」标签，源码所在的「源代码」标签未点开时
  // 不会出现在 DOM 中；但当前记录数据（含 record.sourceCode）已由页面自己加载：
  //   - 首次打开/刷新：内嵌在 <script id="lentille-context" type="application/json">
  //   - 页面内 SPA 切换记录：由 luogu-bridge.js 旁路捕获 /record/{id} 的响应
  // 两条路径都只读，不额外发请求、不点击任何按钮。
  var capturedRecord = null;

  function pickRecordSource(record, info) {
    if (!record || typeof record !== "object") return null;
    if (info && info.kind === "record" && info.submissionId && record.id != null &&
        String(record.id) !== String(info.submissionId)) {
      return null; // SPA 切换后残留的上一条记录，宁可不取也不张冠李戴
    }
    var code = record.sourceCode;
    if (typeof code !== "string" || !trim(code)) return null;
    return trim(code);
  }

  function sourceFromContext(info) {
    var el = document.getElementById("lentille-context");
    if (!el) return null;
    var raw = trim(el.textContent).replace(/;\s*$/, "");
    if (!raw) return null;
    try {
      var ctx = JSON.parse(raw);
      var record = (ctx && ctx.data && ctx.data.record) ||
        (ctx && ctx.currentData && ctx.currentData.record) ||
        (ctx && ctx.record) || null;
      return pickRecordSource(record, info);
    } catch (e) {
      return null;
    }
  }

  function sourceFromBridge(info) {
    return pickRecordSource(capturedRecord, info);
  }

  function initRecordBridge() {
    if (typeof document === "undefined" || !document.addEventListener) return;
    document.addEventListener("codetrace:record-data", function (ev) {
      var detail = ev && ev.detail;
      if (typeof detail === "string") {
        try { detail = JSON.parse(detail); } catch (e) { return; }
      }
      if (!detail || typeof detail !== "object") return;
      if (detail.id == null || typeof detail.sourceCode !== "string" || !detail.sourceCode) return;
      capturedRecord = { id: String(detail.id), sourceCode: detail.sourceCode };
    });
    if (typeof CustomEvent === "function" && document.dispatchEvent) {
      try { document.dispatchEvent(new CustomEvent("codetrace:request-record")); } catch (e) {}
    }
  }
  initRecordBridge();

  // 在一组选择器里取第一个非空文本；validator 可进一步筛选。
  function pickText(root, selectors, validator, label) {
    for (var i = 0; i < selectors.length; i += 1) {
      var nodes = (root || document).querySelectorAll(selectors[i]);
      for (var j = 0; j < nodes.length; j += 1) {
        var value = trim(nodes[j].textContent);
        if (!value) continue;
        if (validator && !validator(value, nodes[j])) continue;
        return value;
      }
    }
    return null;
  }

  // 在所有元素里找一段短文本命中正则的（用于 verdict / language 这类散落文本）。
  function findByPattern(root, pattern, maxLen) {
    var limit = maxLen || 40;
    var nodes = allElements(root);
    var best = null;
    for (var i = 0; i < nodes.length; i += 1) {
      var text = trim(nodes[i].textContent);
      if (!text || text.length > limit) continue;
      if (!pattern.test(text)) continue;
      // 取文本内容最短的元素，避免命中外层容器。
      if (!best || text.length < best.length) best = text;
    }
    return best;
  }

  // ---------- 路径解析 ----------
  function pageInfo() {
    var path = location.pathname.replace(/\/+$/, "");
    var record = path.match(/\/record\/(\d+)/);
    if (record) {
      return { kind: "record", submissionId: record[1] };
    }
    var problem = path.match(/\/problem\/([^/]+)/);
    if (problem) {
      return { kind: "problem", problemId: decodeURIComponent(problem[1]) };
    }
    return { kind: "unknown" };
  }

  // ---------- 字段抓取（只读） ----------
  // 洛谷新版记录详情页右侧信息卡是「标签 + 值」结构（评测状态/评测分数/提交时间/所属题目）。
  // 用标签文字定位值，而不是依赖易变的 class 名。
  function labelValue(labelPattern, maxLen) {
    var limit = maxLen || 160;
    var nodes = allElements(document);
    var bestLabel = null;
    for (var i = 0; i < nodes.length; i += 1) {
      var el = nodes[i];
      var t = trim(el.textContent);
      if (!t || t.length > 14 || !labelPattern.test(t)) continue;
      var childHasSame = false;
      if (el.children) {
        for (var c = 0; c < el.children.length; c += 1) {
          if (labelPattern.test(trim(el.children[c].textContent))) { childHasSame = true; break; }
        }
      }
      if (childHasSame) continue;
      var depth = el.children ? el.children.length : 0;
      if (!bestLabel || depth < (bestLabel.children ? bestLabel.children.length : 0)) bestLabel = el;
    }
    if (!bestLabel) return null;
    var labelText = trim(bestLabel.textContent);
    var parent = bestLabel.parentElement;
    if (parent && parent.children) {
      var candidates = [];
      for (var k = 0; k < parent.children.length; k += 1) {
        var sib = parent.children[k];
        if (sib === bestLabel) continue;
        var sv = trim(sib.textContent);
        if (sv && sv !== labelText && sv.length <= limit) candidates.push(sv);
      }
      if (candidates.length) {
        candidates.sort(function (a, b) { return b.length - a.length; });
        return candidates[0];
      }
      var pv = trim(parent.textContent).replace(labelText, "").trim();
      if (pv && pv.length <= limit) return pv;
    }
    var next = bestLabel.nextElementSibling;
    if (next) {
      var nv = trim(next.textContent);
      if (nv && nv.length <= limit) return nv;
    }
    return null;
  }

  // 洛谷显示的提交时间是北京时间（UTC+8），转成带时区的 ISO，
  // 避免后端 parse_datetime 把无时区字符串当作 UTC 导致 8 小时偏差。
  function normalizeBeijingTime(text) {
    var m = String(text || "").match(/(\d{4})[-/](\d{1,2})[-/](\d{1,2})[ T](\d{1,2}):(\d{2})(?::(\d{2}))?/);
    if (!m) return null;
    function p2(n) { return String(Number(n)).length < 2 ? "0" + Number(n) : String(Number(n)); }
    return m[1] + "-" + p2(m[2]) + "-" + p2(m[3]) + "T" + p2(m[4]) + ":" + m[5] + ":" + (m[6] || "00") + "+08:00";
  }

  var PROBLEM_ID_PATTERN = /\b(P\d+|CF\d+[A-Z]?|B\d+|AT\d+|UVA\d+|SP\d+|LOJ\d+|[A-Z]+\d+[A-Z]?)\b/i;
  var VERDICT_WORDS = /^(AC|WA|TLE|MLE|RE|CE|PE|OLE|PARTIAL|UNKNOWN|UNACCEPTED|ACCEPTED|通过|编译错误|超时|答案错误|运行错误)$/i;

  function scrapeProblemId(info) {
    if (info.kind === "problem") return info.problemId;
    // 记录页：优先从「所属题目」（如 P17104 [入门赛 #49] ...）提取题号。
    var title = labelValue(/^(所属题目|题目|Problem)$/i, 140);
    if (title) {
      var m = title.match(PROBLEM_ID_PATTERN);
      if (m) return m[1];
    }
    var fromText = findByPattern(document, /^(P\d+|CF\d+[A-Z]?|B\d+|AT\d+|UVA\d+|SP\d+|LOJ\d+|[A-Z]+\d+[A-Z]?)$/i, 16);
    return fromText || null;
  }

  function scrapeProblemName() {
    var fromLabel = labelValue(/^(所属题目|题目|Problem)$/i, 140);
    if (fromLabel) return fromLabel;
    return pickText(document, ["h1", ".problem-title", "[class*='title']", "header h2"], function (v) {
      return v.length <= 120;
    });
  }

  // 统计「测试点信息」区里每个测试点的判题状态（叶子节点短文本，避免父子重复计数）。
  function scrapeTestpointCounts() {
    var counts = {};
    var nodes = allElements(document);
    for (var i = 0; i < nodes.length; i += 1) {
      var el = nodes[i];
      var t = trim(el.textContent);
      if (!t || t.length > 8) continue;
      if (el.children && el.children.length) continue;
      if (!/^(AC|TLE|WA|RE|MLE|CE|PE|OLE|UKE|PARTIAL)$/i.test(t)) continue;
      var key = t.toUpperCase();
      counts[key] = (counts[key] || 0) + 1;
    }
    return counts;
  }

  function scrapeVerdict() {
    var map = {
      "accepted": "AC", "ac": "AC", "通过": "AC", "已通过": "AC",
      "wrong answer": "WA", "wa": "WA", "答案错误": "WA",
      "runtime error": "RE", "re": "RE", "运行时错误": "RE",
      "compile error": "CE", "ce": "CE", "编译错误": "CE", "编译失败": "CE", "编译出错": "CE",
      "presentation error": "PE", "pe": "PE", "输出格式错误": "PE",
      "time limit exceeded": "TLE", "tle": "TLE", "时间超限": "TLE", "超时": "TLE",
      "memory limit exceeded": "MLE", "mle": "MLE", "内存超限": "MLE",
      "output limit exceeded": "OLE", "ole": "OLE",
      "partial": "PARTIAL", "部分正确": "PARTIAL"
    };
    // 优先取右侧信息卡的「评测状态」；洛谷部分通过时显示 Unaccepted（而非具体 TLE/WA）。
    var overall = labelValue(/^(评测状态|判题状态|Status|Verdict)$/i, 40)
      || pickText(document, ["[class*='verdict']", "[class*='status']", ".status", "[data-verdict]"], function (v) {
        return v.length <= 24;
      });
    var counts = scrapeTestpointCounts();
    var score = labelValue(/^(评测分数|得分|Score)$/i, 24);
    var pointSummary = Object.keys(counts).filter(function (k) { return k !== "AC"; })
      .map(function (k) { return k + "×" + counts[k]; }).join(",");

    var mapped = overall ? (map[trim(overall).toLowerCase()] || null) : null;
    var verdict = mapped;

    // Unaccepted / PARTIAL / 抓不到明确状态时，从测试点判题结果推断主导失败类型。
    if (!verdict || verdict === "UNKNOWN" || verdict === "PARTIAL") {
      var fails = Object.keys(counts).filter(function (k) { return k !== "AC"; });
      if (fails.length) {
        var severity = { CE: 6, RE: 5, MLE: 4, TLE: 3, WA: 2, PE: 1, OLE: 1, UKE: 1 };
        fails.sort(function (a, b) {
          return (counts[b] - counts[a]) || ((severity[b] || 0) - (severity[a] || 0));
        });
        verdict = fails[0];
      } else if (counts.AC) {
        verdict = "PARTIAL";
      } else {
        verdict = "UNKNOWN";
      }
    }

    // 保留原始评测状态 + 测试点分布 + 分数，便于溯源。
    var pieces = [];
    if (overall) pieces.push(trim(overall));
    if (pointSummary) pieces.push("测试点 " + pointSummary);
    if (score && /^\d+(\.\d+)?$/.test(trim(score))) pieces.push("分数 " + trim(score));
    return { verdict: verdict, raw: pieces.length ? pieces.join(" · ") : null };
  }

  function scrapeLanguage() {
    var fromLabel = labelValue(/^(编程语言|语言|Language)$/i, 60);
    if (fromLabel) return fromLabel;
    return findByPattern(document, /^(.*(C\+\+|G\+\+|Clang|Python|PyPy|Java|Kotlin|Golang|Go|Rust|C#|JavaScript|Node|Pascal|Ruby|PHP).*)$/i, 40);
  }

  function scrapeSubmittedAt() {
    var timeEl = document.querySelector("time[datetime]");
    if (timeEl && trim(timeEl.getAttribute("datetime"))) {
      var iso = normalizeBeijingTime(trim(timeEl.getAttribute("datetime")));
      if (iso) return iso;
    }
    var v = labelValue(/^(提交时间|提交于|Submit\s*Time)$/i, 60)
      || pickText(document, ["[class*='time']", "[class*='date']", "time"], function (x) {
        return x.length <= 40 && /\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2}/.test(x);
      })
      || findByPattern(document, /\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2}(:\d{2})?/, 40);
    // 抓不到就返回 null（绝不把收录时刻当作提交时间上传）。
    return normalizeBeijingTime(v);
  }

  function scrapeTags() {
    var tags = [];
    var nodes = document.querySelectorAll("[class*='tag'], .tag-list a, .tags a, [data-tag]");
    for (var i = 0; i < nodes.length && tags.length < 20; i += 1) {
      var text = trim(nodes[i].textContent);
      if (text && text.length <= 30 && !VERDICT_WORDS.test(text) && tags.indexOf(text) === -1) tags.push(text);
    }
    return tags;
  }

  // 抓取源码：优先取当前记录的内嵌数据（原始源码，不受标签页是否展开影响），
  // 再退回到 DOM 候选容器（用户已点开「源代码」标签时可用）。
  function scrapeSource(info) {
    var fromContext = sourceFromContext(info);
    if (fromContext) return fromContext;
    var fromBridge = sourceFromBridge(info);
    if (fromBridge) return fromBridge;
    var selectors = [
      "pre", "code",
      ".CodeMirror", ".cm-content", ".cm-line",
      "[class*='code'] pre", "[class*='source'] pre",
      "textarea", "[class*='code-block']", "#code", ".highlight"
    ];
    var candidates = [];
    for (var i = 0; i < selectors.length; i += 1) {
      var nodes = document.querySelectorAll(selectors[i]);
      for (var j = 0; j < nodes.length; j += 1) {
        var el = nodes[j];
        var value = trim(el.value != null ? el.value : el.textContent);
        if (!value) continue;
        candidates.push(value);
      }
    }
    if (!candidates.length) return null;
    // 代码特征：括号/分号/等号/include/def/class 等，至少出现一个，长度>8。
    var scored = candidates.map(function (text) {
      var score = 0;
      if (/#include|import\s|def\s|class\s|function\s|int\s+main|public\s+class|fn\s+main/.test(text)) score += 3;
      if (/[{};=<>]/.test(text)) score += 2;
      if (/\n/.test(text)) score += 1;
      return { text: text, score: score, len: text.length };
    }).filter(function (c) {
      return c.len > 8 && c.score >= 2;
    });
    if (!scored.length) return null;
    scored.sort(function (a, b) {
      return (b.score - a.score) || (b.len - a.len);
    });
    return scored[0].text;
  }

  // 从题面里抓样例输入 / 输出，配对为 [{input, output}]。
  function scrapeSamples() {
    var inputs = [];
    var outputs = [];
    var nodes = allElements(document);
    for (var i = 0; i < nodes.length; i += 1) {
      var el = nodes[i];
      var label = trim(el.textContent);
      if (label.length > 12) continue;
      var isInput = /样例\s*输入|输入\s*样例|Sample\s*Input/i.test(label);
      var isOutput = /样例\s*输出|输出\s*样例|Sample\s*Output/i.test(label);
      if (!isInput && !isOutput) continue;
      // 优先取紧邻的 pre/code 兄弟或后续元素。
      var block = el.querySelector("pre, code");
      if (!block) {
        var sib = el.nextElementSibling;
        while (sib && !sib.querySelector("pre, code") && !/pre|code/i.test(sib.tagName)) sib = sib.nextElementSibling;
        if (sib) block = sib.querySelector("pre, code") || (sib.matches && sib.matches("pre, code") ? sib : null);
      }
      if (!block) continue;
      var value = trim(block.textContent);
      // 去掉可能的前缀标签文字，只留代码块。
      if (value) (isInput ? inputs : outputs).push(value);
    }
    var samples = [];
    var count = Math.min(inputs.length, outputs.length);
    for (var k = 0; k < count; k += 1) {
      samples.push({ input: inputs[k], output: outputs[k] });
    }
    return samples;
  }

  // ---------- 界面统计快照（收藏前先采集并记录） ----------
  // 只读当前记录页可见的统计信息：测试点判定分布、评测状态、分数、用时、内存、代码长度。
  // 与收藏严格按「先统计、后收藏」顺序触发：统计结果作为 submission.stats 一并落盘，
  // 由后端按提交 ID 唯一入库，保证每条提交只统计一次、不重复也不漏。
  function scrapeStats() {
    var counts = scrapeTestpointCounts();
    var total = 0;
    for (var k in counts) {
      if (Object.prototype.hasOwnProperty.call(counts, k)) total += counts[k];
    }
    var score = labelValue(/^(评测分数|得分|Score)$/i, 24);
    var timeUsed = labelValue(/^(用时|耗时|Time)$/i, 24);
    var memory = labelValue(/^(内存|Memory)$/i, 24);
    var codeLength = labelValue(/^(代码长度|Code Length)$/i, 24);
    var status = labelValue(/^(评测状态|判题状态|Status|Verdict)$/i, 40);
    return {
      recorded_at: new Date().toISOString(),
      source: "luogu-record-page",
      status_raw: status || null,
      score: /^\d+(\.\d+)?$/.test(trim(score)) ? Number(trim(score)) : null,
      time_used: timeUsed || null,
      memory: memory || null,
      code_length: codeLength || null,
      testpoints: { total: total, counts: counts }
    };
  }

  // 记录当前界面统计：console 留痕 + 返回快照供收藏携带（不产生任何站外请求）。
  function collectAndRecordStats() {
    var stats = scrapeStats();
    if (typeof console !== "undefined" && console.info) {
      console.info("[题迹 CodeTrace] 收藏前已记录界面统计", JSON.stringify(stats));
    }
    return stats;
  }

  function scrapeSubmission(stats) {
    var info = pageInfo();
    if (info.kind === "unknown") {
      throw new Error("当前页面不是洛谷题面或记录页，无法收录。");
    }

    var problemId = scrapeProblemId(info);
    if (!problemId) {
      throw new Error("抓不到题号：请确认页面已加载完成，或停留在题面 / 记录页再试。");
    }

    var source = scrapeSource(info);
    if (!source) {
      throw new Error("抓不到源码：页面内嵌数据里没有当前记录的源码，请刷新记录页，或点开记录页上方的「源代码」标签后再点收录。");
    }

    var verdictInfo = scrapeVerdict();
    // 只写真实抓到的字段；抓不到的可选字段一律省略，不猜、不填占位值。
    var submission = {
      platform: "luogu",
      problem_id: problemId,
      source_code: source,
      verdict: verdictInfo.verdict,
      tags: scrapeTags()
    };
    // 统计快照在收藏前已采集并记录，随提交一起落盘。
    if (stats) submission.stats = stats;
    var name = scrapeProblemName();
    if (name) submission.problem_name = name;
    var language = scrapeLanguage();
    if (language) submission.language = language;
    var submittedAt = scrapeSubmittedAt();
    if (submittedAt) submission.submitted_at = submittedAt;
    if (info.kind === "record" && info.submissionId) {
      submission.submission_id = info.submissionId;
    }
    if (verdictInfo.raw) {
      submission.raw_verdict = verdictInfo.raw;
    }
    var samples = scrapeSamples();
    if (samples.length) submission.samples = samples;
    return submission;
  }

  // ---------- 与本机服务通信 ----------
  // 内容脚本不直接 fetch 127.0.0.1：公网页面直连本机地址会被 Chrome PNA/CORS 拦截。
  // 采集到的只读数据交给后台 Service Worker，由它用 host_permissions 发本地请求。
  function postSubmission(submission) {
    return new Promise(function (resolve, reject) {
      if (!chrome || !chrome.runtime || !chrome.runtime.sendMessage) {
        reject(new Error("扩展后台通道不可用，请在 chrome://extensions 重新加载扩展"));
        return;
      }
      chrome.runtime.sendMessage(
        { type: "codetrace:submit", payload: submission },
        function (response) {
          var lastError = chrome.runtime.lastError;
          if (lastError) {
            reject(new Error("扩展内部通信失败：" + lastError.message));
            return;
          }
          if (!response) {
            reject(new Error("扩展后台没有响应，请重新加载扩展"));
            return;
          }
          if (!response.ok) {
            var err = new Error(response.error || "未知错误");
            err.status = response.status;
            reject(err);
            return;
          }
          resolve(response.data || {});
        }
      );
    });
  }

  // ---------- 浮动按钮与反馈 ----------
  var STYLE_ID = "codetrace-float-style";
  var BTN_ID = "codetrace-float-btn";
  var TOAST_ID = "codetrace-toast";

  function ensureStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = [
      "#" + BTN_ID + "{position:fixed;right:18px;bottom:18px;z-index:2147483647;",
      "background:#2563eb;color:#fff;border:0;border-radius:24px;padding:10px 16px;",
      "font:14px/1.2 -apple-system,'Segoe UI',sans-serif;cursor:pointer;",
      "box-shadow:0 4px 14px rgba(37,99,235,.35);}",
      "#" + BTN_ID + ":hover{background:#1d4ed8}",
      "#" + BTN_ID + ":disabled{opacity:.7;cursor:wait}",
      "#" + TOAST_ID + "{position:fixed;right:18px;bottom:70px;z-index:2147483647;",
      "max-width:320px;background:#1f2937;color:#fff;border-radius:8px;padding:10px 14px;",
      "font:13px/1.5 -apple-system,'Segoe UI',sans-serif;box-shadow:0 4px 14px rgba(0,0,0,.25);",
      "white-space:pre-wrap;word-break:break-word;display:none}",
      "#" + TOAST_ID + ".ok{background:#166534}",
      "#" + TOAST_ID + ".err{background:#991b1b}"
    ].join("");
    (document.head || document.documentElement).appendChild(style);
  }

  function toast(message, kind, ms) {
    ensureStyle();
    var el = document.getElementById(TOAST_ID);
    if (!el) {
      el = document.createElement("div");
      el.id = TOAST_ID;
      (document.body || document.documentElement).appendChild(el);
    }
    el.className = kind || "";
    el.textContent = message;
    el.style.display = "block";
    if (el._timer) clearTimeout(el._timer);
    el._timer = setTimeout(function () { el.style.display = "none"; }, ms || 4200);
  }

  function mountButton() {
    if (document.getElementById(BTN_ID)) return;
    ensureStyle();
    var btn = document.createElement("button");
    btn.id = BTN_ID;
    btn.type = "button";
    btn.textContent = "收录到题迹";
    btn.title = "只读收录当前页面真实可见的数据，推送到本机 CodeTrace";
    btn.addEventListener("click", function () {
      if (btn.disabled) return;
      btn.disabled = true;
      btn.textContent = "抓取中…";
      try {
        // 严格顺序：① 先采集并记录当前界面统计 → ② 紧接着抓取并收藏推送。
        // 按钮在整段流程中 disabled，杜绝重复点击导致的重复统计 / 重复归档。
        var stats = collectAndRecordStats();
        var submission = scrapeSubmission(stats);
        var tp = stats.testpoints ? stats.testpoints.total : 0;
        toast("已记录当前界面统计（测试点 " + tp + " 项），正在收藏…", "ok", 1600);
        postSubmission(submission).then(function (result) {
          var imp = result && result.import ? result.import : (result || {});
          var status = imp.status ? "（" + imp.status + "）" : "";
          var analyzed = result && result.analysis ? "，已生成复盘分析" : "";
          var note = imp.reason ? "：" + imp.reason : "";
          toast("已收录 " + submission.problem_id + status + analyzed + note, "ok", 5000);
        }).catch(function (err) {
          toast("收录失败：" + (err && err.message ? err.message : String(err)), "err", 6000);
        }).then(function () {
          btn.disabled = false;
          btn.textContent = "收录到题迹";
        });
      } catch (err) {
        toast("抓取失败：" + (err && err.message ? err.message : String(err)), "err", 6000);
        btn.disabled = false;
        btn.textContent = "收录到题迹";
      }
    });
    (document.body || document.documentElement).appendChild(btn);
  }

  // 洛谷是 SPA，内容异步渲染：先挂按钮，再在有限时间内重试挂载（不抓取，只挂载）。
  mountButton();
  var retryCount = 0;
  var retry = setInterval(function () {
    if (!document.getElementById(BTN_ID) || !document.body) {
      mountButton();
    }
    retryCount += 1;
    if (retryCount > 20) clearInterval(retry);
  }, 500);
})();
