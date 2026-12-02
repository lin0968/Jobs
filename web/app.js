// Ssun JOBS 前端：只負責顯示與觸控。狀態全部由後端（小賈維斯）用 SSE 推過來，觸控動作用 POST 回傳。
//   網址參數 t=存取碼（後端產生）；demo=ui-01…ui-13 只顯示示範畫面、不連後端（截圖對照設計稿用）。
const P = new URLSearchParams(location.search);
const TOKEN = P.get('t') || '';
const DEMO = P.get('demo');
const W = 1280, H = 892;
const WEEK = '日一二三四五六';
const PAGES = {
  monitor: { name: '雲監視器', icon: 'camera', chip: '客廳・即時監控' },
  drive:   { name: '雲端硬碟', icon: 'cloudUp' },
  docs:    { name: '文書處理', icon: 'briefcase' },
  butler:  { name: '智慧管家', icon: 'house' },
};
const FUNC = Object.keys(PAGES);
// 雲端版：cloud.html 先設 window.LOCALCHAT_CLOUD = true。不開 SSE，狀態由 cloud.js 經 window.JOBS 餵進來，觸控動作交給 JOBS.onAction。
const CLOUD = !!window.LOCALCHAT_CLOUD;

let S = { page: 'standby', overlay: null, status: { online: true, battery: null }, weather: null };
const JOBS = window.JOBS = {
  demo: DEMO,
  setState(s) { S = s || {}; render(); },
  setLevel(v) { document.documentElement.style.setProperty('--lv', v); },
  get state() { return S; },
  onAction: null,          // (action, extra) => void，雲端版由 cloud.js 設定
  busy: () => false,       // 設定頁、對話框開著時回傳 true：畫布不處理點擊與快捷鍵
};
const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const ic = (name, ...args) => { const v = ICONS[name]; return typeof v === 'function' ? v(...args) : (v || ''); };

// ── 縮放：設計稿 1280×892 等比放進視窗 ───────────────────────────
function fit() {
  const s = Math.min(innerWidth / W, innerHeight / H);
  document.documentElement.style.setProperty('--scale', s);
}
addEventListener('resize', fit);
fit();

// ── 頂列 ─────────────────────────────────────────────────────
const pad = (n) => String(n).padStart(2, '0');
function nowText() { const d = new Date(); return `${pad(d.getHours())}:${pad(d.getMinutes())}`; }
function header() {
  const st = S.status || {};
  const bat = st.battery == null ? '' :
    `<span class="battery">${ic('battery', st.battery, st.charging)}<span>${st.battery}%</span></span>`;
  return `<div class="brand">${esc(S.brand || 'Ssun')}</div>
    <div class="status"><span class="clock" id="hclock">${nowText()}</span>
      <span class="wifi">${st.online === false ? ic('wifiOff') : ic('wifi')}</span>${bat}</div>
    <div class="gear" data-act="settings" title="設定">${ic('gear')}</div>`;
}

// ── 底層頁面：待機、主畫面、四大功能 ───────────────────────────
function standbyHtml() {
  const d = new Date();
  const w = S.weather;
  const wx = w ? `<div class="wx">${ic(w.icon || 'partly')}<span class="sep"></span><span class="t">${esc(w.temp)}°C</span><span class="c">${esc(w.text)}</span></div>` : '';
  return `<div class="view standby" data-act="tap:home"><div class="blob"></div>
    <div class="big" id="sbclock">${nowText()}</div>
    <div class="date" id="sbdate">${d.getMonth() + 1}月${d.getDate()}日　星期${WEEK[d.getDay()]}</div>${wx}</div>`;
}
function homeHtml() {
  const cards = FUNC.map((k, i) => `<div class="card c${i + 1}" data-act="tap:${k}"><div class="ic">${ic(PAGES[k].icon)}</div>
    <div class="lb">${PAGES[k].name}</div></div>`).join('');
  return `<div class="view home">${cards}</div>`;
}
function funcHtml(key) {
  const p = PAGES[key];
  const chips = key === 'monitor'
    ? `<div class="chip l"><span class="dot"></span>${esc(p.chip)}</div><div class="chip r"><span class="rec"></span>LIVE</div>` : '';
  return `<div class="view func ${key}"><div class="panel">${chips}
    <div class="nm">${p.name}</div><div class="sub">功能畫面開發中・可說「回主畫面」</div>
    <div class="back" data-act="tap:home">‹ 主畫面</div></div></div>`;
}
function pageHtml() {
  if (S.page === 'home') return homeHtml();
  if (PAGES[S.page]) return funcHtml(S.page);
  return standbyHtml();
}

