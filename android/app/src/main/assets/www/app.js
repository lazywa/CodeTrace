/*
 * 题迹 CodeTrace - 原生 JS 单页前端
 * 无框架 / 无构建步骤 / 无外部资源。所有用户内容均经 HTML 转义后插入 DOM。
 */
'use strict';

/* ============================== 基础工具 ============================== */

const $ = (sel, root) => (root || document).querySelector(sel);
const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

/** HTML 转义：所有插入 innerHTML 的动态文本都必须经过这里。 */
function esc(value) {
  if (value === null || value === undefined) return '';
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function pad2(n) { return String(n).padStart(2, '0'); }

function fmtDateTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (isNaN(d.getTime())) return String(iso);
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
}

function fmtDate(iso) {
  if (!iso) return '未知日期';
  const d = new Date(iso);
  if (isNaN(d.getTime())) return String(iso).slice(0, 10);
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
}

function fmtPct(value) {
  const n = Number(value);
  if (!isFinite(n)) return '—';
  return (n * 100).toFixed(1) + '%';
}

function fmtMs(ms) {
  if (ms === null || ms === undefined || ms === '') return '—';
  const n = Number(ms);
  if (!isFinite(n)) return String(ms);
  return n < 1000 ? `${n} ms` : `${(n / 1000).toFixed(2)} s`;
}

function shortSha(sha) {
  if (!sha) return '—';
  return String(sha).slice(0, 8);
}

const VERDICT_LABELS = {
  AC: '通过', WA: '答案错误', RE: '运行错误', CE: '编译错误', PE: '格式错误',
  TLE: '超时', MLE: '内存超限', OLE: '输出超限', PARTIAL: '部分通过', UNKNOWN: '未知结果'
};
// 每个判题结果只派生一个中文标签（TLE 只打「超时」，不再重复英文缩写）
const AUTO_VERDICT_TAGS = {
  AC: [], WA: ['答案错误'], RE: ['运行错误'], CE: ['编译错误'],
  PE: ['格式错误'], TLE: ['超时'], MLE: ['内存超限'],
  OLE: ['输出超限'], PARTIAL: ['部分通过'], UNKNOWN: []
};
const TAG_KINDS = { problem: '题目标签', custom: '自定义', verdict: '判题结果' };

function verdictClass(v) {
  const x = String(v || '').toUpperCase();
  if (x === 'AC') return 'v-ac';
  if (x === 'WA') return 'v-wa';
  if (x === 'TLE' || x === 'MLE' || x === 'OLE') return 'v-tle';
  if (x === 'RE') return 'v-re';
  if (x === 'CE') return 'v-ce';
  if (x === 'UNVERIFIED') return 'v-unverified';
  return 'v-other';
}

const VERDICT_COLORS = {
  AC: '#15803d', WA: '#b91c1c', RE: '#b45309', TLE: '#d97706', MLE: '#d97706',
  OLE: '#d97706', CE: '#dc2626', PE: '#2563eb', PARTIAL: '#0f766e', UNKNOWN: '#94a3b8'
};
function verdictColor(v) { return VERDICT_COLORS[String(v || '').toUpperCase()] || '#2563eb'; }

function verdictLabel(v) {
  const x = String(v || '').toUpperCase();
  return VERDICT_LABELS[x] || x || '—';
}

function verdictBadge(v, showLabel = true) {
  const x = String(v || '').toUpperCase();
  const label = showLabel && VERDICT_LABELS[x] ? `<span class="v-label">${esc(VERDICT_LABELS[x])}</span>` : '';
  return `<span class="verdict ${verdictClass(x)}" title="${esc(x)} · ${esc(verdictLabel(x))}">${esc(x || '—')}${label}</span>`;
}

function verdictTags(v) {
  return AUTO_VERDICT_TAGS[String(v || '').toUpperCase()] || [];
}

function tagChips(tags, opts = {}) {
  const list = Array.isArray(tags) ? tags : [];
  // 手动展示时可指定 clickable：点击标签直接进入按标签筛选的时间线。
  if (!list.length) return '<span class="faint">无标签</span>';
  return `<span class="tag-list">${list.map(t => {
    const name = String(t);
    return opts.clickable
      ? `<button type="button" class="tag tag-link" data-tag="${esc(name)}" title="按此标签筛选">${esc(name)}</button>`
      : `<span class="tag">${esc(name)}</span>`;
  }).join('')}</span>`;
}

function itemAllTags(it) {
  if (Array.isArray(it && it.all_tags) && it.all_tags.length) return it.all_tags;
  return mergeClientTags(it && it.tags, it && it.custom_tags, it && it.verdict);
}

function mergeClientTags(problemTags, customTags, verdict) {
  const seen = new Set(); const out = [];
  for (const grp of [problemTags || [], customTags || [], verdictTags(verdict)]) {
    for (const raw of grp) {
      const t = String(raw || '').trim();
      if (t && !seen.has(t)) { seen.add(t); out.push(t); }
    }
  }
  return out;
}

function isVerdictTag(name, verdict) {
  return verdictTags(verdict).includes(name);
}

function optionsHtml(values, current) {
  return values.map(v => {
    const val = Array.isArray(v) ? v[0] : v;
    const label = Array.isArray(v) ? v[1] : v;
    const sel = String(val) === String(current === undefined || current === null ? '' : current) ? ' selected' : '';
    return `<option value="${esc(val)}"${sel}>${esc(label)}</option>`;
  }).join('');
}

function buildQuery(params) {
  const p = new URLSearchParams();
  Object.keys(params).forEach(k => {
    const v = params[k];
    if (v !== '' && v !== null && v !== undefined) p.set(k, String(v));
  });
  const s = p.toString();
  return s ? '?' + s : '';
}

/* ---------- fetch helper ---------- */
async function request(path, options) {
  let res;
  try {
    res = await fetch(path, options);
  } catch (e) {
    throw new Error('无法连接到本地服务，请确认 CodeTrace 正在运行');
  }
  if (!res.ok) {
    let detail = '';
    try {
      const data = await res.json();
      detail = data && (data.detail || data.message) ? (data.detail || data.message) : '';
    } catch (_) { /* 响应不是 JSON */ }
    throw new Error(detail || `请求失败（HTTP ${res.status}）`);
  }
  const ctype = res.headers.get('content-type') || '';
  return ctype.indexOf('application/json') >= 0 ? res.json() : res.text();
}

const api = {
  get: path => request(path),
  post: (path, body) => request(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body === undefined ? {} : body)
  })
};

/* ---------- 页面容器与提示 ---------- */
function setMain(html) { $('#app').innerHTML = html; }

function pageAlertHtml() { return '<div id="page-alert" class="alert hidden"></div>'; }

function showPageAlert(kind, msg) {
  const el = $('#page-alert');
  if (!el) return;
  el.className = 'alert alert-' + kind;
  el.textContent = String(msg || '');
  if (el.scrollIntoView) el.scrollIntoView({ block: 'nearest' });
}

function showFatal(msg) {
  setMain(`<div class="page">
    <div class="alert alert-error">${esc(msg)}</div>
    <div class="actions"><a class="btn" href="#/">返回提交时间线</a></div>
  </div>`);
}

/** 按钮 loading / disabled 状态封装。 */
async function busy(btn, fn, text) {
  if (!btn || btn.disabled) return;
  const original = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = `<span class="spinner"></span> ${esc(text || '处理中…')}`;
  try {
    await fn();
  } catch (e) {
    showPageAlert('error', e && e.message ? e.message : '操作失败');
  } finally {
    if (btn.isConnected) {
      btn.disabled = false;
      btn.innerHTML = original;
    }
  }
}

/* ---------- 源码高亮（先分词，再逐段转义） ---------- */
function highlightLine(raw, lang) {
  const isPy = /python|pypy/i.test(String(lang || ''));
  const keywords = [
    'int', 'long', 'short', 'char', 'float', 'double', 'bool', 'void', 'const', 'static',
    'return', 'if', 'else', 'for', 'while', 'do', 'switch', 'case', 'break', 'continue',
    'class', 'struct', 'template', 'typename', 'using', 'namespace', 'new', 'delete',
    'try', 'catch', 'throw', 'auto', 'import', 'from', 'def', 'lambda', 'None', 'True',
    'False', 'and', 'or', 'not', 'in', 'is', 'pass', 'raise', 'with', 'as', 'yield',
    'global', 'func', 'let', 'var', 'package', 'public', 'private', 'this', 'nullptr',
    'true', 'false', 'sizeof', 'typedef', 'enum', 'union', 'inline'
  ];
  const strPat = '"(?:[^"\\\\]|\\\\.)*"|\'(?:[^\'\\\\]|\\\\.)*\'';
  const commentPat = isPy ? '#[^\\n]*' : '\\/\\/[^\\n]*|\\/\\*[\\s\\S]*?\\*\\/';
  const re = new RegExp('(' + strPat + ')|(' + commentPat + ')|\\b(' + keywords.join('|') + ')\\b|\\b(\\d+(?:\\.\\d+)?)\\b', 'g');
  let out = '', last = 0, m;
  while ((m = re.exec(raw)) !== null) {
    out += esc(raw.slice(last, m.index));
    let cls = '';
    if (m[1]) cls = 'tok-string';
    else if (m[2]) cls = 'tok-comment';
    else if (m[3]) cls = 'tok-keyword';
    else if (m[4]) cls = 'tok-number';
    out += `<span class="${cls}">${esc(m[0])}</span>`;
    last = m.index + m[0].length;
  }
  out += esc(raw.slice(last));
  return out;
}

function codeHtml(source, lang) {
  const text = String(source === null || source === undefined ? '' : source).replace(/\r\n?/g, '\n');
  if (!text.trim()) return '<div class="state-card">这条提交没有源码（同步时未抓取或未提供）。</div>';
  const lines = text.split('\n');
  return `<div class="code-block">${lines.map((ln, i) =>
    `<div class="code-line"><span class="line-no">${i + 1}</span><span class="line-content">${highlightLine(ln, lang) || ' '}</span></div>`
  ).join('')}</div>`;
}

function diffHtml(diff) {
  const text = String(diff === null || diff === undefined ? '' : diff).replace(/\r\n?/g, '\n');
  if (!text.trim()) return '<div class="state-card">没有可用的 unified diff。</div>';
  const lines = text.split('\n');
  return `<div class="diff-block">${lines.map(ln => {
    let cls = 'diff-meta';
    if (ln.indexOf('+++') === 0 || ln.indexOf('---') === 0 || ln.indexOf('diff ') === 0 || ln.indexOf('index ') === 0) cls = 'diff-meta';
    else if (ln.charAt(0) === '+' && ln.indexOf('+++') !== 0) cls = 'diff-add';
    else if (ln.charAt(0) === '-' && ln.indexOf('---') !== 0) cls = 'diff-del';
    else if (ln.indexOf('@@') === 0) cls = 'diff-hunk';
    return `<span class="diff-line ${cls}">${esc(ln) || ' '}</span>`;
  }).join('')}</div>`;
}

/* ============================== 路由与状态 ============================== */

const state = {
  health: null,
  overview: null,
  timeline: { verdict: '', platform: '', q: '', tag: '', limit: 200, select: false },
  tags: [],
  selected: new Set(),
  visibleIds: [],
  trashIds: [],
  trashSelected: new Set(),
  detailCache: Object.create(null),
  reviewCache: Object.create(null),
  syncSocket: null
};

function parseRoute() {
  const hash = location.hash || '#/';
  const parts = hash.replace(/^#\/?/, '').split('/').filter(Boolean).map(p => {
    try { return decodeURIComponent(p); } catch (_) { return p; }
  });
  if (!parts.length) {
    const tag = new URLSearchParams((location.hash.split('?')[1] || '')).get('tag') || '';
    return { name: 'timeline', tag };
  }
  if (parts[0] === 'stats') return { name: 'stats' };
  if (parts[0] === 'sync') return { name: 'sync' };
  if (parts[0] === 'trash') return { name: 'trash' };
  if (parts[0] === 'blacklist') return { name: 'blacklist' };
  if (parts[0] === 's' && parts[1]) {
    const sub = parts[2] || 'source';
    const tab = (sub === 'diff' || sub === 'analysis' || sub === 'meta') ? sub : 'source';
    return { name: 'detail', id: parts[1], tab };
  }
  return { name: 'timeline' };
}

