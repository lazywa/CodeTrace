/* CodeTrace Android 适配层：只做移动端桥接，不改动原前端业务逻辑。 */
(function () {
  'use strict';

  var bridge = window.AndroidBridge;
  var NativeWebSocket = window.WebSocket;

  /* WebView 里没有可用的本地 WebSocket 服务：把 /ws/sync 映射到 POST /api/sync，
     事件形状保持一致，因此同步页的渲染逻辑不用改。 */
  function SyncWebSocket(url) {
    var self = this;
    this.url = url;
    this.readyState = 0;
    this.onmessage = null;
    this.onerror = null;
    this.onclose = null;

    var parsed;
    try { parsed = new URL(url, location.href); } catch (e) { parsed = null; }
    if (!parsed || parsed.pathname.indexOf('/ws/sync') < 0) {
      var real = new NativeWebSocket(url);
      real.addEventListener('message', function (e) { if (self.onmessage) self.onmessage(e); });
      real.addEventListener('error', function (e) { if (self.onerror) self.onerror(e); });
      real.addEventListener('close', function (e) { if (self.onclose) self.onclose(e); });
      return real;
    }

    function emit(type, data) {
      if (!self.onmessage) return;
      var payload = { type: type };
      Object.keys(data || {}).forEach(function (k) { payload[k] = data[k]; });
      self.onmessage({ data: JSON.stringify(payload) });
    }

    var body = {
      handle: parsed.searchParams.get('handle') || '',
      limit: Number(parsed.searchParams.get('limit') || 100),
      with_source: parsed.searchParams.get('with_source') !== 'false'
    };
    this.readyState = 1;
    setTimeout(function () {
      fetch('/api/sync', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
      }).then(function (res) {
        return res.json().catch(function () { return {}; }).then(function (data) {
          return { ok: res.ok, data: data };
        });
      }).then(function (result) {
        if (!result.ok) {
          emit('error', { message: result.data.detail || '同步失败' });
        } else {
          emit('progress', { phase: 'done', fetched: result.data.fetched, limit: result.data.limit });
          emit('done', result.data);
        }
        self.readyState = 3;
        if (self.onclose) self.onclose({});
      }).catch(function (err) {
        emit('error', { message: err && err.message ? err.message : '同步失败' });
        self.readyState = 3;
        if (self.onclose) self.onclose({});
      });
    }, 0);
  }
  window.WebSocket = SyncWebSocket;

  /* 手机上默认少取一些，避免长列表拖慢首屏。 */
  try {
    if (/Android/i.test(navigator.userAgent)) {
      window.__CODETRACE_MOBILE__ = true;
    }
  } catch (e) { /* ignore */ }

  function addGear() {
    if (!bridge || !bridge.openSettings) return;
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.textContent = '连接与数据';
    btn.setAttribute('aria-label', '打开连接与数据设置');
    btn.style.cssText = [
      'position:fixed', 'right:12px', 'bottom:12px', 'z-index:9999',
      'padding:9px 14px', 'border:1px solid #cbd5e1', 'border-radius:999px',
      'background:#ffffff', 'color:#1e293b', 'font-size:13px',
      'box-shadow:0 6px 20px rgba(15,23,42,.16)', 'cursor:pointer'
    ].join(';');
    btn.addEventListener('click', function () { bridge.openSettings(); });
    var mount = function () { document.body.appendChild(btn); };
    if (document.body) mount(); else document.addEventListener('DOMContentLoaded', mount);
  }
  addGear();
})();