// ── 互動畫面 ─────────────────────────────────────────────────
// 每個畫面回傳 [結構代號, html]；結構相同時只更新 data-b（文字）與 data-w（進度寬度），球體動畫不會重來。
const halo = '<div class="halo"><i></i><i></i><i></i><i></i></div>';
const orb = (x, y, d, inner = '') => `<div class="orb" style="left:${x}px;top:${y}px;width:${d}px;height:${d}px">${inner ? `<div class="in">${inner}</div>` : ''}</div>`;
const miniOrb = (d) => `<div class="orb mini" style="width:${d}px;height:${d}px"></div>`;

const FULL = {
  listening: (o) => ['listening', `<div class="view ov listening">${halo}${orb(640, 452, 290)}
      <div class="title top">我在聽…</div>
      <div class="pill bottom"><span class="txt fit" data-b="text">${esc(o.text || '…')}</span></div></div>`],
  thinking: (o) => ['thinking', `<div class="view ov thinking">${halo}${orb(640, 452, 290)}
      <div class="title top">思考中…</div>
      <div class="pill bottom"><span class="txt fit" data-b="text">${esc(o.text || '…')}</span></div></div>`],
  answer: (o) => ['answer', `<div class="view ov answer">${halo}${orb(640, 372, 430)}
      <div class="pill bottom"><span class="txt fit" data-b="text">${esc(o.text || '')}</span></div></div>`],
  info: (o) => {
    const c = o.card || {};
    return ['info:' + c.icon, `<div class="view ov info">
      <div class="glass card-big wx-card">
        <div class="place">${ic('pin')}<span data-b="card.place">${esc(c.place)}</span></div>
        <div class="mid"><div class="temp"><span data-b="card.temp">${esc(c.temp)}</span>°C</div><div class="vsep"></div>
          <div class="right">${ic(c.icon || 'partly')}<div class="cond" data-b="card.cond">${esc(c.cond)}</div></div></div>
        <div class="row">${ic('umbrella')}降雨機率 <b data-b="card.rain">${esc(c.rain)}%</b><span class="s"></span>
          ${ic('wind')}風速 <b data-b="card.wind">${esc(c.wind)}</b> km/h<span class="s"></span>${ic('drop')}濕度 <b data-b="card.humidity">${esc(c.humidity)}%</b></div>
      </div>
      <div class="sum-pill">${miniOrb(124)}<span class="sep"></span><span class="txt fit" data-b="text">${esc(o.text || '')}</span></div></div>`];
  },
  device: (o) => {
    const c = o.card || {};
    const ok = o.ok !== false;
    return ['device:' + c.kind, `<div class="view ov device">
      <div class="glass card-big dev-card">
        <div class="head">${ic('house').replace('<svg', '<svg style="width:66px;height:60px"')}<span data-b="card.title">${esc(c.title)}</span></div>
        <div class="art">${ic(c.art || 'ac')}</div><div class="vsep"></div>
        <div class="val fit" data-b="card.value">${esc(c.value)}</div>
        <div class="modes">${c.mode ? `${ic('snowflake')}<span data-b="card.mode">${esc(c.mode)}</span>` : ''}${c.fan ? `<span class="s"></span>${ic('fan')}<span data-b="card.fan">${esc(c.fan)}</span>` : ''}</div>
      </div>
      <div class="sum-pill ok">${miniOrb(124)}<span class="sep"></span><span class="okw">${ok ? ic('check') : ''}<span class="txt" data-b="result">${esc(o.result || '設定完成')}</span></span></div></div>`];
  },
  done: (o) => ['done', `<div class="view ov done">${halo}<div class="badge">${ic('checkBig')}</div>
      <div class="title fit" data-b="title">${esc(o.title)}</div>
      <div class="vcard"><span class="ic">${ic(o.icon || 'alarm')}</span><span class="sep"></span>
        <div class="vv"><div class="v ${String(o.value ?? '').length > 7 ? 'long' : 'fit'}" data-b="value">${esc(o.value)}</div>
        <div class="s">${o.sub && o.icon === 'alarm' ? ic('calendar') : ''}<span data-b="sub">${esc(o.sub || '')}</span></div></div></div></div>`],
  ring: (o) => ['ring', `<div class="view ov done ask">${halo}<div class="badge warn">${ic('bell')}</div>
      <div class="title" data-b="title">${esc(o.title || '鬧鐘時間到')}</div>
      <div class="vcard" style="top:520px;height:190px"><span class="ic">${ic('alarm')}</span><span class="sep"></span>
        <div class="vv"><div class="v" style="font-size:130px" data-b="value">${esc(o.value)}</div>
        <div class="s"><span data-b="sub">${esc(o.sub || '')}</span></div></div></div>
      <div class="btns" style="top:740px"><div class="btn primary" data-act="confirm">${ic('check')}關閉</div>
        <div class="btn" data-act="cancel">${ic('alarm')}貪睡</div></div></div>`],
  confirm: (o) => ['confirm', `<div class="view ov ask">${halo}<div class="badge q">${ic('question')}</div>
      <div class="qcard"><span class="art">${ic(o.art || 'homePower')}</span><span class="sep"></span>
        <div class="q" data-b="question">${esc(balance(o.question))}</div></div>
      <div class="btns"><div class="btn primary" data-act="confirm">${ic('check')}確認</div>
        <div class="btn" data-act="cancel">${ic('closeCircle')}取消</div></div>
      <div class="count" data-b="hint">${esc(o.hint || '說「確認」或「取消」')}</div></div>`],
  error: (o) => ['error', `<div class="view ov ask">${halo}<div class="badge warn">${ic('exclaim')}</div>
      <div class="qcard"><span class="art">${ic(o.art || 'acOffline')}</span><span class="sep"></span>
        <div class="q" style="text-align:center"><span class="one fit" data-b="title">${esc(o.title)}</span><small data-b="sub">${esc(o.sub || '要再試一次嗎？')}</small></div></div>
      <div class="btns">${o.retry === false ? '' : `<div class="btn primary" data-act="retry">${ic('refresh')}重新嘗試</div>`}
        <div class="btn" data-act="cancel"><span style="color:#2f3b4f">${ic('close')}</span>${o.retry === false ? '關閉' : '取消'}</div></div></div>`],
  followup: () => ['followup', `<div class="view ov follow">${halo.replace('class="halo"', 'class="halo" style="top:40%"')}${orb(640, 352, 330)}
      <div class="title">我在這裡</div><div class="sub">${ic('wave')}可以繼續說${ic('wave')}</div></div>`],
  task: (o) => ['task', `<div class="view ov thinking">${halo}${orb(640, 452, 290, ICONS.refresh.replace('<svg', '<svg class="spin"'))}
      <div class="title top">${esc(o.title || '正在處理…')}</div>
      <div class="pill bottom"><span class="ico">${ic(o.icon || 'doc')}</span><span class="sep"></span><span class="txt fit" data-b="text">${esc(o.text)}</span></div></div>`],
  progress: (o) => ['progress', `<div class="view ov prog">
      <div class="glass pcard"><div class="ph">${ic('report')}<span class="s"></span><span data-b="title">${esc(o.title)}</span></div></div>
      ${orb(250, 463, 200)}<div class="pct"><span data-b="percent">${esc(o.percent)}</span>%</div>
      <div class="bar"><i data-w="percent" style="width:${+o.percent || 0}%"></i></div>
      <div class="step">${ic('pencil')}<span class="s"></span><span class="txt fit" data-b="text">${esc(o.text)}</span></div></div>`],
};