function renderNav() {
  const r = parseRoute();
  const activeKey = r.name === 'detail' ? 'timeline' : r.name;
  const o = state.overview || {};
  const trashCount = Number(o.deleted_submissions || 0);
  const blockedCount = Number(o.blacklisted_problems || 0);
  const items = [
    { key: 'timeline', href: '#/', label: '提交时间线' },
    { key: 'stats', href: '#/stats', label: '错误统计' },
    { key: 'sync', href: '#/sync', label: '同步与导入' },
    { key: 'trash', href: '#/trash', label: trashCount ? `回收站 (${trashCount})` : '回收站' },
    { key: 'blacklist', href: '#/blacklist', label: blockedCount ? `黑名单 (${blockedCount})` : '黑名单' }
  ];
  const h = state.health || {};
  const ok = !!h.ok;
  $('#nav').innerHTML = `<div class="header-inner">
    <a class="brand" href="#/">题迹 <small>CodeTrace</small></a>
    <nav class="nav-links">${items.map(it =>
      `<a class="nav-link${it.key === activeKey ? ' active' : ''}" href="${it.href}">${it.label}</a>`
    ).join('')}</nav>
    <div class="header-status">
      <span class="status-chip"><span class="dot ${ok ? 'ok' : 'bad'}"></span>${ok ? '服务正常' : '服务异常'}${h.version ? ' v' + esc(h.version) : ''}</span>
      <span class="status-chip">仓库提交 ${esc(o.commit_count === undefined ? 0 : o.commit_count)}</span>
      <span class="status-chip">已索引 ${esc(o.indexed_submissions === undefined ? 0 : o.indexed_submissions)}</span>
    </div>
  </div>`;
}

async function loadMeta(silent) {
  try {
    const results = await Promise.all([api.get('/api/health'), api.get('/api/overview')]);
    state.health = results[0];
    state.overview = results[1];
  } catch (e) {
    if (!state.health) state.health = { ok: false };
    if (!silent) console.warn('元数据加载失败', e);
  }
  renderNav();
}

async function route() {
  renderNav();
  const r = parseRoute();
  state.selected.clear();
  state.trashSelected.clear();
  try {
    if (r.name === 'timeline') {
      if (r.tag !== undefined) state.timeline.tag = r.tag;
      await renderTimeline();
    }
    else if (r.name === 'stats') await renderStats();
    else if (r.name === 'sync') await renderSync();
    else if (r.name === 'trash') await renderTrash();
    else if (r.name === 'blacklist') await renderBlacklist();
    else await renderDetail(r.id, r.tab);
  } catch (e) {
    showFatal(e && e.message ? e.message : '页面加载失败');
  }
}

/* ============================== 提交时间线 ============================== */

async function loadTags() {
  try {
    const res = await api.get('/api/tags');
    state.tags = Array.isArray(res.items) ? res.items : [];
  } catch (_) { state.tags = []; }
}

function renderTagQuickbar() {
  const bar = $('#tag-quickbar');
  if (!bar) return;
  const active = state.timeline.tag || '';
  const tags = state.tags || [];
  if (!tags.length) { bar.innerHTML = ''; return; }
  // 分组：判题结果（编译错误/超时优先）→ 自定义 → 题目标签
  const verdictOrder = ['编译错误', '超时', '答案错误', '运行错误', '内存超限', '输出超限', '格式错误', '部分通过'];
  const kindOf = t => (t.kinds || []).includes('verdict') ? 'verdict' : (t.kinds || []).includes('custom') ? 'custom' : 'problem';
  const groups = { verdict: [], custom: [], problem: [] };
  tags.forEach(t => groups[kindOf(t)].push(t));
  groups.verdict.sort((a, b) => {
    const ia = verdictOrder.indexOf(a.tag); const ib = verdictOrder.indexOf(b.tag);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || b.count - a.count;
  });
  const chipHtml = (t, cls) => `<button type="button" class="tag-chip ${cls}${active === t.tag ? ' active' : ''}" data-tag="${esc(t.tag)}" title="${esc(TAG_KINDS[kindOf(t)] || '')} · ${t.count} 条">${esc(t.tag)}<span class="tag-chip-count">${t.count}</span></button>`;
  const sections = [];
  if (groups.verdict.length) sections.push(`<span class="tag-group-label">判题结果</span>${groups.verdict.slice(0, 14).map(t => chipHtml(t, 'kind-verdict')).join('')}`);
  if (groups.custom.length) sections.push(`<span class="tag-group-label">自定义</span>${groups.custom.slice(0, 20).map(t => chipHtml(t, 'kind-custom')).join('')}`);
  if (groups.problem.length) sections.push(`<span class="tag-group-label">题目标签</span>${groups.problem.slice(0, 30).map(t => chipHtml(t, 'kind-problem')).join('')}`);
  bar.innerHTML = `<span class="tag-quickbar-title">按标签筛选</span>${active ? `<button type="button" class="tag-chip kind-clear" data-tag="${esc(active)}">清除「${esc(active)}」×</button>` : ''}<div class="tag-quickbar-chips">${sections.join('<span class="tag-sep"></span>')}</div>`;
}

async function renderTimeline() {
  const selectMode = !!state.timeline.select;
  setMain(`<div class="page${selectMode ? ' selection-mode' : ''}">
    <div class="page-head">
      <div><h1>提交时间线</h1><div class="subtitle">按提交时间倒序 · 数据来自本地 Git 仓库</div></div>
      <div class="actions">
        <button class="btn btn-sm${selectMode ? ' btn-primary' : ''}" id="f-select">${selectMode ? '退出批量' : '批量管理'}</button>
        <a class="btn btn-sm" href="#/trash">回收站</a>
        <a class="btn btn-sm" href="#/stats">错误统计</a>
        <a class="btn btn-sm" href="#/sync">同步与导入</a>
      </div>
    </div>
    ${pageAlertHtml()}
    <div class="card">
      <div class="filter-bar">
        <label class="field">Verdict
          <select id="f-verdict">${optionsHtml([
            ['', '全部'], ['AC', 'AC 通过'], ['WA', 'WA 答案错误'], ['CE', 'CE 编译错误'],
            ['TLE', 'TLE 超时'], ['RE', 'RE 运行错误'], ['MLE', 'MLE 内存超限'],
            ['OLE', 'OLE 输出超限'], ['PE', 'PE 格式错误'], ['PARTIAL', 'PARTIAL 部分通过'],
            ['UNKNOWN', 'UNKNOWN 未知']
          ], state.timeline.verdict)}</select>
        </label>
        <label class="field">平台
          <select id="f-platform"></select>
        </label>
        <label class="field grow">标签
          <input id="f-tag" type="text" list="tag-options" placeholder="输入或点选下方标签，如 编译错误 / 超时 / greedy" value="${esc(state.timeline.tag)}">
          <datalist id="tag-options">${state.tags.map(t => `<option value="${esc(t.tag)}">${esc(t.tag)}（${t.count}）</option>`).join('')}</datalist>
        </label>
        <label class="field grow">搜索
          <input id="f-q" type="search" placeholder="题号 / 题名 / 提交 ID" value="${esc(state.timeline.q)}">
        </label>
        <label class="field">每页
          <select id="f-limit">${optionsHtml([['50', '50'], ['100', '100'], ['200', '200'], ['500', '500'], ['1000', '1000']], state.timeline.limit)}</select>
        </label>
        <button class="btn btn-primary" id="f-apply">筛选</button>
        <button class="btn" id="f-reset">重置</button>
      </div>
      <div class="tag-quickbar" id="tag-quickbar"></div>
    </div>
    <div id="timeline-body"><div class="state-card">正在加载提交…</div></div>
  </div>`);

  let platforms = [];
  if (!state.overview) {
    try { state.overview = await api.get('/api/overview'); } catch (_) { /* 顶部已提示 */ }
  }
  if (state.overview && state.overview.stats && state.overview.stats.platforms) {
    platforms = Object.keys(state.overview.stats.platforms);
  }
  const psel = $('#f-platform');
  if (psel) psel.innerHTML = optionsHtml([['', '全部']].concat(platforms), state.timeline.platform);

  await loadTags();
  renderTagQuickbar();

  const apply = () => {
    state.timeline.verdict = $('#f-verdict').value;
    state.timeline.platform = $('#f-platform').value;
    state.timeline.tag = $('#f-tag').value.trim();
    state.timeline.q = $('#f-q').value.trim();
    state.timeline.limit = Number($('#f-limit').value) || 200;
    state.selected.clear();
    loadTimeline();
  };
  $('#f-apply').addEventListener('click', apply);
  $('#f-q').addEventListener('keydown', e => { if (e.key === 'Enter') apply(); });
  $('#f-tag').addEventListener('keydown', e => { if (e.key === 'Enter') apply(); });
  $('#f-tag').addEventListener('change', apply);
  $('#tag-quickbar').addEventListener('click', e => {
    const chip = e.target.closest('button[data-tag]');
    if (!chip) return;
    const name = chip.dataset.tag || '';
    state.timeline.tag = state.timeline.tag === name ? '' : name;
    const el = $('#f-tag');
    if (el) el.value = state.timeline.tag;
    renderTagQuickbar();
    state.selected.clear();
    loadTimeline();
  });
  $('#f-reset').addEventListener('click', () => {
    state.timeline = { verdict: '', platform: '', q: '', tag: '', limit: 200 };
    state.selected.clear();
    renderTimeline();
  });
  $('#f-select').addEventListener('click', () => {
    state.timeline.select = !state.timeline.select;
    state.selected.clear();
    renderTimeline();
  });
  $('#timeline-body').addEventListener('click', e => {
    const seed = e.target.closest('button[data-act="seed"]');
    if (seed) {
      busy(seed, async () => {
        const res = await api.post('/api/demo/seed');
        showPageAlert('success', `示例数据已载入：新增 ${res.archived || 0} 条，跳过 ${res.skipped || 0} 条`);
        await loadMeta(true);
        await loadTimeline();
      }, '载入中…');
      return;
    }
    if (e.target.closest('#sel-clear')) {
      state.selected.clear();
      paintSelection();
      return;
    }
    if (e.target.closest('[data-act="select-all"]')) {
      e.preventDefault();
      if (state.selected.size && state.selected.size === state.visibleIds.length) state.selected.clear();
      else state.visibleIds.forEach(id => state.selected.add(id));
      paintSelection();
      return;
    }
    const delBtn = e.target.closest('#del-selected');
    if (delBtn) { deleteSelected(delBtn); return; }
    const blBtn = e.target.closest('#bl-selected');
    if (blBtn) { blacklistSelected(blBtn); return; }
    const tagBtn = e.target.closest('button[data-tag]');
    if (tagBtn) {
      e.preventDefault();
      e.stopPropagation();
      const name = tagBtn.dataset.tag || '';
      state.timeline.tag = name;
      const el = $('#f-tag');
      if (el) el.value = name;
      renderTagQuickbar();
      state.selected.clear();
      loadTimeline();
      return;
    }
    if (state.timeline.select) {
      const card = e.target.closest('.sub-card');
      if (card) {
        e.preventDefault();
        toggleSelected(card.dataset.id);
      }
    }
  });

  await loadTimeline();
}

/* ---------- 批量选择与删除 ---------- */

function batchBarHtml() {
  return `<div class="batch-bar" id="batch-bar">
    <label class="sel-toggle" data-act="select-all"><span class="check-box" id="sel-all-box" role="checkbox" aria-checked="false"></span> 全选当前列表</label>
    <span class="batch-count">已选 <strong id="batch-count">0</strong> 条</span>
    <input id="del-note" class="input-inline" type="text" placeholder="备注（可选，写入 Git commit）">
    <button class="btn btn-sm" id="sel-clear">清除</button>
    <button class="btn btn-sm" id="bl-selected" disabled>加入黑名单</button>
    <button class="btn btn-sm btn-danger" id="del-selected" disabled>删除所选</button>
  </div>`;
}

