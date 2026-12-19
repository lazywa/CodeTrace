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
  function scrapeProblemId(info) {
    if (info.kind === "problem") return info.problemId;
    // 记录页：题号通常出现在页面文本里，形如 P1001 / CF123A / B2001 等。
    var fromText = findByPattern(document, /^(P\d+|CF\d+[A-Z]?|B\d+|AT\d+|UVA\d+|SP\d+|LOJ\d+|[A-Z]+\d+[A-Z]?)$/i, 16);
    return fromText || null;
  }

  function scrapeProblemName() {
    return pickText(document, ["h1", ".problem-title", "[class*='title']", "header h2"], function (v) {
      return v.length <= 120;
    });
  }

  function scrapeVerdict() {
    var map = {
      "accepted": "AC", "ac": "AC", "通过": "AC", "已通过": "AC",
      "wrong answer": "WA", "wa": "WA", "答案错误": "WA",
      "runtime error": "RE", "re": "RE", "运行时错误": "RE",
      "compile error": "CE", "ce": "CE", "编译错误": "CE", "编译失败": "CE",
      "presentation error": "PE", "pe": "PE", "输出格式错误": "PE",
      "time limit exceeded": "TLE", "tle": "TLE", "时间超限": "TLE", "超时": "TLE",
      "memory limit exceeded": "MLE", "mle": "MLE", "内存超限": "MLE",
      "output limit exceeded": "OLE", "ole": "OLE",
      "partial": "PARTIAL", "部分正确": "PARTIAL"
    };
    var order = [
      /^(Accepted|AC|通过|已通过)$/i,
      /^(Wrong Answer|WA|答案错误)$/i,
      /^(Runtime Error|RE|运行时错误)$/i,
      /^(Compile Error|CE|编译错误|编译失败)$/i,
      /^(Presentation Error|PE|输出格式错误)$/i,
      /^(Time Limit Exceeded|TLE|时间超限|超时)$/i,
      /^(Memory Limit Exceeded|MLE|内存超限)$/i,
      /^(Output Limit Exceeded|OLE)$/i,
      /^(Partial|部分正确)$/i
    ];
    var raw = pickText(document, ["[class*='verdict']", "[class*='status']", ".status", "[data-verdict]"], function (v) {
      return v.length <= 24;
    });
    if (!raw) {
      for (var k = 0; k < order.length; k += 1) {
        raw = findByPattern(document, order[k], 24);
        if (raw) break;
      }
    }
    if (!raw) return { verdict: "UNKNOWN", raw: null };
    var key = trim(raw).toLowerCase();
    return { verdict: map[key] || "UNKNOWN", raw: trim(raw) };
  }

  function scrapeLanguage() {
    var keywords = ["c++", "g++", "clang", "python", "pypy", "java", "kotlin", "go", "rust", "c#", "javascript", "node", "pascal", "ruby", "php"];
    return findByPattern(document, /^(.*(C\+\+|G\+\+|Clang|Python|PyPy|Java|Kotlin|Golang|Go|Rust|C#|JavaScript|Node|Pascal|Ruby|PHP).*)$/i, 40);
  }

  function scrapeSubmittedAt() {
    var timeEl = document.querySelector("time[datetime]");
    if (timeEl && trim(timeEl.getAttribute("datetime"))) return trim(timeEl.getAttribute("datetime"));
    return pickText(document, ["[class*='time']", "[class*='date']", "time"], function (v) {
      return v.length <= 40 && /\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-:]\d{1,2}/.test(v);
    });
  }

  function scrapeTags() {
    var tags = [];
    var nodes = document.querySelectorAll("[class*='tag'], .tag-list a, .tags a, [data-tag]");
    for (var i = 0; i < nodes.length && tags.length < 20; i += 1) {
      var text = trim(nodes[i].textContent);
      if (text && text.length <= 30 && tags.indexOf(text) === -1) tags.push(text);
    }
    return tags;
  }

  // 抓取源码：在多个候选容器里挑“最像代码”的一段（最长且含代码特征）。
  function scrapeSource() {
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

  function scrapeSubmission() {
    var info = pageInfo();
    if (info.kind === "unknown") {
      throw new Error("当前页面不是洛谷题面或记录页，无法收录。");
    }

    var problemId = scrapeProblemId(info);
    if (!problemId) {
      throw new Error("抓不到题号：请确认页面已加载完成，或停留在题面 / 记录页再试。");
    }

    var source = scrapeSource();
    if (!source) {
      throw new Error("抓不到源码：记录页的源代码尚未渲染，请等页面加载完成后再点收录。");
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
        var submission = scrapeSubmission();
        toast("抓取完成，正在推送到本机…", "ok", 1500);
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