// 功能頁上的浮動式對話（UI-13）：保留原頁面，只在底部顯示
const tick = (t) => `${ic('check')}<span data-b="sub">${esc(t)}</span>`;
const FLOAT = {
  listening: (o) => ['f-listen', `<div class="float listening">${miniOrb(150)}<span class="sep"></span>
      <div class="main"><div class="t fit" data-b="text">${esc(o.text || '我在聽…')}</div><div class="s">我在聽…</div></div></div>`],
  thinking: (o) => ['f-think', `<div class="float thinking">${miniOrb(150)}<span class="sep"></span>
      <div class="main"><div class="t fit" data-b="text">${esc(o.text)}</div><div class="s">思考中…</div></div></div>`],
  answer: (o) => ['f-answer', `<div class="float">${miniOrb(170)}<span class="sep"></span>
      <div class="main"><div class="t fit" data-b="text">${esc(o.text)}</div></div></div>`],
  followup: () => ['f-follow', `<div class="float">${miniOrb(150)}<span class="sep"></span>
      <div class="main"><div class="t">我在這裡</div><div class="s">可以繼續說</div></div></div>`],
  task: (o) => ['f-task', `<div class="float thinking">${miniOrb(150)}<span class="sep"></span>
      <div class="main"><div class="t fit" data-b="text">${esc(o.text)}</div><div class="s">${esc(o.title || '正在處理…')}</div></div></div>`],
  device: (o) => { const c = o.card || {}; return ['f-dev', `<div class="float">${miniOrb(170)}<span class="sep"></span>
      <div class="main"><div class="t fit" data-b="card.title2">${esc(c.title2 || (c.title + '已設定'))}</div><div class="s">${o.ok === false ? '' : ic('check')}<span data-b="result">${esc(o.result || '設定完成')}</span></div></div>
      <span class="sep"></span><div class="val">${ic(c.art || 'ac').replace('<svg', '<svg style="width:120px;height:82px"')}<div class="v" data-b="card.value">${esc(c.value)}</div></div></div>`]; },
  done: (o) => ['f-done', `<div class="float">${miniOrb(170)}<span class="sep"></span>
      <div class="main"><div class="t fit" data-b="title">${esc(o.title)}</div><div class="s">${tick(o.sub || '設定完成')}</div></div>
      <span class="sep"></span><div class="val"><div class="v" style="font-size:110px" data-b="value">${esc(o.value)}</div></div></div>`],
  info: (o) => { const c = o.card || {}; return ['f-info', `<div class="float">${miniOrb(170)}<span class="sep"></span>
      <div class="main"><div class="t fit" data-b="text">${esc(o.text || c.place)}</div><div class="s" data-b="card.place">${esc(c.place)}</div></div>
      <span class="sep"></span><div class="val">${ic(c.icon || 'partly').replace('<svg', '<svg style="width:120px;height:82px"')}<div class="v"><span data-b="card.temp">${esc(c.temp)}</span>°C</div></div></div>`]; },
};