function paintSelection() {
  $$('#timeline-body .sub-card').forEach(card => {
    const on = state.selected.has(card.dataset.id);
    card.classList.toggle('selected', on);
    const box = card.querySelector('.check-box');
    if (box) {
      box.classList.toggle('on', on);
      box.setAttribute('aria-checked', on ? 'true' : 'false');
    }
  });
  const counter = $('#batch-count');
  if (counter) counter.textContent = String(state.selected.size);
  const all = $('#sel-all-box');
  if (all) {
    const every = state.visibleIds.length > 0 && state.selected.size === state.visibleIds.length;
    all.classList.toggle('on', every);
    all.setAttribute('aria-checked', every ? 'true' : 'false');
  }
  const del = $('#del-selected');
  if (del) del.disabled = state.selected.size === 0;
  const bl = $('#bl-selected');
  if (bl) bl.disabled = state.selected.size === 0;
}

function toggleSelected(id) {
  if (!id) return;
  if (state.selected.has(id)) state.selected.delete(id);
  else state.selected.add(id);
  paintSelection();
}

async function deleteSelected(btn) {
  const ids = Array.from(state.selected);
  if (!ids.length) {
    showPageAlert('warn', '请先选择要删除的提交');
    return;
  }
  const noteEl = $('#del-note');
  const note = noteEl ? noteEl.value.trim() : '';
  const ok = window.confirm(
    `确定删除所选的 ${ids.length} 条提交？\n\n` +
    '它们会从时间线移除并进入回收站，可随时恢复；原始 commit 不会被改写。\n' +
    '如需彻底清除，请在回收站里再执行「永久删除」。'
  );
  if (!ok) return;
  await busy(btn, async () => {
    const res = await api.post('/api/submissions/delete', { ids, note });
    state.selected.clear();
    const skipped = Array.isArray(res.missing) && res.missing.length ? `，${res.missing.length} 条已不存在` : '';
    showPageAlert('success', `已移入回收站 ${res.deleted} 条${skipped}；可在「回收站」恢复或永久删除`);
    await loadMeta(true);
    await loadTimeline();
  }, '删除中…');
}

async function blacklistSelected(btn) {
  const ids = Array.from(state.selected);
  if (!ids.length) {
    showPageAlert('warn', '请先选择要屏蔽的提交');
    return;
  }
  const ok = window.confirm(
    `确定把所选 ${ids.length} 条提交对应的题目加入黑名单？\n\n` +
    '这些题目之后不会出现在时间线与统计里，抓取/导入也会被跳过。\n' +
    '可在「黑名单」页随时移除。'
  );
  if (!ok) return;
  await busy(btn, async () => {
    const res = await api.post('/api/blacklist', { ids });
    state.selected.clear();
    showPageAlert('success', `已加入黑名单 ${res.added} 道题，当前共 ${res.total} 道；可在「黑名单」页管理`);
    await loadMeta(true);
    await loadTimeline();
  }, '处理中…');
}

async function loadTimeline() {
  const body = $('#timeline-body');
  if (!body) return;
  body.innerHTML = '<div class="state-card">正在加载提交…</div>';
  let data;
  try {
    data = await api.get('/api/submissions' + buildQuery({
      verdict: state.timeline.verdict,
      platform: state.timeline.platform,
      q: state.timeline.q,
      tag: state.timeline.tag,
      limit: state.timeline.limit
    }));
  } catch (e) {
    body.innerHTML = '';
    showPageAlert('error', e.message);
    return;
  }
  const items = Array.isArray(data.items) ? data.items : [];

  // 时间线列表接口不含 attempt_index，用当前可见集合按时间升序做近似统计。
  const counters = Object.create(null);
  items.slice().sort((a, b) => new Date(a.submitted_at) - new Date(b.submitted_at)).forEach(it => {
    const key = it.platform + '\u0000' + it.problem_id;
    counters[key] = (counters[key] || 0) + 1;
    it._attempt = counters[key];
  });

  if (!items.length) {
    body.innerHTML = `<div class="card empty-state">
      <h3>还没有匹配的提交</h3>
      <p>可以载入 15 条示例数据快速体验，或前往「同步与导入」拉取真实提交。</p>
      <div class="actions">
        <button class="btn btn-primary" data-act="seed">载入示例数据</button>
        <a class="btn" href="#/sync">前往同步与导入</a>
      </div>
    </div>`;
    return;
  }

  const groups = [];
  items.forEach(it => {
    const day = fmtDate(it.submitted_at);
    let g = groups.find(x => x.day === day);
    if (!g) { g = { day, items: [] }; groups.push(g); }
    g.items.push(it);
  });

  const selectMode = !!state.timeline.select;
  state.visibleIds = items.map(it => it.id);
  // 丢弃已不在当前结果中的选择，避免"看不见却被删"。
  const visible = new Set(state.visibleIds);
  Array.from(state.selected).forEach(id => { if (!visible.has(id)) state.selected.delete(id); });

  const checkBoxHtml = it => {
    if (!selectMode) return '';
    const on = state.selected.has(it.id);
    return `<span class="check-box${on ? ' on' : ''}" role="checkbox" aria-checked="${on ? 'true' : 'false'}"></span>`;
  };

  const cards = groups.map(g => `<section class="date-group">
    <div class="date-heading">${esc(g.day)} · ${g.items.length} 条</div>
    ${g.items.map(it => `<a class="sub-card${selectMode && state.selected.has(it.id) ? ' selected' : ''}" href="#/s/${encodeURIComponent(it.id)}" data-id="${esc(it.id)}">
      <div class="sub-card-main">
        ${checkBoxHtml(it)}
        <div>${verdictBadge(it.verdict)}</div>
        <div style="flex:1;min-width:0">
          <div class="sub-card-title"><span class="pid">${esc(it.platform)} / ${esc(it.problem_id)}</span> · ${esc(it.problem_name || '未命名题目')}</div>
          <div class="sub-meta">
            <span class="attempt-badge">第 ${esc(it._attempt || 1)} 次尝试</span>
            <span>${esc(it.language || '语言未知')}</span>
            <span>${esc(fmtDateTime(it.submitted_at))}</span>
            ${it.duration_ms ? `<span>${esc(fmtMs(it.duration_ms))}</span>` : ''}
          </div>
          <div style="margin-top:7px">${tagChips(itemAllTags(it), { clickable: true })}</div>
        </div>
        <div class="sub-card-side">${selectMode ? '点击选择' : '查看详情 →'}</div>
      </div>
    </a>`).join('')}
  </section>`).join('');

  body.innerHTML = `${selectMode ? batchBarHtml() : ''}<div class="hint" style="margin-bottom:2px">共 ${esc(data.total === undefined ? items.length : data.total)} 条匹配，当前显示 ${items.length} 条${selectMode ? ' · 点击卡片勾选后可批量删除' : ''}</div>${cards}`;
  if (selectMode) paintSelection();
}

/* ============================== 回收站 ============================== */

async function renderTrash() {
  setMain(`<div class="page">
    <div class="page-head">
      <div><h1>回收站</h1><div class="subtitle">删除分两级：移入回收站可恢复；永久删除会改写 Git 历史</div></div>
      <div class="actions">
        <button class="btn btn-sm" id="trash-restore-all">全部恢复</button>
        <a class="btn btn-sm" href="#/">返回时间线</a>
      </div>
    </div>
    ${pageAlertHtml()}
    <div class="card" style="margin-bottom:14px">
      <div class="card-head"><div class="card-title">两种删除的区别</div></div>
      <div class="hint">
        <strong>移入回收站</strong>：追加一条 delete 墓碑 commit，索引里隐藏，原始源码仍在 Git 历史里，可随时恢复。<br>
        <strong>永久删除</strong>：重写 Git 历史，把对应的提交记录与源码一并清除，无法恢复；因为历史里不留痕迹，之后重新同步或抓取同一条提交仍会正常再次收录。
      </div>
    </div>
    <div id="trash-body"><div class="state-card">正在加载回收站…</div></div>
  </div>`);

  $('#trash-restore-all').addEventListener('click', e => restoreTrash(null, e.currentTarget));
  $('#trash-body').addEventListener('click', e => {
    if (e.target.closest('#trash-select-all')) {
      const every = state.trashIds.length > 0 && state.trashSelected.size === state.trashIds.length;
      if (every) state.trashSelected.clear();
      else state.trashIds.forEach(id => state.trashSelected.add(id));
      paintTrashSelection();
      return;
    }
    if (e.target.closest('#trash-clear-sel')) {
      state.trashSelected.clear();
      paintTrashSelection();
      return;
    }
    const purgeBtn = e.target.closest('#trash-purge');
    if (purgeBtn) { purgeTrash(null, purgeBtn); return; }
    const restoreBtn = e.target.closest('button[data-act="restore"]');
    if (restoreBtn) { restoreTrash([restoreBtn.dataset.id], restoreBtn); return; }
    const row = e.target.closest('.trash-row');
    if (row && !e.target.closest('button')) {
      const id = row.dataset.id;
      if (!id) return;
      if (state.trashSelected.has(id)) state.trashSelected.delete(id);
      else state.trashSelected.add(id);
      paintTrashSelection();
    }
  });
  await loadTrash();
}

function paintTrashSelection() {
  $$('#trash-body .trash-row').forEach(row => {
    const on = state.trashSelected.has(row.dataset.id);
    row.classList.toggle('selected', on);
    const box = row.querySelector('.check-box');
    if (box) {
      box.classList.toggle('on', on);
      box.setAttribute('aria-checked', on ? 'true' : 'false');
    }
  });
  const counter = $('#trash-count');
  if (counter) counter.textContent = String(state.trashSelected.size);
  const purge = $('#trash-purge');
  if (purge) purge.disabled = state.trashSelected.size === 0;
  const all = $('#trash-select-all');
  if (all) {
    const every = state.trashIds.length > 0 && state.trashSelected.size === state.trashIds.length;
    all.classList.toggle('on', every);
    all.setAttribute('aria-checked', every ? 'true' : 'false');
  }
}

async function loadTrash() {
  const body = $('#trash-body');
  if (!body) return;
  body.innerHTML = '<div class="state-card">正在加载回收站…</div>';
  let data;
  try {
    data = await api.get('/api/trash');
  } catch (e) {
    body.innerHTML = '';
    showPageAlert('error', e.message);
    return;
  }
  const items = Array.isArray(data.items) ? data.items : [];
  state.trashIds = items.map(it => it.id);
  const visible = new Set(state.trashIds);
  Array.from(state.trashSelected).forEach(id => { if (!visible.has(id)) state.trashSelected.delete(id); });
  if (!items.length) {
    body.innerHTML = `<div class="card empty-state">
      <h3>回收站是空的</h3>
      <p>在提交时间线点击「批量管理」，勾选后即可批量删除；删除的提交会出现在这里。</p>
      <div class="actions"><a class="btn btn-primary" href="#/">返回提交时间线</a></div>
    </div>`;
    return;
  }
  body.innerHTML = `<div class="batch-bar">
      <label class="sel-toggle"><span class="check-box" id="trash-select-all" role="checkbox" aria-checked="false"></span> 全选回收站</label>
      <span class="batch-count">已选 <strong id="trash-count">0</strong> 条</span>
      <span class="batch-count">共 ${items.length} 条</span>
      <button class="btn btn-sm" id="trash-clear-sel">清除</button>
      <button class="btn btn-sm btn-danger" id="trash-purge" disabled>永久删除</button>
    </div>
    <div class="hint" style="margin-bottom:10px">永久删除会重写 Git 历史，清除后重新抓取同一条提交仍可正常收录</div>` +
    items.map(it => `<div class="trash-row" data-id="${esc(it.id)}">
      <span class="check-box" role="checkbox" aria-checked="false"></span>
      <div class="trash-main">
        <div class="sub-card-title">${verdictBadge(it.verdict)} <span class="pid">${esc(it.platform)} / ${esc(it.problem_id)}</span> · ${esc(it.problem_name || '未命名题目')}</div>
        <div class="sub-meta">
          <span>提交于 ${esc(fmtDateTime(it.submitted_at))}</span>
          <span>删除于 ${esc(fmtDateTime(it.deleted_at))}</span>
          <span>${it.source_available ? '含源码' : '仅元数据'}</span>
          <span class="mono-soft">${esc(shortSha(it.commit))}</span>
        </div>
        ${it.note ? `<div class="trash-note">删除备注：${esc(it.note)}</div>` : ''}
      </div>
      <div class="trash-actions">
        <button class="btn btn-sm" data-act="restore" data-id="${esc(it.id)}">恢复</button>
      </div>
    </div>`).join('');
  paintTrashSelection();
}

