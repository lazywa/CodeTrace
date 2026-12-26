/*
 * 题迹 CodeTrace · 洛谷记录页只读桥接（MAIN world，document_start）
 *
 * 洛谷新版记录页把「源代码」放在独立标签页里：默认激活「评测信息」，
 * 不点开「源代码」标签时源码不会出现在 DOM 中。记录页在 SPA 内切换记录时，
 * 会向 /record/{id} 发起 XHR/fetch 拉取当前记录的数据（含 record.sourceCode）。
 *
 * 本脚本只做一件事：被动旁路读取页面自己已经收到的记录 JSON，把
 * { id, sourceCode } 通过 DOM 自定义事件交给隔离世界的内容脚本。
 * 不发起任何请求、不修改 DOM、不点击任何按钮。
 */
(function () {
  "use strict";

  var EVENT_DATA = "codetrace:record-data";
  var EVENT_REQUEST = "codetrace:request-record";
  var latest = null;

  function getRecord(payload) {
    if (!payload || typeof payload !== "object") return null;
    var candidates = [
      payload.record,
      payload.data && payload.data.record,
      payload.currentData && payload.currentData.record,
      payload.data && payload.data.currentData && payload.data.currentData.record
    ];
    for (var i = 0; i < candidates.length; i += 1) {
      var rec = candidates[i];
      if (rec && typeof rec === "object" && rec.id != null &&
          typeof rec.sourceCode === "string" && rec.sourceCode) {
        return rec;
      }
    }
    return null;
  }

  function emit(detail) {
    try {
      document.dispatchEvent(new CustomEvent(EVENT_DATA, { detail: JSON.stringify(detail) }));
    } catch (e) {
      /* 页面 CSP 或环境异常时静默失败，内容脚本会回退到 DOM / 内嵌 JSON 抓取 */
    }
  }

  function publish(payload) {
    var rec = getRecord(payload);
    if (!rec) return;
    latest = { id: String(rec.id), sourceCode: rec.sourceCode };
    emit(latest);
  }

  function inspectText(text) {
    if (typeof text !== "string" || text.indexOf('"sourceCode"') === -1) return;
    try {
      publish(JSON.parse(text));
    } catch (e) {
      /* 非 JSON 响应忽略 */
    }
  }

  document.addEventListener(EVENT_REQUEST, function () {
    if (latest) emit(latest);
  });

  // 旁路 fetch：不改变原有请求与返回值，只在响应 clone 上读取文本。
  var origFetch = window.fetch;
  if (typeof origFetch === "function") {
    window.fetch = function () {
      var args = arguments;
      var url = "";
      try {
        var input = args[0];
        url = typeof input === "string" ? input : (input && input.url) || "";
      } catch (e) {}
      var promise = origFetch.apply(this, args);
      try {
        if (/\/record\/\d+/.test(url)) {
          promise.then(function (resp) {
            try {
              if (!resp || typeof resp.clone !== "function") return;
              resp.clone().text().then(inspectText, function () {});
            } catch (e) {}
          }, function () {});
        }
      } catch (e) {}
      return promise;
    };
  }

  // 旁路 XHR（洛谷当前使用 axios/XHR）：只读响应文本，不改写任何行为。
  if (typeof XMLHttpRequest !== "undefined" && XMLHttpRequest.prototype) {
    var origOpen = XMLHttpRequest.prototype.open;
    var origSend = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.open = function (method, url) {
      try { this.__codetraceUrl = String(url == null ? "" : url); } catch (e) {}
      return origOpen.apply(this, arguments);
    };
    XMLHttpRequest.prototype.send = function () {
      var xhr = this;
      try {
        if (/\/record\/\d+/.test(xhr.__codetraceUrl || "")) {
          xhr.addEventListener("load", function () {
            try {
              if (xhr.responseType === "json" && xhr.response && typeof xhr.response === "object") {
                publish(xhr.response);
              } else if (!xhr.responseType || xhr.responseType === "text") {
                inspectText(xhr.responseText);
              }
            } catch (e) {}
          });
        }
      } catch (e) {}
      return origSend.apply(this, arguments);
    };
  }
})();