// ── 文字排版 ─────────────────────────────────────────────────
// 長問句拆成兩行（盡量在標點或正中間斷開），例如「確定要關閉／所有家電嗎？」
function balance(text) {
  text = String(text ?? '');
  if (text.includes('\n') || text.length <= 7) return text;
  const mid = Math.floor(text.length / 2);
  for (let d = 0; d <= 3; d++) {
    for (const i of [mid + d, mid - d]) {
      if (i > 2 && i < text.length - 2 && '，、。？！,'.includes(text[i - 1])) return text.slice(0, i) + '\n' + text.slice(i);
    }
  }
  return text.slice(0, mid) + '\n' + text.slice(mid);
}
// 一行放不下就把字縮小（最多縮到一半），不截斷
function fitAll(root) {
  root.querySelectorAll('.fit').forEach((el) => {
    el.style.fontSize = '';
    const base = parseFloat(getComputedStyle(el).fontSize);
    let size = base;
    while (el.scrollWidth > el.clientWidth && size > base * 0.5) { size -= 2; el.style.fontSize = size + 'px'; }
  });
}

// ── 繪製 ─────────────────────────────────────────────────────
let pageKey = null, ovKey = null;
function get(o, path) { return path.split('.').reduce((v, k) => (v == null ? v : v[k]), o); }
function bind(root, o) {
  root.querySelectorAll('[data-b]').forEach((el) => {
    let v = get(o, el.dataset.b);
    if (el.dataset.b === 'text' && !v) v = el.closest('.float') ? '' : '…';
    if (el.dataset.b === 'question') v = balance(v);
    if (v != null && el.textContent !== String(v)) el.textContent = v;
  });
  root.querySelectorAll('[data-w]').forEach((el) => { el.style.width = (+get(o, el.dataset.w) || 0) + '%'; });
}
function render() {
  $('#header').innerHTML = header();
  const pk = S.page + (S.page === 'standby' ? JSON.stringify(S.weather) : '');
  if (pk !== pageKey) { $('#page').innerHTML = pageHtml(); pageKey = pk; }
  const o = S.overlay;
  const box = $('#overlay');
  const floating = !!(o && PAGES[S.page] && FLOAT[o.kind] && !o.full);
  const make = o && (floating ? FLOAT : FULL)[o.kind];
  // 全螢幕互動畫面時把底下的頁面藏起來（Chromium 對縮放中的 backdrop-filter 有時會畫到上層）
  $('#page').style.visibility = make && !floating ? 'hidden' : 'visible';
  if (!make) { box.innerHTML = ''; ovKey = null; return; }
  const [key, html] = make(o);
  const k = (floating ? 'F:' : 'O:') + key;
  if (k !== ovKey) { box.innerHTML = html; box.firstElementChild?.classList.add('fade-in'); ovKey = k; }
  else bind(box, o);
  fitAll(box);
}