async function restoreTrash(ids, btn) {
  const list = (ids && ids.length ? ids : state.trashIds.slice());
  if (!list.length) {
    showPageAlert('warn', '回收站是空的');
    return;
  }
  await busy(btn, async () => {
    const res = await api.post('/api/trash/restore', { ids: list });
    const skipped = Array.isArray(res.missing) && res.missing.length ? `，${res.missing.length} 条无法恢复` : '';
    showPageAlert('success', `已恢复 ${res.restored} 条${skipped}；可在提交时间线查看`);
    await loadMeta(true);
    await loadTrash();
  }, '恢复中…');
}

async function purgeTrash(ids, btn) {
  const list = ids && ids.length ? ids : Array.from(state.trashSelected);
  if (!list.length) {
    showPageAlert('warn', '请先勾选要永久删除的提交');
    return;
  }
  const ok = window.confirm(
    `确定永久删除这 ${list.length} 条提交？\n\n` +
    '这次会重写 Git 历史：提交记录与源码都会被清除，无法再恢复。\n' +
    '之后重新同步或抓取同一条提交，仍会正常收录。'
  );
  if (!ok) return;
  await busy(btn, async () => {
    const res = await api.post('/api/trash/purge', { ids: list });
    state.trashSelected.clear();
    const rw = res.rewrite || {};
    const detail = rw.rewritten
      ? `Git 历史已重写：${rw.commits_before} → ${rw.commits_after} 个提交`
      : '没有需要清除的提交';
    showPageAlert('success', `已永久删除 ${res.purged} 条；${detail}。重新抓取仍可再次收录。`);
    await loadMeta(true);
    await loadTrash();
  }, '永久删除中…');
}

/* ============================== 黑名单 ============================== */

async function renderBlacklist() {
  const platforms = ['codeforces', 'luogu', 'manual'];
  setMain(`<div class="page">
    <div class="page-head">
      <div><h1>黑名单</h1><div class="subtitle">按题目屏蔽：命中的题目永远不会出现在时间线与统计里</div></div>
      <div class="actions"><a class="btn btn-sm" href="#/">返回时间线</a></div>
    </div>
    ${pageAlertHtml()}
    <div class="card" style="margin-bottom:14px">
      <div class="card-head"><div class="card-title">加入黑名单</div><div class="hint">也可以先同步进来再批量屏蔽</div></div>
      <div class="filter-bar">
        <label class="field">平台
          <select id="bl-platform">${optionsHtml(platforms.map(p => [p, p]), 'codeforces')}</select>
        </label>
        <label class="field grow">题号
          <input id="bl-problem" type="text" placeholder="例如 1920B 或 P1001">
        </label>
        <label class="field grow">备注
          <input id="bl-note" type="text" placeholder="可选，写入 Git commit">
        </label>
        <button class="btn btn-primary" id="bl-add">加入</button>
      </div>
      <div class="hint" style="margin-top:8px">黑名单保存在归档仓库的 <code>.codetrace/blacklist.json</code>，随数据一起迁移；移除后原有提交会立即回到时间线。</div>
    </div>
    <div id="bl-body"><div class="state-card">正在加载黑名单…</div></div>
  </div>`);

  $('#bl-add').addEventListener('click', e => {
    const platform = $('#bl-platform').value;
    const problemId = $('#bl-problem').value.trim();
    if (!problemId) {
      showPageAlert('warn', '请先填写题号');
      return;
    }
    busy(e.currentTarget, async () => {
      const res = await api.post('/api/blacklist', {
        platform,
        problem_id: problemId,
        note: $('#bl-note').value.trim()
      });
      $('#bl-problem').value = '';
      $('#bl-note').value = '';
      showPageAlert('success', `已加入黑名单：${platform} / ${problemId}（当前共 ${res.total} 道）`);
      await loadMeta(true);
      await loadBlacklist();
    }, '加入中…');
  });
  $('#bl-body').addEventListener('click', e => {
    const btn = e.target.closest('button[data-act="unblock"]');
    if (!btn) return;
    const platform = btn.dataset.platform;
    const problemId = btn.dataset.problem;
    busy(btn, async () => {
      const res = await api.post('/api/blacklist/remove', { items: [{ platform, problem_id: problemId }] });
      showPageAlert('success', `已移出黑名单：${platform} / ${problemId}；对应提交已回到时间线（共 ${res.total} 道仍在黑名单）`);
      await loadMeta(true);
      await loadBlacklist();
    }, '移除中…');
  });
  await loadBlacklist();
}

async function loadBlacklist() {
  const body = $('#bl-body');
  if (!body) return;
  body.innerHTML = '<div class="state-card">正在加载黑名单…</div>';
  let data;
  try {
    data = await api.get('/api/blacklist');
  } catch (e) {
    body.innerHTML = '';
    showPageAlert('error', e.message);
    return;
  }
  const items = Array.isArray(data.items) ? data.items : [];
  if (!items.length) {
    body.innerHTML = `<div class="card empty-state">
      <h3>黑名单是空的</h3>
      <p>在时间线点击「批量管理」勾选提交后可以一键加入黑名单，也可以在上方按题号手动添加。</p>
      <div class="actions"><a class="btn btn-primary" href="#/">返回提交时间线</a></div>
    </div>`;
    return;
  }
  body.innerHTML = `<div class="hint" style="margin-bottom:10px">共 ${items.length} 道题被屏蔽</div>` +
    items.map(it => `<div class="trash-row">
      <div class="trash-main">
        <div class="sub-card-title"><span class="pid">${esc(it.platform)} / ${esc(it.problem_id)}</span> · ${esc(it.problem_name || '未记录题名')}</div>
        <div class="sub-meta">
          <span>加入于 ${esc(it.added_at ? fmtDateTime(it.added_at) : '—')}</span>
          ${it.note ? `<span>备注：${esc(it.note)}</span>` : ''}
        </div>
      </div>
      <div class="trash-actions">
        <button class="btn btn-sm" data-act="unblock" data-platform="${esc(it.platform)}" data-problem="${esc(it.problem_id)}">移出</button>
      </div>
    </div>`).join('');
}

/* ============================== 错误统计 ============================== */

async function renderStats() {
  setMain(`<div class="page"><div class="state-card">正在加载统计数据…</div></div>`);
  if (!state.overview) {
    try { state.overview = await api.get('/api/overview'); }
    catch (e) { showFatal(e.message); return; }
  }
  const s = (state.overview && state.overview.stats) || {};
  const dist = s.verdict_distribution || {};
  const distKeys = Object.keys(dist);
  const maxVerdict = Math.max(1, ...distKeys.map(k => Number(dist[k]) || 0));
  const bars = distKeys.length ? distKeys.map(k => `<div class="bar-row">
    <div>${verdictBadge(k)}</div>
    <div class="bar-track"><div class="bar-fill" style="width:${Math.round((Number(dist[k]) / maxVerdict) * 100)}%;background:${verdictColor(k)}"></div></div>
    <div class="bar-count">${esc(dist[k])}</div>
    ${verdictTags(k).length ? `<a class="bar-tag-link" href="#/?tag=${encodeURIComponent(verdictTags(k)[0])}" title="查看所有 ${esc(verdictTags(k)[0])} 提交">查找 →</a>` : ''}
  </div>`).join('') : '<div class="hint">暂无 verdict 数据</div>';

  const monthly = Array.isArray(s.monthly) ? s.monthly : [];
  const maxMonth = Math.max(1, ...monthly.map(m => Number(m.count) || 0));
  const monthBars = monthly.length ? `<div class="monthly-chart">${monthly.map(m => `<div class="month-col">
    <div class="month-count">${esc(m.count)}</div>
    <div class="month-bar" style="height:${Math.max(3, Math.round((Number(m.count) / maxMonth) * 140))}px"></div>
    <div class="month-label">${esc(m.month)}</div>
  </div>`).join('')}</div>` : '<div class="hint">暂无月度数据</div>';

  const tagRows = Array.isArray(s.tag_stats) ? s.tag_stats : [];
  const tagTable = tagRows.length ? `<div class="table-wrap"><table class="data">
    <thead><tr><th>标签</th><th style="text-align:right">提交</th><th style="text-align:right">AC</th><th style="text-align:right">失败</th><th style="text-align:right">失败率</th></tr></thead>
    <tbody>${tagRows.map(r => `<tr>
      <td><a class="tag tag-link" href="#/?tag=${encodeURIComponent(r.tag)}" title="查看此标签下的全部提交">${esc(r.tag)}</a></td>
      <td class="num">${esc(r.total)}</td><td class="num">${esc(r.accepted)}</td><td class="num">${esc(r.failed)}</td>
      <td class="num ${Number(r.fail_rate) >= 0.5 ? 'rate-high' : 'rate-low'}">${esc(fmtPct(r.fail_rate))}</td>
    </tr>`).join('')}</tbody></table></div>` : '<div class="hint">暂无标签统计</div>';

  const unsolved = Array.isArray(s.unsolved) ? s.unsolved : [];
  const unsolvedHtml = unsolved.length ? `<div class="table-wrap"><table class="data">
    <thead><tr><th>平台 / 题号</th><th>题名</th><th>Verdict</th><th>最近提交</th></tr></thead>
    <tbody>${unsolved.map(u => `<tr>
      <td class="mono">${esc(u.platform)} / ${esc(u.problem_id)}</td>
      <td>${esc(u.problem_name || '—')}</td>
      <td>${verdictBadge(u.verdict)}</td>
      <td class="nowrap muted">${esc(fmtDateTime(u.last_at))}</td>
    </tr>`).join('')}</tbody></table></div>` : '<div class="callout ok">没有未攻克的题目，全部已 AC。</div>';

  const platforms = s.platforms || {};
  const platformText = Object.keys(platforms).length
    ? Object.keys(platforms).map(k => `${esc(k)} ${esc(platforms[k])}`).join(' · ')
    : '—';

  // 收藏前记录的界面统计聚合（测试点分布），按提交去重，不重复不漏。
  const tpStats = s.testpoint_stats || {};
  const tpKeys = Object.keys(tpStats);
  const tpTotal = Number(s.testpoint_total) || 0;
  const tpCovered = Number(s.stats_covered_submissions) || 0;
  const tpHtml = tpKeys.length
    ? `<div class="tp-summary">${tpKeys.map(k => `<span class="tp-item">${verdictBadge(k, false)} <strong>${esc(tpStats[k])}</strong></span>`).join('')}</div>
       <div class="hint" style="margin-top:8px">共 ${esc(tpTotal)} 个测试点，来自 ${esc(tpCovered)} 条已记录界面统计的提交（每条只计一次）</div>`
    : '<div class="hint">暂无界面测试点统计：收藏洛谷记录时会先采集并记录当前界面的测试点分布</div>';

  setMain(`<div class="page">
    <div class="page-head">
      <div><h1>错误统计</h1><div class="subtitle">基于本地索引聚合 · 平台：${platformText}</div></div>
      <div class="actions"><a class="btn btn-sm" href="#/">返回时间线</a><a class="btn btn-sm" href="#/sync">重建索引</a></div>
    </div>
    ${pageAlertHtml()}
    <div class="stat-grid">
      <div class="card stat-card stat-primary"><div class="label">AC 率</div><div class="value">${esc(fmtPct(s.acceptance_rate))}</div><div class="foot">${esc(s.accepted_submissions || 0)} / ${esc(s.total_submissions || 0)} 次提交通过</div></div>
      <div class="card stat-card"><div class="label">提交总数</div><div class="value">${esc(s.total_submissions || 0)}</div><div class="foot">已索引 ${esc(state.overview.indexed_submissions || 0)} 条</div></div>
      <div class="card stat-card"><div class="label">攻克题目</div><div class="value">${esc(s.solved_problems || 0)}</div><div class="foot">共尝试 ${esc(s.attempted_problems || 0)} 道题</div></div>
      <div class="card stat-card"><div class="label">未攻克题目</div><div class="value">${esc(unsolved.length)}</div><div class="foot">最近一次提交仍未 AC</div></div>
    </div>
    <div class="card"><div class="card-head"><div class="card-title">Verdict 分布</div></div>${bars}</div>
    <div class="card"><div class="card-head"><div class="card-title">界面测试点统计</div><div class="hint">收藏前采集并记录</div></div>${tpHtml}</div>
    <div class="card"><div class="card-head"><div class="card-title">月度提交量</div><div class="hint">纯 CSS 柱状图</div></div>${monthBars}</div>
    <div class="card"><div class="card-head"><div class="card-title">标签失败率</div><div class="hint">按失败率降序，最多 30 项</div></div>${tagTable}</div>
    <div class="card"><div class="card-head"><div class="card-title">未攻克题目</div><div class="hint">最多 30 项</div></div>${unsolvedHtml}</div>
  </div>`);
}

