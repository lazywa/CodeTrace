/* 题迹 CodeTrace · 扩展后台通信层。
 * 洛谷页面属于公网 HTTPS，直接 fetch 本机 127.0.0.1 会被 Chrome 的
 * Private Network Access / CORS 拦截。后台 Service Worker 持有 host_permissions，
 * 由它发本地请求；内容脚本只做只读 DOM 采集，不直接联网。 */
(function () {
  "use strict";

  var API_ORIGIN = "http://127.0.0.1:8787";
  var EXTRACT_URL = API_ORIGIN + "/api/extract";
  var IMPORT_URL = API_ORIGIN + "/api/import";

  function postJson(url, body) {
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      credentials: "omit"
    }).then(function (response) {
      return response.text().then(function (text) {
        var data = {};
        if (text) {
          try { data = JSON.parse(text); } catch (_) { data = {}; }
        }
        if (!response.ok) {
          var err = new Error("本机服务返回 " + response.status + (text ? "：" + text.slice(0, 160) : ""));
          err.status = response.status;
          throw err;
        }
        return data;
      });
    }).catch(function (err) {
      if (err && err.name === "TypeError") {
        throw new Error("连不上本机服务 " + API_ORIGIN + "，请确认 CodeTrace 正在运行。");
      }
      throw err;
    });
  }

  function submit(body) {
    return postJson(EXTRACT_URL, body).catch(function (err) {
      if (err && err.status === 404) {
        return postJson(IMPORT_URL, body).catch(function (fallbackErr) {
          if (fallbackErr && fallbackErr.status === 404) {
            throw new Error("本机服务版本过旧，缺少 /api/extract 与 /api/import；请启动新版 CodeTrace");
          }
          throw fallbackErr;
        });
      }
      throw err;
    });
  }

  chrome.runtime.onMessage.addListener(function (message, sender, sendResponse) {
    if (!message || message.type !== "codetrace:submit") return false;
    submit(message.payload).then(function (data) {
      sendResponse({ ok: true, data: data || {} });
    }).catch(function (err) {
      sendResponse({
        ok: false,
        error: err && err.message ? err.message : String(err),
        status: err && err.status ? err.status : null
      });
    });
    return true;
  });
})();