// 時鐘每秒更新（不重繪整頁）
setInterval(() => {
  const t = nowText();
  for (const id of ['hclock', 'sbclock']) { const el = document.getElementById(id); if (el && el.textContent !== t) el.textContent = t; }
  const dEl = document.getElementById('sbdate');
  if (dEl) { const d = new Date(); const s = `${d.getMonth() + 1}月${d.getDate()}日　星期${WEEK[d.getDay()]}`; if (dEl.textContent !== s) dEl.textContent = s; }
}, 1000);

// ── 觸控 ─────────────────────────────────────────────────────
function act(action, extra = {}) {
  if (DEMO) return;
  if (CLOUD) { JOBS.onAction?.(action, extra); return; }
  fetch(`/api/action?t=${encodeURIComponent(TOKEN)}`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action, ...extra }) }).catch(() => {});
}
document.addEventListener('click', (e) => {
  if (JOBS.busy() || e.target.closest('.noact')) return;     // 雲端版的設定頁、對話框、音樂卡
  const el = e.target.closest('[data-act]');
  if (el) {
    const [a, target] = el.dataset.act.split(':');
    act(a, target ? { target } : {});
    return;
  }
  // 點互動畫面空白處：在聆聽／跟續對話時是「說話」，在結果畫面是「關閉」
  if (e.target.closest('.orb')) act('talk');
  else if (S.overlay && !['confirm', 'error', 'ring', 'progress'].includes(S.overlay.kind)) act('dismiss');
});
document.addEventListener('keydown', (e) => {
  if (JOBS.busy() || e.target.closest?.('input, textarea, select, button, [contenteditable], .noact')) return;
  if (e.code === 'Space') { act('talk'); e.preventDefault(); }
  if (e.code === 'Escape') act('dismiss');
});