/* ============================== 提交详情 ============================== */

async function renderDetail(id, tab) {
  setMain('<div class="page"><div class="state-card">正在加载提交详情…</div></div>');
  let d = state.detailCache[id];
  if (!d) {
    try {
      d = await api.get('/api/submissions/' + encodeURIComponent(id));
      state.detailCache[id] = d;
    } catch (e) { showFatal(e.message); return; }
  }
  const enc = encodeURIComponent(id);
  const tabs = [
    { key: 'source', label: '源码', href: `#/s/${enc}` },
    { key: 'diff', label: '对比', href: `#/s/${enc}/diff` },
    { key: 'analysis', label: '复盘与修复', href: `#/s/${enc}/analysis` },
    { key: 'meta', label: '元数据', href: `#/s/${enc}/meta` }
  ];
  let bodyHtml;
  if (tab === 'diff') bodyHtml = diffTabHtml(d);
  else if (tab === 'analysis') bodyHtml = analysisTabHtml(d);
  else if (tab === 'meta') bodyHtml = metaTabHtml(d);
  else bodyHtml = sourceTabHtml(d);

  setMain(`<div class="page">
    <div class="page-head">
      <div>
        <div class="hint"><a href="#/">提交时间线</a> / 提交详情</div>
        <div class="detail-head" style="margin-top:6px">
          <span class="detail-title">${esc(d.platform)} / ${esc(d.problem_id)} · ${esc(d.problem_name || '未命名题目')}</span>
          ${verdictBadge(d.verdict)}
          ${d.attempt_index ? `<span class="attempt-badge">第 ${esc(d.attempt_index)} 次尝试</span>` : ''}
        </div>
        <div class="subtitle">${esc(fmtDateTime(d.submitted_at))}${d.time_source === 'manual' ? '（时间已校正）' : ''} · ${esc(d.language || '语言未知')} · commit ${esc(shortSha(d.git_commit))}</div>
        <div style="margin-top:8px">${tagChips(itemAllTags(d), { clickable: true })}</div>
      </div>
      <div class="actions"><a class="btn btn-sm" href="#/">返回列表</a></div>
    </div>
    ${pageAlertHtml()}
    <div class="card" style="padding:0">
      <div class="tabs" style="padding:0 12px">${tabs.map(t =>
        `<a class="tab${t.key === tab ? ' active' : ''}" href="${t.href}">${t.label}</a>`
      ).join('')}</div>
      <div style="padding:18px">${bodyHtml}</div>
    </div>
  </div>`);

  if (tab === 'analysis') {
    bindReviewEvents(id);
    await loadReview(id);
  }
  if (tab === 'meta') {
    const saveBtn = $('#time-save');
    if (saveBtn) {
      saveBtn.addEventListener('click', () => {
        const value = ($('#time-input') || {}).value;
        if (!value) {
          showPageAlert('warn', '请先选择提交时间');
          return;
        }
        busy(saveBtn, async () => {
          const res = await api.post(`/api/submissions/${encodeURIComponent(id)}/time`, { submitted_at: value });
          delete state.detailCache[id];
          showPageAlert('success', `提交时间已更新：${fmtDateTime(res.submitted_at)}；后续同步不会覆盖这个时间`);
          await loadMeta(true);
          await renderDetail(id, 'meta');
        }, '保存中…');
      });
    }
    const tagAddBtn = $('#tag-add-btn');
    const tagAddInput = $('#tag-add-input');
    const submitTag = async () => {
      if (!tagAddBtn || !tagAddInput) return;
      const name = tagAddInput.value.trim();
      if (!name) { showPageAlert('warn', '请输入标签名'); return; }
      busy(tagAddBtn, async () => {
        const res = await api.post(`/api/submissions/${encodeURIComponent(id)}/tags`, { add: [name] });
        tagAddInput.value = '';
        delete state.detailCache[id];
        showPageAlert('success', `已添加标签「${name}」`);
        await loadTags();
        await renderDetail(id, 'meta');
      }, '保存中…');
    };
    if (tagAddBtn) tagAddBtn.addEventListener('click', submitTag);
    if (tagAddInput) tagAddInput.addEventListener('keydown', e => { if (e.key === 'Enter') submitTag(); });
    const tagEditor = $('#tag-editor-current');
    if (tagEditor) tagEditor.addEventListener('click', e => {
      const del = e.target.closest('button[data-remove-tag]');
      if (!del) return;
      const name = del.dataset.removeTag;
      busy(del, async () => {
        await api.post(`/api/submissions/${encodeURIComponent(id)}/tags`, { remove: [name] });
        delete state.detailCache[id];
        showPageAlert('success', `已移除标签「${name}」`);
        await loadTags();
        await renderDetail(id, 'meta');
      }, '移除中…');
    });
  }
}

function sourceTabHtml(d) {
  return `<div class="card-head">
    <div><h2>源码</h2><div class="hint">${esc(d.language || '语言未知')} · ${esc(String(d.source_code || '').split('\n').length)} 行</div></div>
    ${d.source_note ? `<span class="tag">${esc(d.source_note)}</span>` : ''}
  </div>
  ${codeHtml(d.source_code, d.language)}`;
}

function diffTabHtml(d) {
  const hist = Array.isArray(d.history) ? d.history : [];
  const chain = hist.map((h, i) => {
    const item = `<a class="chain-item${h.id === d.id ? ' current' : ''}" href="#/s/${encodeURIComponent(h.id)}/diff">${verdictBadge(h.verdict)} <span class="muted">${esc(shortSha(h.git_commit))}</span></a>`;
    return i === 0 ? item : `<span class="chain-arrow">→</span>${item}`;
  }).join('');
  return `<div class="card-head"><div><h2>与上一次提交的差异</h2>
      <div class="hint">对同一道题前后两次提交的源码逐行比对（跨文件名直接比 blob）。</div></div></div>
    ${hist.length > 1 ? `<div class="chain">${chain}</div>` : ''}
    ${diffHtml(d.diff)}
    ${d.diff ? '' : '<div class="callout info" style="margin-top:12px">这条提交没有可对比的源码差异：可能是该题首次提交，或其中一次没有归档源码。</div>'}`;
}

function metaTabHtml(d) {
  const rows = [
    ['提交 ID', d.id], ['Git commit', d.git_commit], ['归档路径', d.source_path],
    ['平台 / 题号', `${d.platform || ''} / ${d.problem_id || ''}`], ['题名', d.problem_name],
    ['语言', d.language], ['Verdict', d.verdict], ['原始 verdict', d.raw_verdict],
    ['提交时间', fmtDateTime(d.submitted_at)], ['时间来源', timeSourceLabel(d.time_source)],
    ['耗时', fmtMs(d.duration_ms)],
    ['上一次提交', d.previous_id], ['标签', Array.isArray(d.tags) ? d.tags.join(', ') : '']
  ];
  // 收藏前采集并记录的界面统计快照（测试点分布、分数、评测状态等）。
  const snap = d.stats || {};
  const tp = snap.testpoints || {};
  const tpCounts = tp.counts || {};
  const tpText = Object.keys(tpCounts).map(k => `${k} ×${tpCounts[k]}`).join(' · ');
  const statRows = [
    ['评测状态（原始）', snap.status_raw], ['评测分数', snap.score],
    ['测试点', tpText ? `${tp.total || 0} 项：${tpText}` : ''],
    ['用时', snap.time_used], ['内存', snap.memory], ['代码长度', snap.code_length],
    ['统计记录时间', snap.recorded_at ? fmtDateTime(snap.recorded_at) : '']
  ].filter(r => r[1] !== null && r[1] !== undefined && r[1] !== '');
  const statsHtml = statRows.length ? `<div class="card" style="margin-top:18px;background:var(--surface-soft)">
      <div class="card-head"><div><div class="card-title">界面统计快照</div>
      <div class="hint">收藏前先采集并记录当前界面的统计情况，随提交一起落盘，按提交去重</div></div></div>
      <div class="kv-grid">${statRows.map(r => `<div class="kv"><div class="k">${esc(r[0])}</div><div class="v">${esc(r[1])}</div></div>`).join('')}</div>
    </div>` : '';
  return `<h2 style="margin-bottom:10px">元数据</h2>
    <div class="kv-grid">${rows.map(r => `<div class="kv"><div class="k">${esc(r[0])}</div><div class="v">${esc(r[1] === null || r[1] === undefined || r[1] === '' ? '—' : r[1])}</div></div>`).join('')}</div>
    ${statsHtml}
    <div class="card" style="margin-top:18px;background:var(--surface-soft)">
      <div class="card-head">
        <div><div class="card-title">校正提交时间</div>
        <div class="hint">时间线排序、按日分组、按题尝试次数都以提交时间为准；抓取与同步不会覆盖这里的手动修改。</div></div>
      </div>
      <div class="filter-bar">
        <label class="field grow">提交时间
          <input id="time-input" type="datetime-local" step="1" value="${esc(toLocalInput(d.submitted_at))}">
        </label>
        <button class="btn btn-primary" id="time-save">保存时间</button>
      </div>
      <div class="hint" style="margin-top:8px">当前来源：${esc(timeSourceLabel(d.time_source))}</div>
    </div>
    <div class="card" style="margin-top:18px;background:var(--surface-soft)">
      <div class="card-head">
        <div><div class="card-title">标签管理</div>
        <div class="hint">判题结果（CE / TLE 等）与题目标签会自动显示；这里可添加自定义标签，方便按标签查找。所有标签随 Git 仓库保存，换设备不丢失。</div></div>
      </div>
      <div class="tag-editor-current" id="tag-editor-current">${tagEditorChipsHtml(d)}</div>
      <div class="filter-bar" style="margin-top:10px">
        <label class="field grow">添加自定义标签
          <input id="tag-add-input" type="text" placeholder="输入标签名，回车或点添加，如：需复盘 / 二分 / 树状数组">
        </label>
        <button class="btn btn-primary" id="tag-add-btn">添加标签</button>
      </div>
      <div class="hint" style="margin-top:8px">点击上方「自定义」标签右侧的 × 可移除；判题与题目标签自动派生，无需手动维护。</div>
    </div>
    <h3 style="margin:16px 0 8px">原始 JSON</h3>
    <pre class="raw">${esc(JSON.stringify(d, null, 2))}</pre>`;
}

function tagEditorChipsHtml(d) {
  const all = itemAllTags(d);
  const custom = Array.isArray(d.custom_tags) ? d.custom_tags : [];
  const vTags = verdictTags(d.verdict);
  const problem = Array.isArray(d.tags) ? d.tags : [];
  const chip = (name, kind, removable) => {
    const kindLabel = TAG_KINDS[kind] || '';
    const del = removable
      ? ` <button type="button" class="tag-del" data-remove-tag="${esc(name)}" title="移除此标签">×</button>`
      : '';
    return `<span class="tag tag-kind-${kind}" title="${esc(kindLabel)}">${esc(name)}${del}</span>`;
  };
  const parts = [];
  all.forEach(name => {
    const kind = custom.includes(name) ? 'custom' : vTags.includes(name) ? 'verdict' : 'problem';
    parts.push(chip(name, kind, kind === 'custom'));
  });
  return parts.length
    ? `<div class="tag-list"><span class="hint" style="margin-right:4px">当前标签：</span>${parts.join('')}</div>`
    : '<div class="hint">暂无标签</div>';
}

