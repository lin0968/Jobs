// 小賈維斯雲端版：WebSocket 連線、麥克風／喇叭／相機、YouTube 音樂、剪貼簿、通知、提示訊息。
// 畫面（JOBS 畫布）仍由 app.js 繪製：這裡用 JOBS.setState()/setLevel() 餵狀態，觸控動作從 JOBS.onAction 接過來。
// 設定頁在 panel.js，透過 window.Cloud 這個物件和這裡溝通。通訊協定見 cloud/PROTOCOL.md。
(() => {
  'use strict';
  const JOBS = window.JOBS;
  const CA = window.CloudAudio;
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const store = {
    get(k, d = null) { try { const v = localStorage.getItem(k); return v == null ? d : v; } catch (e) { return d; } },
    set(k, v) { try { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, String(v)); } catch (e) { /* 無痕模式等 */ } },
  };

  // ── 小型事件中心（panel.js 訂閱） ───────────────────────────
  const handlers = {};
  const on = (ev, fn) => { (handlers[ev] ||= []).push(fn); };
  const emit = (ev, ...args) => { for (const fn of handlers[ev] || []) { try { fn(...args); } catch (e) { console.error(e); } } };

  // ── 介面元件（放在畫布外，以真實像素顯示；.noact 讓 app.js 不把點擊當成畫布動作） ──
  document.body.insertAdjacentHTML('beforeend', `
    <div id="cl-toasts" class="noact" aria-live="polite"></div>
    <div id="cl-micbar" class="noact" hidden><span class="cl-micbar-ic"></span><span class="cl-micbar-txt"></span><button class="cl-btn small primary"></button></div>
    <div id="cl-music" class="noact" hidden>
      <div class="cl-music-player"><div id="cl-yt"></div></div>
      <div class="cl-music-info"><div class="cl-music-title"></div><div class="cl-music-state"></div></div>
      <div class="cl-music-btns"><button class="cl-icbtn" data-m="toggle" title="暫停／繼續" aria-label="暫停或繼續"></button>
        <button class="cl-icbtn" data-m="stop" title="停止" aria-label="停止"></button></div>
    </div>
    <video id="cl-video" muted playsinline autoplay aria-hidden="true"></video>
    <canvas id="cl-canvas" hidden></canvas>`);
  const $ = (s) => document.querySelector(s);
  const SVG = {
    mic: '<svg viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3" fill="currentColor"/><path d="M6 11a6 6 0 0 0 12 0M12 17v4M8.5 21h7" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
    micOff: '<svg viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3" fill="currentColor" opacity=".45"/><path d="M6 11a6 6 0 0 0 12 0M12 17v4M8.5 21h7" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" opacity=".45"/><path d="M4 4l16 16" stroke="#d65a5a" stroke-width="2.4" stroke-linecap="round"/></svg>',
    play: '<svg viewBox="0 0 24 24"><path d="M8 5v14l11-7z" fill="currentColor"/></svg>',
    pause: '<svg viewBox="0 0 24 24"><rect x="6" y="5" width="4" height="14" rx="1" fill="currentColor"/><rect x="14" y="5" width="4" height="14" rx="1" fill="currentColor"/></svg>',
    stop: '<svg viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor"/></svg>',
  };

  // ── 圖層（設定頁、對話框）：有圖層開著時畫布不處理點擊與快捷鍵；Esc 關最上層 ──
  const layers = [];
  JOBS.busy = () => layers.length > 0;
  function pushLayer(layer, bottom = false) { if (!layers.includes(layer)) { if (bottom) layers.unshift(layer); else layers.push(layer); } }
  function popLayer(layer) { const i = layers.indexOf(layer); if (i >= 0) layers.splice(i, 1); }
  addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && layers.length) {
      const top = layers[layers.length - 1];
      if (top.close && top.escClose !== false) { e.preventDefault(); top.close(); }
    }
  });

  // 通用對話框：Cloud.modal({ title, html, cls, buttons: [{label, cls, value}], onClose }) → { el, close, done(Promise) }
  function modal({ title = '', html = '', cls = '', buttons = [], escClose = true, onOpen } = {}) {
    const wrap = document.createElement('div');
    wrap.className = 'cl-cover cl-dim noact';
    wrap.innerHTML = `<div class="cl-dialog ${cls}" role="dialog" aria-modal="true">
      ${title ? `<div class="cl-dialog-title">${esc(title)}</div>` : ''}
      <div class="cl-dialog-body">${html}</div>
      ${buttons.length ? `<div class="cl-dialog-btns">${buttons.map((b, i) => `<button class="cl-btn ${b.cls || ''}" data-i="${i}">${esc(b.label)}</button>`).join('')}</div>` : ''}
    </div>`;
    document.body.appendChild(wrap);
    let resolve;
    const done = new Promise((r) => { resolve = r; });
    const layer = {
      el: wrap, escClose,
      close(value = null) {
        if (!wrap.isConnected) return;
        wrap.remove(); popLayer(layer); resolve(value);
      },
    };
    wrap.querySelector('.cl-dialog-btns')?.addEventListener('click', (e) => {
      const b = e.target.closest('button[data-i]');
      if (!b) return;
      const spec = buttons[+b.dataset.i];
      if (spec.onClick && spec.onClick(layer) === false) return;   // 回傳 false：不關閉
      layer.close(spec.value);
    });
    pushLayer(layer);
    onOpen && onOpen(layer);
    setTimeout(() => (wrap.querySelector('[autofocus]') || wrap.querySelector('.cl-dialog-btns .primary'))?.focus(), 30);
    layer.done = done;
    return layer;
  }
  function confirmBox(text, { ok = '確定', danger = false, title = '請確認' } = {}) {
    return modal({ title, html: `<p>${esc(text)}</p>`,
      buttons: [{ label: '取消', value: false }, { label: ok, cls: danger ? 'danger' : 'primary', value: true }] }).done.then((v) => v === true);
  }

  // ── 提示訊息 ────────────────────────────────────────────────
  function toast(text, ms = 4000, action) {
    if (!text) return;
    const box = $('#cl-toasts');
    const el = document.createElement('div');
    el.className = 'cl-toast';
    el.innerHTML = `<span>${esc(text)}</span>`;
    if (action) {
      const b = document.createElement('button');
      b.className = 'cl-btn small primary';
      b.textContent = action.label;
      b.onclick = () => { el.remove(); action.onClick(); };
      el.appendChild(b);
      const x = document.createElement('button');
      x.className = 'cl-btn small';
      x.textContent = action.dismiss || '不用了';
      x.onclick = () => { el.remove(); action.onDismiss && action.onDismiss(); };
      el.appendChild(x);
    }
    box.appendChild(el);
    while (box.children.length > 3) box.firstElementChild.remove();
    setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 300); }, Math.max(1500, +ms || 4000));
  }

  // ── HTTP ────────────────────────────────────────────────────
  async function api(path, opts = {}) {
    const init = { credentials: 'same-origin', ...opts };
    if (opts.json !== undefined) {
      init.method = init.method || 'POST';
      init.headers = { 'Content-Type': 'application/json', ...(opts.headers || {}) };
      init.body = JSON.stringify(opts.json);
      delete init.json;
    }
    const r = await fetch(path, init);
    if (r.status === 401) { location.href = '/login.html'; throw new Error('未登入'); }
    return r;
  }
  let snap = null;                         // 設定頁資料快照（GET/POST /api/panel、WebSocket panel）
  function setSnap(data) {
    if (!data || typeof data !== 'object') return;
    snap = data;
    emit('panel', snap);
  }
  async function fetchPanel() {
    try { const r = await api('/api/panel'); if (r.ok) setSnap(await r.json()); } catch (e) { /* 離線 */ }
    return snap;
  }
  async function panelOp(op, args = {}) {
    try {
      const r = await api('/api/panel', { json: { op, ...args } });
      let data = null;
      try { data = await r.json(); } catch (e) { /* 非 JSON */ }
      if (data && data.panel) setSnap(data.panel);
      if (!r.ok || !data || data.ok === false) {
        const msg = (data && data.error) || `操作失敗（${r.status}）`;
        toast(msg, 5000);
        return { ok: false, error: msg };
      }
      return { ok: true };
    } catch (e) {
      if (e.message !== '未登入') toast('無法連到伺服器，請稍後再試。', 4000);
      return { ok: false, error: String(e.message || e) };
    }
  }

  // ── WebSocket ───────────────────────────────────────────────
  let ws = null, wsOpen = false, backoff = 1000, pingTimer = 0, retryTimer = 0, connTimer = 0, fails = 0, leaving = false;
  const CAN_AUDIO = !!(window.AudioContext && window.AudioWorkletNode && navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
  function send(obj) {
    if (!wsOpen) return false;
    try { ws.send(typeof obj === 'string' || obj instanceof ArrayBuffer || ArrayBuffer.isView(obj) ? obj : JSON.stringify(obj)); return true; } catch (e) { return false; }
  }
  function connMsg(text) {
    const el = $('#conn');
    clearTimeout(connTimer);
    if (!text) { el.classList.remove('show'); return; }
    connTimer = setTimeout(() => { el.textContent = text; el.classList.add('show'); }, 1500);
  }
  function connect() {
    if (leaving || JOBS.demo) return;
    clearTimeout(retryTimer);
    const url = `${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}/ws`;
    try { ws = new WebSocket(url); } catch (e) { scheduleRetry(); return; }
    ws.binaryType = 'arraybuffer';
    const me = ws;
    ws.onopen = () => {
      if (me !== ws) return;
      wsOpen = true; backoff = 1000; fails = 0;
      connMsg('');
      send({ t: 'hello', audio: CAN_AUDIO });
      if (mic.on) send({ t: 'mic', on: true });
      if (cam.stream) send({ t: 'camera', on: true });
      lastStatus = '';
      sendStatus();
      clearInterval(pingTimer);
      pingTimer = setInterval(() => send({ t: 'ping' }), 20000);
      fetchPanel();
      emit('open');
    };
    ws.onmessage = (e) => {
      if (typeof e.data === 'string') {
        let m;
        try { m = JSON.parse(e.data); } catch (err) { return; }
        try { handle(m); } catch (err) { console.error('處理伺服器訊息失敗', m, err); }
      } else if (e.data instanceof ArrayBuffer) {
        binary(e.data);
      }
    };
    ws.onclose = (e) => {
      if (me !== ws) return;
      wsOpen = false;
      clearInterval(pingTimer);
      emit('close');
      if (e.code === 4401) { goLogin(); return; }
      if (leaving) return;
      fails++;
      connMsg('與小賈維斯的連線中斷，正在重新連線……');
      scheduleRetry();
    };
    ws.onerror = () => { /* 接著會觸發 onclose */ };
  }
  function scheduleRetry() {
    clearTimeout(retryTimer);
    const wait = backoff + Math.random() * 500;
    backoff = Math.min(backoff * 2, 30000);
    retryTimer = setTimeout(async () => {
      if (fails >= 3) {          // 連續失敗：確認是不是登入過期了
        try { const r = await fetch('/api/me', { credentials: 'same-origin' }); if (r.status === 401) { goLogin(); return; } } catch (e) { /* 伺服器沒回應：繼續重試 */ }
      }
      connect();
    }, wait);
  }
  function goLogin() {
    leaving = true;
    try { ws && ws.close(); } catch (e) { /* 已關閉 */ }
    location.href = '/login.html';
  }
  addEventListener('online', () => { if (!wsOpen && !leaving) { backoff = 1000; connect(); } sendStatus(); });
  addEventListener('offline', sendStatus);

  function handle(m) {
    switch (m.t) {
      case 'state': JOBS.setState(m.state || {}); onState(m.state || {}); break;
      case 'level': serverLvAt = performance.now(); JOBS.setLevel(clamp01(+m.v || 0)); emit('level', clamp01(+m.v || 0)); break;
      case 'owner': setOwner(!!m.audio); break;
      case 'stop_audio': audio.player && audio.player.stop(); break;
      case 'chat': emit('chat', m); break;
      case 'toast': toast(m.text, m.ms); break;
      case 'panel': setSnap(m.data); break;
      case 'open':
        if (m.what === 'settings') window.Panel && window.Panel.open();
        else if (m.what === 'report') window.Panel && window.Panel.openReport(m.url, m.title);
        break;
      case 'close': if (m.what === 'settings') window.Panel && window.Panel.close(); break;
      case 'volume': volume(m.dir); break;
      case 'need_text': needText(m.for); break;
      case 'music': music.handle(m); break;
      case 'camera':
        if (m.op === 'start') startCamera();
        else if (m.op === 'stop') stopCamera();
        else if (m.op === 'snap') snapNow();
        break;
      case 'enroll': emit('enroll', m); break;
      case 'bye': goLogin(); break;
      case 'pong': break;
      default: break;
    }
  }
  function binary(buf) {
    if (buf.byteLength < 1) return;
    const dv = new DataView(buf);
    const kind = dv.getUint8(0);
    if (kind === 0x10 && buf.byteLength >= 9) {
      const id = dv.getUint32(1, true);
      const rate = dv.getUint32(5, true) || 44100;
      const len = (buf.byteLength - 9) & ~1;
      const pcm = new Int16Array(buf.slice(9, 9 + len));      // 第 9 個位元組起：位移是奇數，先複製再轉 Int16
      playSegment(id, rate, pcm);
    }
  }

  // ── 音訊：AudioContext、播放、總音量 ─────────────────────────
  const audio = { ctx: null, master: null, player: null };
  let vol = clampVol(parseFloat(store.get('lc.volume', '1')) || 1), muted = false;
  function clampVol(v) { return Math.min(2, Math.max(0.1, v)); }
  function clamp01(v) { return v < 0 ? 0 : v > 1 ? 1 : v; }
  function ensureAudio() {
    if (audio.ctx) { if (audio.ctx.state === 'suspended') audio.ctx.resume().catch(() => {}); return audio.ctx; }
    if (!window.AudioContext) return null;
    const ctx = new AudioContext({ latencyHint: 'interactive' });
    audio.ctx = ctx;
    audio.master = ctx.createGain();
    audio.master.gain.value = muted ? 0 : vol;
    audio.master.connect(ctx.destination);
    audio.player = new CA.Player(ctx, audio.master, {
      onPlayed: (id) => send({ t: 'played', id }),
      onIdle: (last) => send({ t: 'idle', last }),
    });
    ctx.onstatechange = () => { emit('audio', ctx.state); };
    const sink = store.get('lc.speaker');
    if (sink) setSpeaker(sink, false);
    ctx.resume().catch(() => {});
    return ctx;
  }
  function playSegment(id, rate, pcm) {
    if (!audio.player) {                     // 還沒按「開始使用」：沒辦法發聲，直接回報免得伺服器等
      setTimeout(() => { send({ t: 'played', id }); send({ t: 'idle', last: id }); }, 0);
      return;
    }
    audio.player.enqueue(id, rate, pcm);
  }
  function applyVolume() {
    const g = muted ? 0 : vol;
    if (audio.master) audio.master.gain.setTargetAtTime(g, audio.ctx.currentTime, 0.02);
    music.applyVolume();
    emit('volume', { vol, muted });
  }
  function volume(dir) {
    if (dir === 'up') { vol = clampVol(vol * 1.25); muted = false; }
    else if (dir === 'down') vol = clampVol(vol * 0.8);
    else if (dir === 'mute') muted = true;
    else if (dir === 'unmute') muted = false;
    else return;
    store.set('lc.volume', vol.toFixed(3));
    applyVolume();
    toast(muted ? '已靜音' : `音量 ${Math.round(vol * 100)}%`, 1800);
  }
  async function setSpeaker(id, remember = true) {
    if (remember) store.set('lc.speaker', id || null);
    const ctx = audio.ctx;
    if (!ctx || typeof ctx.setSinkId !== 'function') return false;
    try { await ctx.setSinkId(id || ''); return true; } catch (e) {
      toast('無法切換到這個喇叭：' + (e.message || e.name), 4000);
      return false;
    }
  }

  // ── 麥克風 ──────────────────────────────────────────────────
  const mic = { on: false, stream: null, want: false, status: 'idle', error: '', level: 0 };
  // status：idle（還沒開始）、starting、on、off（使用者選只打字）、denied、nodevice、busy、insecure、error、other（別的分頁在收音）、lost
  let owner = false, serverLvAt = 0, lvSent = 0;
  const capture = new CA.Capture({
    onFrame: (buf) => {
      if (!mic.on || !wsOpen) return;
      if (ws.bufferedAmount > 4 * 1024 * 1024) return;      // 網路塞住：丟掉，不要無限累積
      send(buf);
    },
    onLevel: (rms) => {
      const db = 20 * Math.log10(rms + 1e-9);
      const lv = clamp01((db + 55) / 45);                     // -55 dB → 0，-10 dB → 1
      mic.level = lv;
      emit('miclevel', lv);
      const now = performance.now();
      if (now - serverLvAt > 400 && now - lvSent > 45) {      // 伺服器沒送 level 時用自己算的
        lvSent = now;
        const k = JOBS.state && JOBS.state.overlay && JOBS.state.overlay.kind;
        JOBS.setLevel(k === 'listening' || k === 'followup' ? lv.toFixed(3) : 0);
      }
    },
  });
  function micError(e) {
    const n = e && e.name;
    if (n === 'NotAllowedError' || n === 'SecurityError') return ['denied', '瀏覽器沒有允許使用麥克風。請點網址列左邊的鎖頭圖示，把「麥克風」改成允許，然後重新整理這一頁。'];
    if (n === 'NotFoundError' || n === 'OverconstrainedError') return ['nodevice', '找不到麥克風。請接上麥克風，或到「設定 → 裝置」選擇其他麥克風。'];
    if (n === 'NotReadableError' || n === 'AbortError') return ['busy', '麥克風正被其他程式使用，或系統暫時無法開啟。請關掉其他使用麥克風的程式再試一次。'];
    return ['error', '無法開啟麥克風：' + ((e && (e.message || e.name)) || '未知的錯誤')];
  }
  async function startMic() {
    if (!window.isSecureContext || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setMicStatus('insecure', '這個網址不是 HTTPS，瀏覽器不允許使用麥克風。你仍然可以在設定頁的「對話紀錄」打字。');
      return false;
    }
    const ctx = ensureAudio();
    if (!ctx) { setMicStatus('error', '這個瀏覽器不支援網頁音訊，請改用新版的 Chrome、Edge 或 Safari。'); return false; }
    mic.want = true;
    setMicStatus('starting');
    const base = { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 };
    const id = store.get('lc.mic');
    let stream;
    try {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: id ? { ...base, deviceId: { exact: id } } : base });
      } catch (e) {
        if (!id || !['OverconstrainedError', 'NotFoundError'].includes(e.name)) throw e;
        store.set('lc.mic', null);                             // 記住的麥克風不在了：改用預設
        stream = await navigator.mediaDevices.getUserMedia({ audio: base });
      }
      if (ctx.state !== 'running') await ctx.resume().catch(() => {});
      await capture.start(ctx, stream);
    } catch (e) {
      if (stream) stream.getTracks().forEach((t) => t.stop());
      const [st, msg] = micError(e);
      console.warn('麥克風開啟失敗', e);
      setMicStatus(st, msg);
      return false;
    }
    if (mic.stream) mic.stream.getTracks().forEach((t) => t.stop());
    mic.stream = stream;
    mic.on = true;
    const track = stream.getAudioTracks()[0];
    if (track) track.onended = () => { if (mic.stream === stream) { stopMic(true); setMicStatus('lost', '麥克風中斷了（可能被拔掉）。'); } };
    setMicStatus('on');
    send({ t: 'mic', on: true });
    emit('devices');
    return true;
  }
  function stopMic(report = true) {
    capture.stop();
    if (mic.stream) mic.stream.getTracks().forEach((t) => t.stop());
    mic.stream = null;
    const was = mic.on;
    mic.on = false;
    JOBS.setLevel(0);
    if (report && was) send({ t: 'mic', on: false });
  }
  async function restartMic() { if (mic.on) { stopMic(false); await startMic(); } }
  function setMicStatus(status, error = '') {
    mic.status = status;
    mic.error = error;
    updateMicBar();
    emit('mic', mic);
  }
  function setOwner(v) {
    owner = v;
    if (!v) {
      // 別的分頁變成音訊分頁：這裡停止收音與播放（音樂也停）
      const had = mic.on;
      stopMic(false);
      audio.player && audio.player.stop();
      if (cam.stream) stopCamera();
      music.stop(false);
      if (had || mic.want) setMicStatus('other');
    } else if (mic.status === 'other') {
      setMicStatus(mic.on ? 'on' : 'idle');
    }
    emit('owner', v);
  }
  // 底部的麥克風提示條
  function updateMicBar() {
    const bar = $('#cl-micbar');
    const show = { off: ['麥克風沒有開啟', '開啟麥克風'], denied: ['麥克風權限被拒絕', '再試一次'],
      nodevice: ['找不到麥克風', '再試一次'], busy: ['麥克風無法使用', '再試一次'], error: ['麥克風無法使用', '再試一次'],
      lost: ['麥克風中斷了', '重新開啟'], other: ['另一個分頁正在收音', '改用這個分頁'], insecure: ['需要 HTTPS 才能收音', ''] }[mic.status];
    const ov = JOBS.state && JOBS.state.overlay;
    const hide = !show || !!startCover || !!(ov && ['confirm', 'error', 'ring'].includes(ov.kind));   // 不要擋住畫面上的按鈕
    bar.hidden = hide;
    document.body.classList.toggle('cl-has-micbar', !hide);
    if (hide) return;
    bar.querySelector('.cl-micbar-ic').innerHTML = SVG.micOff;
    bar.querySelector('.cl-micbar-txt').textContent = show[0];
    const b = bar.querySelector('button');
    b.textContent = show[1];
    b.hidden = !show[1];
    bar.title = mic.error || '';
  }
  $('#cl-micbar button').addEventListener('click', async () => {
    const ok = await startMic();
    if (!ok && mic.error) toast(mic.error, 7000);
  });

  // ── 「開始使用」：瀏覽器要使用者按一下才能播放聲音、詢問麥克風 ─────────
  let startCover = null;
  function showStart() {
    const el = document.createElement('div');
    el.className = 'cl-cover noact';
    el.id = 'cl-start';
    el.innerHTML = `<div class="cl-card cl-start-card">
      <div class="orb mini cl-start-orb"></div>
      <div class="cl-start-title">小賈維斯</div>
      <div class="cl-start-sub">雲端版・測試服務</div>
      <button class="cl-btn primary big" id="cl-go">開始使用</button>
      <button class="cl-link" id="cl-typeonly">先不開麥克風，只用打字</button>
      <p class="cl-fine">按下「開始使用」後，瀏覽器會詢問是否允許使用麥克風。你的聲音會傳到伺服器上辨識與處理（不在你的電腦上），這是測試中的服務，請不要說出敏感的個人資料。</p>
      <p class="cl-err" id="cl-start-err" hidden></p>
    </div>`;
    document.body.appendChild(el);
    const layer = { el, escClose: false, close() { el.remove(); popLayer(layer); startCover = null; updateMicBar(); } };
    startCover = layer;
    pushLayer(layer);
    const go = el.querySelector('#cl-go');
    const typeOnly = el.querySelector('#cl-typeonly');
    const err = el.querySelector('#cl-start-err');
    go.addEventListener('click', async () => {
      // 這些都要在使用者手勢裡立刻做
      if (snap && snap.settings && snap.settings.fullscreen) enterFullscreen();
      ensureAudio();
      go.disabled = true;
      go.textContent = '正在開啟麥克風…';
      const ok = await startMic();
      go.disabled = false;
      if (ok) { layer.close(); return; }
      go.textContent = '再試一次';
      typeOnly.textContent = '繼續使用（只打字）';
      err.textContent = mic.error;
      err.hidden = false;
    });
    typeOnly.addEventListener('click', () => {
      ensureAudio();                       // 還是解鎖播放（提示音、喇叭測試）
      if (snap && snap.settings && snap.settings.fullscreen) enterFullscreen();
      if (!mic.on && !['denied', 'nodevice', 'busy', 'error', 'insecure'].includes(mic.status)) setMicStatus('off');
      mic.want = false;
      layer.close();
    });
  }

  // ── 全螢幕 ──────────────────────────────────────────────────
  function enterFullscreen() {
    const el = document.documentElement;
    if (document.fullscreenElement || !el.requestFullscreen) return Promise.resolve(false);
    return el.requestFullscreen().then(() => true, () => false);
  }
  function exitFullscreen() {
    if (!document.fullscreenElement || !document.exitFullscreen) return Promise.resolve(false);
    return document.exitFullscreen().then(() => true, () => false);
  }
  document.addEventListener('fullscreenchange', () => emit('fullscreen', !!document.fullscreenElement));

  // ── 相機 ────────────────────────────────────────────────────
  const cam = { stream: null, timer: 0, starting: null };
  const video = $('#cl-video');
  async function startCamera() {
    if (cam.stream) { send({ t: 'camera', on: true }); return true; }
    if (cam.starting) return cam.starting;
    cam.starting = (async () => {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        toast('這個網址不是 HTTPS，瀏覽器不允許使用相機。', 5000);
        send({ t: 'camera', on: false });
        return false;
      }
      const id = store.get('lc.camera');
      const base = { width: { ideal: 1280 }, height: { ideal: 720 } };
      let stream;
      try {
        try {
          stream = await navigator.mediaDevices.getUserMedia({ video: id ? { ...base, deviceId: { exact: id } } : base });
        } catch (e) {
          if (!id || !['OverconstrainedError', 'NotFoundError'].includes(e.name)) throw e;
          store.set('lc.camera', null);
          stream = await navigator.mediaDevices.getUserMedia({ video: base });
        }
      } catch (e) {
        const n = e && e.name;
        toast(n === 'NotAllowedError' ? '瀏覽器沒有允許使用相機（網址列左邊的鎖頭圖示可以改）。'
          : n === 'NotFoundError' ? '找不到相機。' : '無法開啟相機：' + ((e && (e.message || e.name)) || ''), 6000);
        send({ t: 'camera', on: false });
        emit('camera', false);
        return false;
      }
      cam.stream = stream;
      video.srcObject = stream;
      video.play().catch(() => {});
      const track = stream.getVideoTracks()[0];
      if (track) track.onended = () => { if (cam.stream === stream) stopCamera(); };
      send({ t: 'camera', on: true });
      clearInterval(cam.timer);
      cam.timer = setInterval(snap2s, 2000);
      setTimeout(() => snapNow(), 600);
      emit('camera', true);
      emit('devices');
      return true;
    })();
    try { return await cam.starting; } finally { cam.starting = null; }
  }
  function stopCamera(report = true) {
    clearInterval(cam.timer);
    if (cam.stream) cam.stream.getTracks().forEach((t) => t.stop());
    const was = !!cam.stream;
    cam.stream = null;
    video.srcObject = null;
    if (report && was) send({ t: 'camera', on: false });
    emit('camera', false);
  }
  function snap2s() { snapNow(true); }
  let snapping = false;
  async function snapNow(periodic = false) {
    if (!cam.stream) { if (!periodic) { if (await startCamera()) setTimeout(() => snapNow(), 900); } return; }
    if (!wsOpen || snapping || video.readyState < 2 || !video.videoWidth) return;
    if (periodic && ws.bufferedAmount > 256 * 1024) return;
    snapping = true;
    try {
      const vw = video.videoWidth, vh = video.videoHeight;
      const k = Math.min(1, 768 / Math.max(vw, vh));
      const cv = $('#cl-canvas');
      cv.width = Math.round(vw * k);
      cv.height = Math.round(vh * k);
      cv.getContext('2d').drawImage(video, 0, 0, cv.width, cv.height);
      const blob = await new Promise((res) => cv.toBlob(res, 'image/jpeg', 0.85));
      if (!blob || !cam.stream) return;                         // 擷取途中相機被關掉：不送
      const jpg = new Uint8Array(await blob.arrayBuffer());
      const out = new Uint8Array(jpg.length + 1);
      out[0] = 0x02;
      out.set(jpg, 1);
      send(out.buffer);
    } catch (e) { console.warn('擷取相機畫面失敗', e); } finally { snapping = false; }
  }

  // ── 音樂：YouTube 內嵌播放器（必須看得到，所以畫面角落會有一張小卡） ─────
  const music = {
    player: null, ready: false, api: null, cands: [], idx: 0, title: '', state: '', lastSent: '', wantPlay: false, kick: 0,
    card: $('#cl-music'),
    loadApi() {
      if (window.YT && window.YT.Player) return Promise.resolve();
      if (!this.api) {
        this.api = new Promise((resolve, reject) => {
          const prev = window.onYouTubeIframeAPIReady;
          window.onYouTubeIframeAPIReady = () => { try { prev && prev(); } finally { resolve(); } };
          const s = document.createElement('script');
          s.src = 'https://www.youtube.com/iframe_api';
          s.async = true;
          s.onerror = () => { this.api = null; reject(new Error('無法載入 YouTube')); };
          document.head.appendChild(s);
          setTimeout(() => reject(new Error('載入 YouTube 逾時')), 15000);
        });
      }
      return this.api;
    },
    report(state, extra = {}) {
      if (state === this.lastSent && !extra.code) return;
      this.lastSent = state;
      send({ t: 'music', state, ...extra });
    },
    show(stateText) {
      this.card.hidden = false;
      this.card.querySelector('.cl-music-title').textContent = this.title || '音樂';
      if (stateText != null) this.card.querySelector('.cl-music-state').textContent = stateText;
      this.card.querySelector('[data-m="toggle"]').innerHTML = this.state === 'playing' ? SVG.pause : SVG.play;
      this.card.querySelector('[data-m="stop"]').innerHTML = SVG.stop;
    },
    hide() { this.card.hidden = true; },
    async handle(m) {
      if (m.op === 'play') return this.play(m.title, m.candidates);
      if (!this.player || !this.ready) return;
      if (m.op === 'pause') this.player.pauseVideo();
      else if (m.op === 'resume') { this.show(); this.player.playVideo(); }
      else if (m.op === 'stop') this.stop(false);
    },
    async play(title, cands) {
      this.title = title || '';
      this.cands = (Array.isArray(cands) ? cands : []).filter(Boolean);
      this.idx = 0;
      this.state = '';
      this.lastSent = '';
      if (!this.cands.length) { this.report('error', { code: 0 }); return; }
      this.show('載入中…');
      try { await this.loadApi(); } catch (e) {
        this.hide();
        toast('無法載入 YouTube 播放器，沒辦法播放音樂。', 5000);
        this.report('error', { code: -1 });
        return;
      }
      this.load();
    },
    load() {
      const id = this.cands[this.idx];
      this.wantPlay = true;
      this.show('載入中…');
      if (!this.player) {
        this.player = new YT.Player('cl-yt', {
          width: 200, height: 200, videoId: id,
          playerVars: { autoplay: 1, playsinline: 1, rel: 0, modestbranding: 1, controls: 0, disablekb: 1, fs: 0, iv_load_policy: 3 },
          events: {
            onReady: () => { this.ready = true; this.applyVolume(); if (this.wantPlay) this.player.playVideo(); },
            onStateChange: (e) => this.onState(e.data),
            onError: (e) => this.onError(e.data),
          },
        });
      } else if (this.ready) {
        this.applyVolume();
        this.player.loadVideoById(id);
      }
      clearTimeout(this.kick);
      this.kick = setTimeout(() => {      // 瀏覽器擋自動播放時：請使用者點一下
        if (this.wantPlay && this.state !== 'playing' && !this.card.hidden) this.show('點 ▶ 開始播放');
      }, 5000);
    },
    onState(s) {
      const PS = window.YT.PlayerState;
      if (s === PS.PLAYING) { this.state = 'playing'; this.show('播放中'); this.report('playing'); }
      else if (s === PS.PAUSED) { this.state = 'paused'; this.show('已暫停'); this.report('paused'); }
      else if (s === PS.ENDED) { this.state = 'ended'; this.wantPlay = false; this.hide(); this.report('ended'); }
      else if (s === PS.BUFFERING) this.show('緩衝中…');
    },
    onError(code) {
      // 101／150：影片不允許嵌入；100：影片不存在；其他錯誤也換下一個候選試試
      if (this.idx + 1 < this.cands.length) { this.idx++; this.load(); return; }
      this.wantPlay = false;
      this.state = 'error';
      this.hide();
      toast('這首歌沒辦法在網頁裡播放。', 4000);
      this.report('error', { code: +code || 0 });
    },
    stop(report) {
      clearTimeout(this.kick);
      this.wantPlay = false;
      if (this.player && this.ready) { try { this.player.stopVideo(); } catch (e) { /* 播放器已移除 */ } }
      const was = this.state === 'playing' || this.state === 'paused';
      this.state = '';
      this.hide();
      if (report && was) this.report('ended');
    },
    applyVolume() {
      if (!this.player || !this.ready) return;
      try {
        if (muted) this.player.mute();
        else { this.player.unMute(); this.player.setVolume(Math.round(Math.min(100, 70 * vol))); }
      } catch (e) { /* 播放器還沒好 */ }
    },
  };
  music.card.addEventListener('click', (e) => {
    const b = e.target.closest('[data-m]');
    if (!b || !music.player || !music.ready) return;
    if (b.dataset.m === 'toggle') { if (music.state === 'playing') music.player.pauseVideo(); else music.player.playVideo(); }
    else if (b.dataset.m === 'stop') music.stop(true);
  });

  // ── 需要會議內容：先讀剪貼簿，不行就請使用者貼上 ─────────────────
  let pasteLayer = null;
  const MAX_TEXT = 20000;                  // 伺服器只收前 20000 字
  async function needText(what) {
    let text = '';
    try {
      if (navigator.clipboard && navigator.clipboard.readText && document.hasFocus()) {
        text = await Promise.race([navigator.clipboard.readText(), new Promise((_, rej) => setTimeout(() => rej(new Error('timeout')), 8000))]);
      }
    } catch (e) { text = ''; }
    if (text && text.trim().length >= 30) {
      send({ t: 'clipboard', text: text.slice(0, MAX_TEXT) });
      toast(`已讀取剪貼簿內容（${text.length} 字）`, 3000);
      return;
    }
    if (pasteLayer) pasteLayer.close('__replace');
    const title = what === 'minutes' ? '貼上會議內容' : '貼上文字';
    const layer = modal({
      title, cls: 'cl-paste',
      html: `<p class="cl-fine">${what === 'minutes' ? '把會議的逐字稿或筆記貼在下面，小賈維斯會幫你整理成會議紀錄。' : '把要給小賈維斯的文字貼在下面。'}也可以上傳 .txt 檔。</p>
        <textarea class="cl-input" rows="10" placeholder="在這裡貼上（Ctrl+V）" autofocus></textarea>
        <div class="cl-paste-row"><label class="cl-btn small cl-file">上傳 .txt<input type="file" accept=".txt,.md,text/plain" hidden></label><span class="cl-count">0 字</span></div>`,
      buttons: [{ label: '取消', value: '' }, { label: '送出', cls: 'primary', onClick: (l) => {
        const v = l.el.querySelector('textarea').value;
        if (!v.trim()) { toast('還沒有內容。', 2000); return false; }
        l.close(v);
        return false;
      } }],
      onOpen: (l) => {
        const ta = l.el.querySelector('textarea');
        const count = l.el.querySelector('.cl-count');
        if (text) ta.value = text;
        const upd = () => { count.textContent = `${ta.value.length} 字`; };
        ta.addEventListener('input', upd);
        upd();
        l.el.querySelector('input[type=file]').addEventListener('change', async (e) => {
          const f = e.target.files && e.target.files[0];
          if (!f) return;
          if (f.size > 5 * 1024 * 1024) { toast('檔案太大（上限 5 MB）。', 3000); return; }
          try { ta.value = await f.text(); upd(); } catch (err) { toast('讀不到這個檔案。', 3000); }
        });
      },
    });
    pasteLayer = layer;
    const v = await layer.done;
    if (pasteLayer === layer) pasteLayer = null;
    if (v === '__replace') return;
    let out = typeof v === 'string' ? v : '';
    if (out.length > MAX_TEXT) { out = out.slice(0, MAX_TEXT); toast(`內容太長，只送出前 ${MAX_TEXT} 字。`, 4000); }
    send({ t: 'clipboard', text: out });
  }

  // ── 畫面狀態：通知（分頁在背景時鬧鐘、提醒）、在適當時機詢問通知權限 ──────
  let lastAlertKey = '';
  function onState(st) {
    const o = st.overlay;
    updateMicBar();
    const alert = o && (o.kind === 'ring' || (o.kind === 'done' && o.icon === 'bell'));
    if (alert) {
      const key = [o.kind, o.title, o.value, o.sub].join('|');
      if (key !== lastAlertKey) {
        lastAlertKey = key;
        if (document.hidden && 'Notification' in window && Notification.permission === 'granted') {
          try {
            const n = new Notification(o.title || (o.kind === 'ring' ? '鬧鐘時間到' : '提醒'), {
              body: [o.value, o.sub].filter(Boolean).join('・'), tag: 'lc-alert', renotify: true, requireInteraction: o.kind === 'ring',
            });
            n.onclick = () => { window.focus(); n.close(); };
          } catch (e) { /* 部分手機瀏覽器只能從 Service Worker 發通知 */ }
        }
      }
    } else {
      lastAlertKey = '';
    }
    // 剛設好鬧鐘／提醒（或第一次響）時，順便問要不要開背景通知
    if (o && (o.kind === 'ring' || (o.kind === 'done' && (o.icon === 'alarm' || o.icon === 'bell')))) askNotify();
  }
  let askedNotify = false;
  function askNotify() {
    if (askedNotify || !('Notification' in window) || Notification.permission !== 'default') return;
    if (store.get('lc.notifyAsked')) return;
    askedNotify = true;
    toast('鬧鐘或提醒響的時候，如果這個分頁不在前面，要用系統通知提醒你嗎？', 15000, {
      label: '允許通知', onClick: () => { store.set('lc.notifyAsked', '1'); requestNotify(); },
      dismiss: '不用了', onDismiss: () => store.set('lc.notifyAsked', '1'),
    });
  }
  async function requestNotify() {
    if (!('Notification' in window)) { toast('這個瀏覽器不支援系統通知。', 3000); return 'unsupported'; }
    let p = Notification.permission;
    try { p = await Notification.requestPermission(); } catch (e) { /* 舊版 Safari 用回呼 */ }
    toast(p === 'granted' ? '已開啟系統通知。' : '沒有開啟系統通知（可以在網址列左邊的鎖頭圖示修改）。', 4000);
    emit('devices');
    return p;
  }

  // ── 裝置狀態（網路、電池） ───────────────────────────────────
  let battery = null, lastStatus = '';
  function sendStatus() {
    const st = { t: 'status', online: navigator.onLine !== false,
      battery: battery ? Math.round(battery.level * 100) : null, charging: battery ? !!battery.charging : false };
    const s = JSON.stringify(st);
    if (s === lastStatus) return;
    if (send(st)) lastStatus = s;
  }
  if (navigator.getBattery) {
    navigator.getBattery().then((b) => {
      battery = b;
      b.addEventListener('levelchange', sendStatus);
      b.addEventListener('chargingchange', sendStatus);
      sendStatus();
    }).catch(() => {});
  }

  // ── 觸控動作（app.js 的 act()） ───────────────────────────────
  JOBS.onAction = (action, extra = {}) => {
    if (action === 'settings') window.Panel && window.Panel.open();   // 先在本機開，伺服器之後送的 open 不會重複開
    if (!send({ t: 'action', action, ...extra }) && action !== 'settings') toast('還沒連上伺服器。', 2000);
  };

  // ── 裝置清單 ────────────────────────────────────────────────
  async function listDevices() {
    try { return await navigator.mediaDevices.enumerateDevices(); } catch (e) { return []; }
  }
  if (navigator.mediaDevices && navigator.mediaDevices.addEventListener) navigator.mediaDevices.addEventListener('devicechange', () => emit('devices'));
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && audio.ctx && audio.ctx.state === 'suspended') audio.ctx.resume().catch(() => {});
    if (!document.hidden && !wsOpen && !leaving) { backoff = 1000; connect(); }
  });

  // ── 給 panel.js 用的介面 ─────────────────────────────────────
  window.Cloud = {
    on, emit, send, api, toast, modal, confirm: confirmBox, esc, store,
    pushLayer, popLayer,
    get snap() { return snap; },
    fetchPanel, op: panelOp,
    get connected() { return wsOpen; },
    get owner() { return owner; },
    mic, startMic, restartMic,
    micOff() { mic.want = false; stopMic(true); setMicStatus('off'); },
    get audioCtx() { return audio.ctx; },
    ensureAudio, setSpeaker, get volumeState() { return { vol, muted }; }, setVolume: volume,
    get camera() { return !!cam.stream; }, cameraStream: () => cam.stream, startCamera, stopCamera,
    listDevices, enterFullscreen, exitFullscreen, requestNotify,
    async logout() {
      leaving = true;
      try { await fetch('/api/logout', { method: 'POST', credentials: 'same-origin' }); } catch (e) { /* 照樣回登入頁 */ }
      goLogin();
    },
  };

  // ── 開始 ────────────────────────────────────────────────────
  if (!JOBS.demo) {
    showStart();
    connect();
  }
})();