// ── 連線 ─────────────────────────────────────────────────────
function connect() {
  const es = new EventSource(`/events?t=${encodeURIComponent(TOKEN)}`);
  let lost = null;
  es.addEventListener('state', (e) => { S = JSON.parse(e.data); render(); });
  es.addEventListener('level', (e) => document.documentElement.style.setProperty('--lv', e.data));
  es.addEventListener('bye', () => {             // 小賈維斯結束了：關掉這個視窗
    es.close();
    window.close();
    $('#conn').textContent = '小賈維斯已結束，可以關閉這個視窗。';
    $('#conn').classList.add('show');
  });
  es.onopen = () => { clearTimeout(lost); $('#conn').classList.remove('show'); };
  es.onerror = () => { lost = setTimeout(() => $('#conn').classList.add('show'), 2000); };
}

// ── 示範畫面（對照設計稿；不連後端） ─────────────────────────
const DEMOS = {
  'ui-01': { page: 'home' },
  'ui-02': { page: 'standby', weather: { temp: 26, text: '晴時多雲', icon: 'partly' } },
  'ui-03': { page: 'home', overlay: { kind: 'listening', text: '幫我打開客廳冷氣' } },
  'ui-04': { page: 'home', overlay: { kind: 'thinking', text: '幫我打開客廳冷氣' } },
  'ui-05': { page: 'home', overlay: { kind: 'answer', text: '好的，沒問題！' } },
  'ui-06': { page: 'home', overlay: { kind: 'info', text: '明天天氣不錯，適合外出。',
    card: { place: '高雄・明日天氣', temp: 26, cond: '晴時多雲', icon: 'partly', rain: 10, wind: 12, humidity: 68 } } },
  'ui-07': { page: 'home', overlay: { kind: 'done', title: '鬧鐘已設定', value: '07:00', sub: '明天早上', icon: 'alarm' } },
  'ui-08': { page: 'home', overlay: { kind: 'device', result: '設定完成',
    card: { kind: 'ac', title: '客廳冷氣', title2: '客廳冷氣已設定', value: '26°C', mode: '冷房模式', fan: '自動風量', art: 'ac' } } },
  'ui-09': { page: 'home', overlay: { kind: 'confirm', question: '確定要關閉所有家電嗎？', art: 'homePower' } },
  'ui-10': { page: 'home', overlay: { kind: 'error', title: '冷氣暫時無法連線', sub: '要再試一次嗎？', art: 'acOffline' } },
  'ui-11': { page: 'home', overlay: { kind: 'followup' } },
  'ui-12a': { page: 'home', overlay: { kind: 'task', text: '正在整理會議紀錄', icon: 'doc' } },
  'ui-12b': { page: 'home', overlay: { kind: 'progress', title: '正在製作研究報告', percent: 72, text: '正在撰寫報告內容' } },
  'ui-13': { page: 'monitor', overlay: { kind: 'device', result: '設定完成',
    card: { kind: 'ac', title: '客廳冷氣', title2: '客廳冷氣已設定', value: '26°C', art: 'ac' } } },
  'drive': { page: 'drive' }, 'docs': { page: 'docs' }, 'butler': { page: 'butler' }, 'monitor': { page: 'monitor' },
  'ring': { page: 'home', overlay: { kind: 'ring', title: '鬧鐘時間到', value: '07:00', sub: '起床' } },
};
if (DEMO) {
  const base = { status: { online: true, battery: 85 }, weather: { temp: 26, text: '晴時多雲', icon: 'partly' } };
  S = { ...base, overlay: null, ...(DEMOS[DEMO] || DEMOS['ui-01']) };
  if (DEMO === 'state' && P.get('s')) S = { ...base, ...JSON.parse(P.get('s')) };   // 直接顯示一份記錄下來的狀態
  if (P.get('still') !== '0') document.body.classList.add('still');
  render();
} else {
  render();
  if (!CLOUD) connect();
}