function toLocalInput(iso) {
  const d = new Date(iso);
  if (isNaN(d.getTime())) return '';
  const shifted = new Date(d.getTime() - d.getTimezoneOffset() * 60000);
  return shifted.toISOString().slice(0, 19);
}

function timeSourceLabel(source) {
  const map = {
    oj: 'OJ 提交时间（抓取时读取的官方时间）',
    manual: '手动校正',
    preserved: '沿用已有时间线',
    fetch: '收录时刻（页面未提供提交时间）'
  };
  return map[source] || '未知';
}

/* ============================== 复盘与修复 ============================== */

function analysisTabHtml(d) {
  const enc = encodeURIComponent(d.id);
  return `<div class="card-head">
    <div><h2>复盘与修复</h2><div class="hint">分析 → 补丁 → 沙箱 → 应用，每一步都可在本地完成</div></div>
    <div class="actions">
      <a class="btn btn-sm" href="/api/review/${enc}/report.md" download>导出 Markdown</a>
      <a class="btn btn-sm" href="/api/review/${enc}/report" target="_blank" rel="noopener">打印 / 存为 PDF</a>
    </div>
  </div>
  <div id="export-note" class="hint" style="margin-bottom:12px"></div>
  <div id="analysis-root">
    <div class="card step-card" id="step-1"><div class="state-card">加载中…</div></div>
    <div class="card step-card" id="step-2"><div class="state-card">加载中…</div></div>
    <div class="card step-card" id="step-3"><div class="state-card">加载中…</div></div>
    <div class="card step-card" id="step-4"><div class="state-card">加载中…</div></div>
  </div>`;
}

function ensureReview(id) {
  if (!state.reviewCache[id]) {
    state.reviewCache[id] = { id, state: null, provider: 'history', runner: 'auto', note: '' };
  }
  return state.reviewCache[id];
}

async function loadReview(id) {
  try {
    await refreshReview(id);
  } catch (e) {
    showPageAlert('error', e.message);
  }
}

async function refreshReview(id) {
  const rc = ensureReview(id);
  rc.state = await api.get('/api/review/' + encodeURIComponent(id));
  paintReview(id);
}

function paintReview(id) {
  const rc = ensureReview(id);
  const st = rc.state;
  if (!st || !$('#analysis-root')) return;
  const analysis = st.analysis || {};
  const patch = analysis.patch_result || {};
  const sandbox = analysis.sandbox_result || {};
  const exportNote = $('#export-note');
  if (exportNote) {
    exportNote.textContent = st.can_export
      ? '报告将基于已保存的复盘记录生成。'
      : '尚未生成复盘分析，报告会如实标注为「还没复盘」。';
  }
  const s1 = $('#step-1'), s2 = $('#step-2'), s3 = $('#step-3'), s4 = $('#step-4');
  if (s1) s1.innerHTML = step1Html(st, analysis);
  if (s2) s2.innerHTML = step2Html(rc, st, analysis, patch);
  if (s3) s3.innerHTML = step3Html(rc, st, analysis, sandbox);
  if (s4) s4.innerHTML = step4Html(rc, analysis, patch, sandbox);
}

function step1Html(st, analysis) {
  const vc = analysis.verdict_cluster || {};
  const tp = analysis.tag_pressure || {};
  const sus = analysis.suspect_result || {};
  const chain = Array.isArray(vc.chain) ? vc.chain : [];
  const has = !!analysis.verdict_cluster;
  const chainHtml = chain.map((c, i) => {
    const item = `<span class="chain-item${c.is_current ? ' current' : ''}">${verdictBadge(c.verdict)} <span class="muted">第 ${esc(c.attempt)} 次</span></span>`;
    return i === 0 ? item : `<span class="chain-arrow">→</span>${item}`;
  }).join('');
  const transitions = (Array.isArray(vc.transitions) ? vc.transitions : [])
    .map(t => `<li>${esc(t.from)} → ${esc(t.to)}：${esc(t.text)}</li>`).join('');
  const tagRows = (Array.isArray(tp.rows) ? tp.rows : []).map(r => `<tr>
    <td><span class="tag">${esc(r.tag)}</span></td>
    <td class="num">${esc(r.total)}</td><td class="num">${esc(r.accepted)}</td><td class="num">${esc(r.failed)}</td>
    <td class="num ${Number(r.fail_rate) >= 0.5 ? 'rate-high' : 'rate-low'}">${esc(fmtPct(r.fail_rate))}</td>
  </tr>`).join('');
  const suspectRows = (Array.isArray(sus.suspect_regions) ? sus.suspect_regions : []).map(sr => {
    const conf = Math.round((Number(sr.confidence) || 0) * 100);
    return `<tr>
      <td class="num nowrap">${esc(sr.start_line)}–${esc(sr.end_line)}</td>
      <td>${esc(sr.kind)}</td>
      <td class="nowrap"><span class="conf-bar"><span class="conf-fill" style="width:${conf}%"></span></span>${esc(fmtPct(sr.confidence))}</td>
      <td class="suspect-hint">${esc(sr.hint)}</td>
      <td class="suspect-snippet">${esc(sr.snippet)}</td>
    </tr>`;
  }).join('');
  const stderr = Array.isArray(sus.stderr_context) ? sus.stderr_context : [];

  return `<div class="card-head">
    <div class="card-title"><span class="step-num">1</span>生成分析</div>
    <button class="btn btn-sm btn-primary" data-act="analyze">${has ? '重新生成分析' : '生成分析'}</button>
  </div>
  <p class="hint">本地静态分析，不消耗模型额度：verdict 链聚类、标签失败压力、嫌疑代码区间。</p>
  ${has ? `
    <div class="callout info">${esc(vc.summary || '')}</div>
    <h3>Verdict 链</h3>
    <div class="chain">${chainHtml || '<span class="hint">无历史记录</span>'}</div>
    ${transitions ? `<ul class="hint" style="margin:8px 0 0 18px;padding:0">${transitions}</ul>` : ''}
    <div class="kv-grid" style="margin-top:10px">
      <div class="kv"><div class="k">尝试次数</div><div class="v">${esc(vc.attempt_count || 0)}</div></div>
      <div class="kv"><div class="k">当前提交 verdict</div><div class="v">${verdictBadge((st.submission || {}).verdict || '—')} <span class="muted">${esc((vc.problem || {}).problem_id || '')}</span></div></div>
      <div class="kv"><div class="k">最佳得分</div><div class="v">${esc(vc.best_score === undefined ? '—' : vc.best_score)}</div></div>
    </div>
    <h3 style="margin-top:14px">标签压力</h3>
    ${tagRows ? `<div class="table-wrap"><table class="data"><thead><tr><th>标签</th><th style="text-align:right">提交</th><th style="text-align:right">AC</th><th style="text-align:right">失败</th><th style="text-align:right">失败率</th></tr></thead><tbody>${tagRows}</tbody></table></div>` : `<div class="hint">${esc(tp.note || '暂无标签统计')}</div>`}
    <h3 style="margin-top:14px">嫌疑区间</h3>
    ${sus.available
      ? (suspectRows ? `<div class="table-wrap"><table class="data"><thead><tr><th>行区间</th><th>类型</th><th>置信度</th><th>提示</th><th>代码片段</th></tr></thead><tbody>${suspectRows}</tbody></table></div>` : '<div class="callout ok">未命中明显的静态模式；这不等于代码一定正确。</div>')
      : `<div class="callout warn">${esc(sus.reason || '无法做代码级定位')}</div>`}
    ${stderr.length ? `<details style="margin-top:10px"><summary class="hint">运行期 stderr（最近 20 行）</summary><pre class="raw">${esc(stderr.join('\n'))}</pre></details>` : ''}
  ` : '<div class="callout info">点击「生成分析」后，这里会显示 verdict 链、标签压力与嫌疑区间。</div>'}`;
}

function step2Html(rc, st, analysis, patch) {
  const has = !!patch.patch;
  const settings = st.settings || {};
  const openaiWarn = rc.provider === 'openai' && !settings.configured
    ? '<div class="callout warn">模型尚未配置。请先在「同步与导入」页的模型设置里填写 base_url / model / api_key。</div>' : '';
  return `<div class="card-head">
    <div class="card-title"><span class="step-num">2</span>生成补丁</div>
    <div class="actions">
      <select id="patch-provider" style="width:auto">${optionsHtml([
        ['history', 'history（历史版本，离线）'], ['openai', 'openai（模型生成）']
      ], rc.provider)}</select>
      <button class="btn btn-sm btn-primary" data-act="patch" ${analysis.verdict_cluster ? '' : 'disabled'}>${has ? '重新生成补丁' : '生成补丁'}</button>
    </div>
  </div>
  <p class="hint">补丁写入前经 git apply --check 预验证；不通过则如实报错，不进入下一步。</p>
  ${openaiWarn}
  ${has ? `
    <div class="kv-grid">
      <div class="kv"><div class="k">来源 provider</div><div class="v">${esc(patch.provider || '—')}</div></div>
      <div class="kv"><div class="k">模型</div><div class="v">${esc(patch.model || '—')}</div></div>
      <div class="kv"><div class="k">补丁格式</div><div class="v">${esc(patch.format || '—')}</div></div>
      <div class="kv"><div class="k">验证状态</div><div class="v">${patch.validated ? '已通过预验证' : '未验证'}</div></div>
    </div>
    ${patch.error ? `<div class="callout warn">${esc(patch.error)}</div>` : ''}
    ${(Array.isArray(patch.warnings) && patch.warnings.length) ? `<div class="callout warn">${esc(patch.warnings.join('；'))}</div>` : ''}
    ${diffHtml(patch.patch)}
    ${patch.patch_applied ? `<div class="callout ok" style="margin-top:10px">已应用，fix commit：${esc(patch.fix_commit || '')}</div>` : ''}
  ` : `<div class="callout info">${analysis.verdict_cluster ? '选择来源后点击「生成补丁」。' : '请先完成第 1 步：生成分析。'}</div>`}`;
}

