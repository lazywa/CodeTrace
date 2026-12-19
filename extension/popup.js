/* 题迹 CodeTrace 扩展弹出页：只检测本机服务状态，不请求任何站外地址。 */
(function () {
  "use strict";

  var API_ORIGIN = "http://127.0.0.1:8787";
  var HEALTH_URL = API_ORIGIN + "/api/health";
  var SETTINGS_URL = API_ORIGIN + "/api/settings";
  var HOME_URL = API_ORIGIN + "/";

  var statusEl = document.getElementById("status");
  var openBtn = document.getElementById("open");
  var retryBtn = document.getElementById("retry");

  function setStatus(text, kind) {
    statusEl.className = "status" + (kind ? " " + kind : "");
    statusEl.textContent = text;
  }

  function getJson(url) {
    return fetch(url, {
      method: "GET",
      cache: "no-store",
      mode: "cors",
      credentials: "omit"
    }).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (data) {
        return { ok: response.ok, status: response.status, data: data };
      });
    });
  }

  // 旧版 exe 的 settings 里带 kind/has_key 字段，且没有 /api/extract 与 /api/import。
  function looksLegacy(data) {
    if (!data || typeof data !== "object") return false;
    return data.kind === "history" || Object.prototype.hasOwnProperty.call(data, "has_key");
  }

  function finishOnce(finished, timer, text, kind) {
    if (finished.done) return;
    finished.done = true;
    clearTimeout(timer);
    setStatus(text, kind);
  }

  function check() {
    setStatus("正在检测本机服务…");
    var finished = { done: false };
    var timer = setTimeout(function () {
      finishOnce(finished, timer, "连接超时：请确认 CodeTrace 正在运行。", "err");
    }, 3000);

    getJson(HEALTH_URL)
      .then(function (health) {
        if (health.ok) {
          finishOnce(finished, timer, "本机服务在线 · 127.0.0.1:8787", "ok");
          return null;
        }
        // 健康接口 500/404 时继续判断端口上是否运行着旧版服务。
        return getJson(SETTINGS_URL).then(function (settings) {
          if (settings.ok && looksLegacy(settings.data)) {
            finishOnce(
              finished, timer,
              "本机端口在线，但运行的是旧版服务（缺少新接口）。请关闭旧版 EXE，启动新版后重试。",
              "warn"
            );
          } else if (settings.ok) {
            finishOnce(
              finished, timer,
              "本机服务接口异常：/api/health HTTP " + health.status + "。请重启 CodeTrace。",
              "warn"
            );
          } else {
            finishOnce(
              finished, timer,
              "连不上本机服务：HTTP " + health.status + "，请确认 CodeTrace 正在运行。",
              "err"
            );
          }
          return null;
        });
      })
      .catch(function (err) {
        var isNetworkError = err && err.name === "TypeError";
        finishOnce(
          finished, timer,
          isNetworkError
            ? "连不上本机服务：请确认 CodeTrace 正在运行。"
            : "检测失败：" + (err && err.message ? err.message : String(err)),
          "err"
        );
      });
  }

  openBtn.addEventListener("click", function () {
    chrome.tabs.create({ url: HOME_URL });
  });
  retryBtn.addEventListener("click", check);

  check();
})();