function step3Html(rc, st, analysis, sb) {
  const has = !!sb.runner;
  const cap = st.sandbox || {};
  const before = sb.before || {}, after = sb.after || {};
  const sampleRows = (Array.isArray(after.samples) ? after.samples : []).map(s => `<tr>
    <td class="num">${esc(s.index)}</td>
    <td>${verdictBadge(s.verdict)}</td>
    <td>${s.passed ? '<span class="badge badge-ok">通过</span>' : '<span class="badge badge-bad">未通过</span>'}</td>
    <td class="suspect-snippet">${esc(s.expected)}</td>
    <td class="suspect-snippet">${esc(s.stdout)}</td>
  </tr>`).join('');

  let noteHtml = '';
  if (has) {
    if (sb.error) noteHtml = `<div class="callout err">${esc(sb.error)}</div>`;
    else if (!sb.sample_count) noteHtml = '<div class="callout warn">未做完整数据验证：当前没有自定义样例，沙箱仅完成编译检查。</div>';
    else if (sb.verified_full) noteHtml = `<div class="callout ok">${esc(sb.note || '样例全部通过，但仅代表自备样例')} — 自备样例全部通过不等同于完整数据验证。</div>`;
    else noteHtml = `<div class="callout warn">${esc(sb.note || '仍有样例未通过，请勿直接采纳补丁')}</div>`;
  }

  return `<div class="card-head">
    <div class="card-title"><span class="step-num">3</span>沙箱验证</div>
    <div class="actions">
      <select id="sandbox-runner" style="width:auto">${optionsHtml([
        ['auto', 'auto（自动选择）'], ['docker', 'docker（完整隔离）'], ['local', 'local（弱隔离）']
      ], rc.runner)}</select>
      <button class="btn btn-sm btn-primary" data-act="sandbox" ${analysis.patch_result && analysis.patch_result.validated ? '' : 'disabled'}>${has ? '重新验证' : '运行沙箱验证'}</button>
    </div>
  </div>
  <p class="hint">当前通道：${esc(cap.active || '—')} · 隔离：${esc(cap.isolation || '—')}。${esc(cap.note || '')}</p>
  ${!analysis.patch_result || !analysis.patch_result.validated ? '<div class="callout info">请先完成第 2 步并通过补丁预验证。</div>' : ''}
  ${has ? `
    ${noteHtml}
    <div class="compare-grid">
      <div class="card" style="box-shadow:none">
        <div class="hint">修复前</div>
        <div class="verdict-big">${verdictBadge(sb.verdict_before || '—')}</div>
        <div class="hint">样例通过 ${esc(before.passed_samples || 0)} / ${esc(before.total_samples || 0)} · ${esc(before.compiled ? '已编译' : '未编译')}</div>
        ${before.stderr_tail ? `<pre class="raw" style="margin-top:8px">${esc(before.stderr_tail)}</pre>` : ''}
      </div>
      <div class="card" style="box-shadow:none">
        <div class="hint">修复后</div>
        <div class="verdict-big">${verdictBadge(sb.verdict_after || '—')}</div>
        <div class="hint">样例通过 ${esc(after.passed_samples || 0)} / ${esc(after.total_samples || 0)} · ${esc(after.compiled ? '已编译' : '未编译')}</div>
        ${after.stderr_tail ? `<pre class="raw" style="margin-top:8px">${esc(after.stderr_tail)}</pre>` : ''}
      </div>
    </div>
    <div class="kv-grid" style="margin-top:10px">
      <div class="kv"><div class="k">实际 runner</div><div class="v">${esc(sb.runner || '—')}</div></div>
      <div class="kv"><div class="k">隔离强度</div><div class="v">${esc(sb.isolation || '—')}</div></div>
      <div class="kv"><div class="k">样例数</div><div class="v">${esc(sb.sample_count || 0)}</div></div>
      <div class="kv"><div class="k">结果改善</div><div class="v">${sb.improved ? '是' : '否'}</div></div>
    </div>
    ${sampleRows ? `<h3 style="margin:14px 0 8px">样例明细（修复后）</h3><div class="table-wrap"><table class="data"><thead><tr><th>#</th><th>Verdict</th><th>结果</th><th>期望输出</th><th>实际输出</th></tr></thead><tbody>${sampleRows}</tbody></table></div>` : ''}
  ` : ''}`;
}

function step4Html(rc, analysis, patch, sb) {
  const canApply = !!patch.validated && !!patch.patched_source;
  const applied = !!patch.patch_applied;
  const blocked = Number(sb.sample_count || 0) > 0 && !sb.verified_full;
  return `<div class="card-head">
    <div class="card-title"><span class="step-num">4</span>应用并提交</div>
    <button class="btn btn-sm btn-primary" data-act="apply" ${(canApply && !applied) ? '' : 'disabled'}>${applied ? '已应用' : '应用补丁并提交'}</button>
  </div>
  <label class="field">备注（写入 fix commit body）
    <textarea id="apply-note" rows="2" placeholder="例如：根据样例修正边界条件">${esc(rc.note)}</textarea>
  </label>
  ${!canApply ? '<div class="callout info" style="margin-top:10px">请先完成第 2 步并通过补丁预验证。</div>' : ''}
  ${blocked ? '<div class="callout warn">样例未全部通过，应用会被拒绝；请人工检查后再试。</div>' : ''}
  ${applied ? `<div class="callout ok" style="margin-top:10px">补丁已作为独立 fix commit 写入本地仓库：${esc(patch.fix_commit || '')}<br>原提交保持不变，请自行决定是否提交回 OJ。</div>` : ''}`;
}

function bindReviewEvents(id) {
  const root = $('#analysis-root');
  if (!root) return;
  root.addEventListener('click', e => {
    const btn = e.target.closest('button[data-act]');
    if (!btn || btn.disabled) return;
    const act = btn.getAttribute('data-act');
    const enc = encodeURIComponent(id);
    if (act === 'analyze') {
      busy(btn, async () => {
        await api.post(`/api/review/${enc}/analyze`);
        await refreshReview(id);
        showPageAlert('success', '分析已生成');
      }, '分析中…');
    } else if (act === 'patch') {
      busy(btn, async () => {
        const res = await api.post(`/api/review/${enc}/patch`, { provider: ensureReview(id).provider });
        await refreshReview(id);
        if (res.error) showPageAlert('warn', res.error);
        else showPageAlert('success', '补丁已生成并通过预验证');
      }, '生成中…');
    } else if (act === 'sandbox') {
      busy(btn, async () => {
        const res = await api.post(`/api/review/${enc}/sandbox`, { runner: ensureReview(id).runner });
        await refreshReview(id);
        if (res.error) showPageAlert('error', res.error);
        else if (!res.sample_count) showPageAlert('warn', '仅完成编译检查：没有样例，未做完整数据验证');
        else showPageAlert('success', '沙箱对照完成');
      }, '运行中…');
    } else if (act === 'apply') {
      busy(btn, async () => {
        const noteEl = $('#apply-note');
        const note = noteEl ? noteEl.value : '';
        ensureReview(id).note = note;
        const res = await api.post(`/api/review/${enc}/apply`, { note });
        await refreshReview(id);
        showPageAlert('success', `已生成 fix commit：${res.git_commit || ''}`);
      }, '提交中…');
    }
  });
  root.addEventListener('change', e => {
    const rc = ensureReview(id);
    if (e.target.id === 'patch-provider') rc.provider = e.target.value;
    if (e.target.id === 'sandbox-runner') rc.runner = e.target.value;
  });
  root.addEventListener('input', e => {
    if (e.target.id === 'apply-note') ensureReview(id).note = e.target.value;
  });
}

/* ============================== 同步与导入 ============================== */

function envCardsHtml(env, ov) {
  const items = [
    ['git', 'Git'], ['docker', 'Docker'], ['python', 'Python'],
    ['node', 'Node.js'], ['gpp', 'g++'], ['websocket', 'WebSocket']
  ];
  let html = items.map(it => {
    const key = it[0], label = it[1];
    const e = env[key] || {};
    const ok = !!e.available;
    let detail = e.version || e.path || '';
    if (!detail && key === 'websocket') detail = ok ? '实时同步日志可用' : '缺少 websockets / wsproto 依赖';
    return `<div class="env-card"><div class="env-name"><span>${esc(label)}</span><span class="badge ${ok ? 'badge-ok' : 'badge-bad'}">${ok ? '可用' : '不可用'}</span></div><div class="env-detail">${esc(detail || '—')}</div></div>`;
  }).join('');
  html += `<div class="env-card"><div class="env-name"><span>Python 版本</span></div><div class="env-detail">${esc(env.python_version || '—')}</div></div>`;
  html += `<div class="env-card"><div class="env-name"><span>运行形态</span></div><div class="env-detail">${env.frozen ? '发行版（冻结）' : '源码运行'}</div></div>`;
  if (ov) {
    html += `<div class="env-card" style="grid-column:1/-1"><div class="env-name"><span>仓库 / 索引路径</span></div>
      <div class="env-detail">仓库：${esc(ov.repo_path || '—')}<br>索引：${esc(ov.index_path || '—')}</div></div>`;
    if (ov.sandbox) {
      html += `<div class="env-card" style="grid-column:1/-1"><div class="env-name"><span>沙箱通道</span><span class="badge ${ov.sandbox.active === 'docker' ? 'badge-ok' : 'badge-bad'}">${esc(ov.sandbox.active || '—')}</span></div>
        <div class="env-detail">隔离：${esc(ov.sandbox.isolation || '—')}<br>${esc(ov.sandbox.note || '')}</div></div>`;
    }
  }
  return html;
}

async function renderSync() {
  setMain(`<div class="page">
    <div class="page-head"><div><h1>同步与导入</h1><div class="subtitle">同步 Codeforces · 手动导入 · 模型设置 · 样例 · 环境自检</div></div>
      <div class="actions"><a class="btn btn-sm" href="#/">返回时间线</a></div></div>
    ${pageAlertHtml()}

    <div class="card">
      <div class="card-head"><div class="card-title">Codeforces 同步</div><div class="hint">WebSocket 实时日志</div></div>
      <div class="form-grid">
        <label class="field">Handle<input id="sync-handle" placeholder="例如：tourist" autocomplete="off"></label>
        <label class="field">拉取条数<input id="sync-limit" type="number" min="1" max="5000" value="100"></label>
        <label class="field" style="justify-content:flex-end"><span><input id="sync-source" type="checkbox" checked> 同时抓取源码</span></label>
      </div>
      <div class="actions" style="margin-top:12px">
        <button class="btn btn-primary" id="btn-sync">开始同步</button>
        <button class="btn" id="btn-sync-stop" disabled>停止</button>
      </div>
      <div class="progress-track"><div class="progress-fill" id="sync-progress"></div></div>
      <div class="log-box" id="sync-log"><div class="log-line log-muted">等待同步…</div></div>
      <p class="hint" style="margin-top:8px">提示：源码抓取逐场比赛进行；关闭「同时抓取源码」可先快速归档元数据。</p>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">手动导入</div><div class="hint">按源码摘要去重，不写入占位代码</div></div>
      <div class="form-grid">
        <label class="field">平台<input id="imp-platform" placeholder="manual / codeforces / luogu"></label>
        <label class="field">题号<input id="imp-problem" placeholder="例如：1920B"></label>
        <label class="field">题名<input id="imp-name" placeholder="题目标题"></label>
        <label class="field">语言<input id="imp-lang" placeholder="GNU C++17"></label>
        <label class="field">Verdict<input id="imp-verdict" placeholder="WA / AC / TLE"></label>
        <label class="field">提交 ID（可选）<input id="imp-sid" placeholder="平台原生提交 ID"></label>
        <label class="field">提交时间（可选）<input id="imp-time" placeholder="ISO 时间，留空取当前时间"></label>
      </div>
      <label class="field" style="margin-top:12px">标签（逗号分隔）
        <input id="imp-tags" placeholder="dp, math, greedy">
      </label>
      <label class="field" style="margin-top:12px">源码
        <textarea id="imp-source" rows="5" placeholder="粘贴源代码；若下方填写完整 JSON，则以 JSON 为准"></textarea>
      </label>
      <label class="field" style="margin-top:12px">完整 JSON（可选，填写后覆盖上方字段）
        <textarea id="import-json" rows="6" placeholder='{"platform":"codeforces","problem_id":"1920B","source_code":"...","verdict":"WA"}'></textarea>
      </label>
      <div class="actions" style="margin-top:12px"><button class="btn btn-primary" id="btn-import">导入提交</button></div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">一步提取（支持洛谷题目）</div><div class="hint">归档 + 自动生成分析，结果可继续复盘</div></div>
      <p class="hint">粘贴扩展抓取到的 JSON 或手动填写；platform 省略时，题号以 P 开头会自动识别为 luogu。重复源码按摘要去重，不会新增重复 commit。</p>
      <label class="field">提取 JSON
        <textarea id="extract-json" rows="7" placeholder='{"platform":"luogu","problem_id":"P1001","source_code":"...","verdict":"AC","samples":[{"input":"...","output":"..."}]}'></textarea>
      </label>
      <div class="actions" style="margin-top:12px"><button class="btn btn-primary" id="btn-extract">提取并分析</button></div>
      <div id="extract-result" style="margin-top:10px"></div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">模型设置</div><div class="hint">openai provider 的补丁生成使用；密钥仅回显掩码</div></div>
      <div class="form-grid">
        <label class="field">Provider<select id="set-provider">${optionsHtml([['openai', 'openai'], ['other', 'other（自定义）']], 'openai')}</select></label>
        <label class="field">Base URL<input id="set-base" placeholder="https://api.example.com/v1"></label>
        <label class="field">Model<input id="set-model" placeholder="模型名称"></label>
        <label class="field">API Key<input id="set-key" type="password" autocomplete="new-password" placeholder="留空保持不变"></label>
        <label class="field">Max Tokens<input id="set-max" type="number" min="0" placeholder="例如：2048"></label>
      </div>
      <div class="actions" style="margin-top:12px"><button class="btn btn-primary" id="btn-settings">保存设置</button></div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">索引工具</div><div class="hint">索引可随时从 Git 历史完整重建</div></div>
      <div class="actions"><button class="btn" id="btn-reindex">从 Git 重建索引</button></div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">自定义样例</div><div class="hint">沙箱验证使用 data/testdata 下的样例</div></div>
      <div class="form-grid">
        <label class="field">平台<input id="td-platform" placeholder="codeforces"></label>
        <label class="field">题号<input id="td-problem" placeholder="1920B"></label>
      </div>
      <label class="field" style="margin-top:12px">样例 JSON
        <textarea id="td-json" rows="6" placeholder='{"samples":[{"input":"...","output":"..."}]}'></textarea>
      </label>
      <div class="actions" style="margin-top:12px">
        <button class="btn" id="btn-td-load">读取样例</button>
        <button class="btn btn-primary" id="btn-td-save">保存样例</button>
      </div>
      <div id="td-result" style="margin-top:10px"></div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">本机环境</div><div class="hint">来自 /api/env 自检</div></div>
      <div class="env-grid" id="env-grid"><div class="state-card">正在检测环境…</div></div>
    </div>
  </div>`);
  bindSyncEvents();
  await loadSettingsAndEnv();
}

async function loadSettingsAndEnv() {
  try {
    const s = await api.get('/api/settings');
    if ($('#set-provider')) $('#set-provider').value = s.provider || 'openai';
    if ($('#set-base')) $('#set-base').value = s.base_url || '';
    if ($('#set-model')) $('#set-model').value = s.model || '';
    if ($('#set-max')) $('#set-max').value = s.max_tokens === undefined ? '' : s.max_tokens;
    if ($('#set-key')) $('#set-key').placeholder = s.configured && s.api_key_masked
      ? `已配置：${s.api_key_masked}（留空保持不变）` : '留空表示不修改';
  } catch (e) { /* 保存时再提示 */ }

  let env = state.overview && state.overview.env;
  if (!env) {
    try { env = await api.get('/api/env'); } catch (e) { env = null; }
  }
  const box = $('#env-grid');
  if (box) {
    box.innerHTML = env ? envCardsHtml(env, state.overview)
      : '<div class="callout err">环境自检信息加载失败。</div>';
  }
}

function appendLog(text, kind) {
  const log = $('#sync-log');
  if (!log) return;
  const line = document.createElement('div');
  line.className = 'log-line log-' + (kind || 'muted');
  line.textContent = String(text); // 使用 textContent 避免 XSS
  log.appendChild(line);
  log.scrollTop = log.scrollHeight;
}

function setSyncRunning(on) {
  const start = $('#btn-sync'), stop = $('#btn-sync-stop');
  if (!start) return;
  start.disabled = !!on;
  if (stop) stop.disabled = !on;
  start.innerHTML = on ? '<span class="spinner"></span> 同步中…' : '开始同步';
}

function handleSyncEvent(ev) {
  const t = ev.type;
  if (t === 'progress') {
    const labels = { start: '开始', 'user.status': '拉取提交列表', 'contest.status': '抓取源码', built: '构建提交' };
    let text = '[进度] ' + (labels[ev.phase] || ev.phase || '处理中');
    if (ev.fetched !== undefined) text += ` 已获取 ${ev.fetched}`;
    if (ev.limit !== undefined) text += ` / ${ev.limit}`;
    if (ev.contest_id !== undefined) text += ` 比赛 ${ev.contest_id}（${ev.contest_index}/${ev.contest_total}）`;
    if (ev.sources_found !== undefined) text += ` 已找到源码 ${ev.sources_found}`;
    if (ev.submissions !== undefined) text += ` 生成提交 ${ev.submissions}`;
    appendLog(text, 'info');
    let pct = 0;
    if (ev.contest_total) pct = Math.round((Number(ev.contest_index || 0) / Number(ev.contest_total)) * 100);
    else if (ev.limit) pct = Math.round((Number(ev.fetched || 0) / Number(ev.limit)) * 100);
    const bar = $('#sync-progress');
    if (bar) bar.style.width = Math.max(0, Math.min(100, pct || 0)) + '%';
    return;
  }
  if (t === 'archived') {
    if (ev.status === 'archived') appendLog(`已归档 ${ev.problem_id || ''} ${ev.verdict || ''} (${shortSha(ev.git_commit)})`, 'ok');
    else if (ev.status === 'skipped') appendLog(`跳过 ${ev.id || ''}：${ev.reason || ''}`, 'muted');
    else appendLog(`失败 ${ev.id || ''}：${ev.reason || ''}`, 'err');
    return;
  }
  if (t === 'done') {
    const errors = Array.isArray(ev.errors) ? ev.errors.length : 0;
    appendLog(`同步完成：抓取 ${ev.fetched || 0}，归档 ${ev.archived || 0}，跳过 ${ev.skipped || 0}，错误 ${errors}`, 'ok');
    showPageAlert('success', `同步完成：归档 ${ev.archived || 0} 条，跳过 ${ev.skipped || 0} 条`);
    loadMeta(true);
    return;
  }
  if (t === 'error') {
    appendLog('错误：' + (ev.message || ''), 'err');
    showPageAlert('error', ev.message || '同步失败');
    return;
  }
  appendLog(JSON.stringify(ev), 'muted');
}

function bindSyncEvents() {
  $('#btn-sync').addEventListener('click', () => {
    const handle = $('#sync-handle').value.trim();
    if (!handle) { showPageAlert('error', '请填写 Codeforces handle'); return; }
    const limit = Math.max(1, Math.min(5000, Number($('#sync-limit').value) || 100));
    const withSource = $('#sync-source').checked;
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const url = `${proto}//${location.host}/ws/sync?handle=${encodeURIComponent(handle)}&limit=${limit}&with_source=${withSource ? 'true' : 'false'}`;
    let ws;
    try { ws = new WebSocket(url); }
    catch (e) { showPageAlert('error', '无法建立 WebSocket 连接：' + e.message); return; }
    state.syncSocket = ws;
    setSyncRunning(true);
    const log = $('#sync-log');
    if (log) log.innerHTML = '';
    const bar = $('#sync-progress');
    if (bar) bar.style.width = '0%';
    appendLog('正在连接同步服务…', 'info');
    ws.onmessage = e => {
      let ev;
      try { ev = JSON.parse(e.data); }
      catch (_) { appendLog(String(e.data), 'muted'); return; }
      handleSyncEvent(ev);
    };
    ws.onerror = () => {
      appendLog('WebSocket 连接出错，请确认后端已安装 WebSocket 依赖', 'err');
      showPageAlert('error', '同步连接出错');
      setSyncRunning(false);
    };
    ws.onclose = () => {
      setSyncRunning(false);
      appendLog('连接已关闭', 'muted');
    };
  });

  $('#btn-sync-stop').addEventListener('click', () => {
    if (state.syncSocket) {
      appendLog('已请求停止同步', 'warn');
      state.syncSocket.close();
      state.syncSocket = null;
    }
  });

  $('#btn-import').addEventListener('click', e => {
    busy(e.currentTarget, async () => {
      let payload;
      const raw = $('#import-json').value.trim();
      if (raw) {
        try { payload = JSON.parse(raw); }
        catch (err) { throw new Error('JSON 解析失败：' + err.message); }
      } else {
        const code = $('#imp-source').value;
        if (!code.trim()) throw new Error('请填写 source_code，或直接粘贴完整 JSON');
        payload = {
          platform: $('#imp-platform').value.trim() || 'manual',
          problem_id: $('#imp-problem').value.trim(),
          problem_name: $('#imp-name').value.trim(),
          language: $('#imp-lang').value.trim() || 'C++17',
          verdict: $('#imp-verdict').value.trim() || 'UNKNOWN',
          submission_id: $('#imp-sid').value.trim(),
          submitted_at: $('#imp-time').value.trim(),
          tags: $('#imp-tags').value.split(',').map(s => s.trim()).filter(Boolean),
          source_code: code
        };
      }
      const res = await api.post('/api/import', payload);
      const extra = res.samples_saved ? ` · 已保存 ${res.samples_saved} 组样例` : '';
      showPageAlert('success', `导入结果：${res.status || '完成'} · ${res.id || ''}${extra}`);
      await loadMeta(true);
    }, '导入中…');
  });

  $('#btn-extract').addEventListener('click', e => {
    busy(e.currentTarget, async () => {
      const raw = $('#extract-json').value.trim();
      if (!raw) throw new Error('请粘贴要提取的 JSON');
      let payload;
      try { payload = JSON.parse(raw); }
      catch (err) { throw new Error('JSON 解析失败：' + err.message); }
      const res = await api.post('/api/extract', payload);
      const imp = res.import || {};
      const box = $('#extract-result');
      if (box) {
        box.innerHTML = `<div class="callout ok">
          提取结果：${esc(imp.status || '完成')} · ${esc(res.submission_id || '')}
          ${res.analysis ? ' · 已生成复盘分析' : ''}
          ${imp.reason ? '<br>' + esc(imp.reason) : ''}
          <br><a href="${esc(res.review_url || '#/')}">打开复盘 →</a>
        </div>`;
      }
      showPageAlert('success', '一步提取完成');
      await loadMeta(true);
    }, '提取中…');
  });

  $('#btn-settings').addEventListener('click', e => {
    busy(e.currentTarget, async () => {
      const body = {
        provider: $('#set-provider').value,
        base_url: $('#set-base').value.trim(),
        model: $('#set-model').value.trim(),
        max_tokens: Number($('#set-max').value) || 0
      };
      const key = $('#set-key').value.trim();
      if (key && key.indexOf('…') < 0) body.api_key = key;
      const res = await api.post('/api/settings', body);
      $('#set-key').value = '';
      $('#set-key').placeholder = res.configured && res.api_key_masked
        ? `已配置：${res.api_key_masked}（留空保持不变）` : '留空表示不修改';
      showPageAlert('success', '模型设置已保存');
    }, '保存中…');
  });

  $('#btn-reindex').addEventListener('click', e => {
    busy(e.currentTarget, async () => {
      const res = await api.post('/api/reindex');
      showPageAlert('success', `重建完成：扫描 ${res.commits_scanned || 0} 个 commit，恢复 ${res.submissions_rebuilt || 0} 条提交`);
      await loadMeta(true);
    }, '重建中…');
  });

  $('#btn-td-load').addEventListener('click', e => {
    busy(e.currentTarget, async () => {
      const p = $('#td-platform').value.trim(), pid = $('#td-problem').value.trim();
      if (!p || !pid) throw new Error('请填写平台和题号');
      const res = await api.get(`/api/testdata/${encodeURIComponent(p)}/${encodeURIComponent(pid)}`);
      $('#td-json').value = JSON.stringify({ samples: res.samples || [] }, null, 2);
      $('#td-result').innerHTML = `<div class="callout info">读取到 ${esc(res.count || 0)} 组样例，路径：${esc(res.path || '')}</div>`;
    }, '读取中…');
  });

  $('#btn-td-save').addEventListener('click', e => {
    busy(e.currentTarget, async () => {
      const p = $('#td-platform').value.trim(), pid = $('#td-problem').value.trim();
      if (!p || !pid) throw new Error('请填写平台和题号');
      let body;
      try { body = JSON.parse($('#td-json').value); }
      catch (err) { throw new Error('JSON 解析失败：' + err.message); }
      const res = await api.post(`/api/testdata/${encodeURIComponent(p)}/${encodeURIComponent(pid)}`, body);
      $('#td-result').innerHTML = `<div class="callout ok">已保存 ${esc(res.count || 0)} 组样例，路径：${esc(res.path || '')}</div>`;
    }, '保存中…');
  });
}

/* ============================== 启动 ============================== */

function boot() {
  window.addEventListener('hashchange', () => {
    if (state.syncSocket && parseRoute().name !== 'sync') {
      try { state.syncSocket.close(); } catch (_) { /* 忽略 */ }
      state.syncSocket = null;
    }
    route();
  });
  route();
  loadMeta(true);
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
else boot();
