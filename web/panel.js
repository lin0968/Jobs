// 雲端版設定頁：對話紀錄、設定、使用者（聲紋）、記憶、裝置、報告。
// 所有修改都 POST /api/panel，再用回傳的快照重畫；伺服器推來的 panel 也照樣套用。window.Panel = { open, close, toggle, openReport }
(() => {
  'use strict';
  const C = window.Cloud;
  if (!C) return;
  const esc = C.esc;
  const TABS = [['chat', '對話紀錄'], ['settings', '設定'], ['users', '使用者'], ['memory', '記憶'], ['devices', '裝置'], ['reports', '報告']];
  const COARSE = matchMedia('(pointer: coarse)').matches;
  let isOpen = false;
  let tab = C.store.get('lc.panelTab', 'chat');
  if (!TABS.some(([k]) => k === tab)) tab = 'chat';
  let slot = 0;

  const root = document.createElement('div');
  root.id = 'cl-panel';
  root.className = 'noact';
  root.hidden = true;
  root.innerHTML = `<div class="pn-wrap">
  <header class="pn-head">
    <div class="pn-title">設定</div>
    <div class="pn-status" id="pn-status"></div>
    <button class="pn-close" id="pn-close" title="關閉（Esc）" aria-label="關閉設定"><svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/></svg></button>
  </header>
  <nav class="pn-tabs" role="tablist">${TABS.map(([k, n]) => `<button role="tab" data-tab="${k}">${n}</button>`).join('')}</nav>
  <main class="pn-body" id="pn-body">

  <section class="pn-sec pn-chat" data-sec="chat">
    <div class="pn-chatbar"><span class="pn-note">說的話和打的字都會出現在這裡。</span><button class="cl-btn small" id="ch-new">新對話</button></div>
    <div class="pn-msgs" id="ch-list"></div>
    <form class="pn-send" id="ch-form" autocomplete="off">
      <textarea class="cl-input" id="ch-text" rows="1" maxlength="2000" placeholder="輸入文字，按 Enter 送出" title="Enter 送出，Shift+Enter 換行"></textarea>
      <button class="cl-btn primary" type="submit">送出</button>
    </form>
  </section>

  <section class="pn-sec" data-sec="settings">
    <div class="pn-card">
      <h3>系統提示詞</h3>
      <p class="pn-note">告訴小賈維斯要用什麼語氣、扮演什麼角色。</p>
      <textarea class="cl-input" id="st-prompt" rows="6" data-dirtyable="1"></textarea>
      <div class="pn-actions"><span class="pn-note grow" id="st-prompt-note"></span>
        <button class="cl-btn" id="st-prompt-reset">恢復預設</button><button class="cl-btn primary" id="st-prompt-apply">套用</button></div>
    </div>
    <div class="pn-card">
      <h3>語音</h3>
      <label class="pn-row"><span class="pn-lab">朗讀回覆<small>用語音念出小賈維斯的回答</small></span><input type="checkbox" class="pn-switch" data-key="speak"></label>
      <div class="pn-row"><span class="pn-lab">語速</span><input type="range" min="0.7" max="1.5" step="0.05" data-key="speed"><output data-for="speed"></output></div>
      <label class="pn-row"><span class="pn-lab">喚醒詞<small>開啟後說出喚醒詞就會開始聽指令</small></span><input type="checkbox" class="pn-switch" data-key="wake"></label>
      <div class="pn-row"><span class="pn-lab">喚醒靈敏度<small>越高越容易叫醒，也越容易誤觸</small></span><input type="range" min="1" max="5" step="1" data-key="wake_sensitivity"><output data-for="wake_sensitivity"></output></div>
      <div class="pn-row"><span class="pn-lab">聲紋嚴格度<small>越高越不容易被別人的聲音叫醒</small></span><input type="range" min="0.3" max="0.8" step="0.05" data-key="voice_threshold"><output data-for="voice_threshold"></output></div>
    </div>
    <div class="pn-card">
      <h3>一般</h3>
      <div class="pn-row"><span class="pn-lab">城市<small>查天氣時預設的地點</small></span><input class="cl-input short" data-key="city" data-kind="text" maxlength="20"></div>
      <div class="pn-row"><span class="pn-lab">待機秒數<small>多久沒有互動就回到待機畫面（10～3600）</small></span><input class="cl-input num" type="number" inputmode="numeric" min="10" max="3600" step="1" data-key="standby_after" data-kind="int"></div>
      <div class="pn-row"><span class="pn-lab">喚醒後免喚醒時間<small>叫醒或回答完後，這段時間內不用再叫名字就能接著說；時間到要重新呼喚</small></span><input type="range" min="10" max="300" step="5" data-key="conversation_seconds"><output data-for="conversation_seconds"></output></div>
      <label class="pn-row"><span class="pn-lab">模擬裝置離線<small>測試「裝置無法連線」的畫面</small></span><input type="checkbox" class="pn-switch" data-key="sim_offline"></label>
      <label class="pn-row"><span class="pn-lab">全螢幕<small>網頁佔滿整個螢幕（按 Esc 離開）</small></span><input type="checkbox" class="pn-switch" data-key="fullscreen"></label>
    </div>
    <div class="pn-card">
      <h3>音樂與影片</h3>
      <p class="pn-note">說「播放周杰倫的晴天」「我想看五月天的 MV」就會播放；說「關閉影片」或按播放卡片右上角的 × 關掉。找不到或不能播放時會自動改用其他平台。</p>
      <div class="pn-row"><span class="pn-lab">優先的影音平台<small>自動：在中國大陸用優酷，其他地方用 YouTube</small></span>
        <select class="cl-input" data-key="video_platform"><option value="auto">自動</option><option value="youtube">YouTube</option><option value="bilibili">Bilibili（嗶哩嗶哩）</option><option value="youku">優酷</option></select></div>
      <div class="pn-row"><span class="pn-lab">播放方式<small>只有聲音：切換 App、鎖定螢幕也會繼續播，鎖定畫面有控制鍵。自動：手機、平板只有聲音，電腦看影片</small></span>
        <select class="cl-input" data-key="play_mode"><option value="auto">自動</option><option value="video">看影片</option><option value="audio">只有聲音</option></select></div>
      <div class="pn-row"><span class="pn-lab">音量<small>這台裝置的朗讀、提示音、音樂和影片（iPhone／iPad 的音樂音量請用側邊按鍵）</small></span>
        <input type="range" min="0" max="100" step="5" class="pn-volr" aria-label="音量"><output class="pn-volv"></output></div>
    </div>
    <div class="pn-card">
      <h3>引擎狀態</h3>
      <div class="pn-row"><span class="pn-lab">語音狀態</span><span class="pn-val" id="st-voice"></span></div>
      <pre class="pn-pre" id="st-info"></pre>
    </div>
    <div class="pn-card">
      <h3>帳號</h3>
      <div class="pn-row"><span class="pn-lab">目前登入<small id="st-user"></small></span><button class="cl-btn danger" id="st-logout">登出</button></div>
      <p class="pn-note">這是測試中的雲端服務：語音會傳到伺服器上辨識與處理。</p>
    </div>
  </section>

  <section class="pn-sec" data-sec="users">
    <div class="pn-slots" id="us-slots"></div>
    <div class="pn-card">
      <div class="pn-cardhead"><h3 id="us-title">第 1 位使用者</h3>
        <label class="pn-inline"><span class="pn-note">啟用</span><input type="checkbox" class="pn-switch" id="us-enabled"></label></div>
      <div class="pn-row"><span class="pn-lab">名稱<small>小賈維斯會這樣稱呼你</small></span><input class="cl-input mid" id="us-name" maxlength="20" placeholder="例如：小明" data-dirtyable="1"></div>
      <div class="pn-row"><span class="pn-lab">喚醒詞<small>多個喚醒詞用逗號分開</small></span>
        <span class="pn-inline mid"><input class="cl-input" id="us-wake" maxlength="60" placeholder="小賈維斯" data-dirtyable="1"><button class="cl-btn" id="us-wake-apply">套用</button></span></div>
      <div class="pn-err" id="us-err" hidden></div>
      <div class="pn-col"><span class="pn-lab">關於這位使用者<small>例如喜好、住哪裡，回答時會參考</small></span>
        <textarea class="cl-input" id="us-info" rows="3" maxlength="1000" data-dirtyable="1"></textarea>
        <div class="pn-actions"><button class="cl-btn" id="us-info-save">儲存</button></div></div>
      <div class="pn-row"><span class="pn-lab">聲紋<small>錄了聲紋，小賈維斯就認得出是誰在說話</small></span><span class="pn-val" id="us-voice"></span></div>
      <div class="pn-actions left wrap">
        <button class="cl-btn primary" id="us-enroll">錄製聲紋</button>
        <button class="cl-btn" id="us-vdel">刪除聲紋</button>
        <button class="cl-btn danger" id="us-clear">清除這位使用者</button></div>
    </div>
    <div class="pn-card"><h3>說明</h3><pre class="pn-pre" id="us-hint"></pre></div>
  </section>

  <section class="pn-sec" data-sec="memory">
    <div class="pn-card">
      <h3>新增記憶</h3>
      <p class="pn-note">小賈維斯回答時會參考這些事。也可以直接說「記住我住台中」。</p>
      <form class="pn-inline grow" id="mem-form" autocomplete="off"><input class="cl-input" id="mem-text" maxlength="300" placeholder="例如：我住台中"><button class="cl-btn primary" type="submit">新增</button></form>
    </div>
    <div class="pn-card"><h3>已經記住的事 <span class="pn-count" id="mem-count"></span></h3><ul class="pn-list" id="mem-list"></ul></div>
  </section>

  <section class="pn-sec" data-sec="devices">
    <div class="pn-card">
      <h3>麥克風</h3>
      <div class="pn-row"><span class="pn-lab">使用的麥克風</span><select class="cl-input" id="dv-mic"></select></div>
      <div class="pn-row"><span class="pn-lab">狀態<small id="dv-micnote"></small></span><span class="pn-val" id="dv-micstate"></span><button class="cl-btn small" id="dv-micbtn"></button></div>
      <div class="pn-meter"><i id="dv-level"></i></div>
      <p class="pn-note" id="dv-server"></p>
    </div>
    <div class="pn-card">
      <h3>喇叭</h3>
      <div class="pn-row"><span class="pn-lab">輸出裝置<small id="dv-spknote"></small></span><select class="cl-input" id="dv-spk"></select></div>
      <div class="pn-row"><span class="pn-lab">網頁音量<small>朗讀、提示音、音樂和影片（0～100%）</small></span><input type="range" min="0" max="100" step="5" class="pn-volr" aria-label="音量"><span class="pn-val" id="dv-vol"></span>
        <button class="cl-btn small" data-vol="down" aria-label="小聲一點">－</button><button class="cl-btn small" data-vol="up" aria-label="大聲一點">＋</button><button class="cl-btn small" data-vol="mute" id="dv-mute">靜音</button></div>
      <div class="pn-actions left"><button class="cl-btn" id="dv-test">喇叭測試</button><span class="pn-note">會播一段測試音</span></div>
    </div>
    <div class="pn-card">
      <h3>相機</h3>
      <div class="pn-row"><span class="pn-lab">使用的相機</span><select class="cl-input" id="dv-cam"></select></div>
      <label class="pn-row"><span class="pn-lab">開啟相機<small>開著時每 2 秒傳一張畫面給小賈維斯</small></span><input type="checkbox" class="pn-switch" id="dv-camon"></label>
      <video id="dv-preview" muted playsinline autoplay hidden></video>
    </div>
    <div class="pn-card">
      <h3>系統通知</h3>
      <div class="pn-row"><span class="pn-lab">鬧鐘、提醒的背景通知<small>這個分頁不在前面時，用系統通知提醒你</small></span><span class="pn-val" id="dv-notify"></span><button class="cl-btn small" id="dv-notifybtn">允許通知</button></div>
    </div>
  </section>

  <section class="pn-sec" data-sec="reports">
    <div class="pn-card">
      <h3>研究報告</h3>
      <p class="pn-note">說「幫我做一份……的報告」，完成的報告會出現在這裡。</p>
      <ul class="pn-list" id="rp-list"></ul>
    </div>
  </section>
  </main>
</div>`;
  document.body.appendChild(root);
  const q = (s) => root.querySelector(s);
  const layer = { el: root, close: () => close() };

  // ── 開關、分頁 ──────────────────────────────────────────────
  function open(t) {
    const want = t && TABS.some(([k]) => k === t) ? t : tab;
    if (!isOpen) {
      isOpen = true;
      root.hidden = false;
      C.pushLayer(layer, true);          // 放在最底層：上面的對話框先被 Esc 關掉
      render();
      C.fetchPanel();
      if (!chatLoaded) loadChat();
    }
    showTab(want);
  }
  function close() {
    if (!isOpen) return;
    isOpen = false;
    root.hidden = true;
    C.popLayer(layer);
    stopPreview();
    if (document.activeElement && root.contains(document.activeElement)) document.activeElement.blur();
  }
  function showTab(k) {
    if (k !== tab) q('#pn-body').scrollTop = 0;
    tab = k;
    C.store.set('lc.panelTab', k);
    root.querySelectorAll('.pn-tabs button').forEach((b) => { b.classList.toggle('on', b.dataset.tab === k); b.setAttribute('aria-selected', b.dataset.tab === k); });
    root.querySelectorAll('.pn-sec').forEach((s) => { s.hidden = s.dataset.sec !== k; });
    q('#pn-body').classList.toggle('chat-mode', k === 'chat');
    if (k === 'chat') { scrollChat(true); if (!COARSE) setTimeout(() => q('#ch-text').focus(), 30); }
    if (k === 'reports') loadReports();
    if (k === 'devices') { renderDevices(); renderDeviceState(); }
    q('.pn-tabs button.on')?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }
  q('.pn-tabs').addEventListener('click', (e) => { const b = e.target.closest('[data-tab]'); if (b) showTab(b.dataset.tab); });
  q('#pn-close').addEventListener('click', close);
  addEventListener('keydown', (e) => {
    if (((e.ctrlKey || e.metaKey) && e.key === ',') || e.key === 'F2') {
      e.preventDefault();
      if (isOpen) close(); else open();
    }
  });

  // ── 從快照重畫 ──────────────────────────────────────────────
  // 正在編輯（有焦點或改了還沒套用）的欄位不覆蓋
  const editing = (el) => el.dataset.dirty === '1' || (document.activeElement === el && el.type !== 'checkbox' && el.type !== 'range');
  function setVal(el, v) { if (!editing(el) && el.value !== String(v ?? '')) el.value = v ?? ''; }

  function render() {
    const s = C.snap;
    if (!s) return;
    q('#pn-status').textContent = [s.user, s.voice_status].filter(Boolean).join('・');
    renderSettings(s);
    renderUsers(s);
    renderMemory(s);
    renderReports(s.reports);
    renderDeviceState();
  }

  function fmt(key, v) {
    const s = C.snap || {};
    if (key === 'speed') return `${(+v).toFixed(2)}×`;
    if (key === 'voice_threshold') return (+v).toFixed(2);
    if (key === 'conversation_seconds') { const n = +v; return n >= 60 && n % 60 === 0 ? `${n / 60} 分鐘` : n > 60 ? `${Math.floor(n / 60)} 分 ${n % 60} 秒` : `${n} 秒`; }
    if (key === 'wake_sensitivity') { const n = (s.sensitivity_names || {})[String(v)]; return n ? `${v}・${n}` : String(v); }
    return String(v);
  }
  function showOut(el) { const o = root.querySelector(`output[data-for="${el.dataset.key}"]`); if (o) o.textContent = fmt(el.dataset.key, el.value); }

  function renderSettings(s) {
    const st = s.settings || {};
    root.querySelectorAll('[data-sec="settings"] [data-key]').forEach((el) => {
      const k = el.dataset.key;
      if (!(k in st)) return;
      if (el.type === 'checkbox') { if (el.dataset.dirty !== '1') el.checked = !!st[k]; }
      else setVal(el, st[k]);
      if (el.type === 'range') showOut(el);
    });
    const ta = q('#st-prompt');
    const cur = st.system_prompt || st.default_prompt || '';
    setVal(ta, cur);
    const isDefault = !st.system_prompt || st.system_prompt === st.default_prompt;
    q('#st-prompt-note').textContent = ta.dataset.dirty === '1' ? '已修改，按「套用」才會生效' : isDefault ? '目前使用預設提示詞' : '目前使用自訂提示詞';
    q('#st-voice').textContent = s.voice_status || '—';
    q('#st-info').textContent = s.info || '';
    q('#st-user').textContent = s.user || '';
  }

  // 設定值：滑桿拖動時只更新數字，放開（change）才送出
  root.addEventListener('input', (e) => {
    const el = e.target;
    if (el.dataset.key || el.dataset.dirtyable) el.dataset.dirty = '1';
    if (el.type === 'range' && el.dataset.key) showOut(el);
    if (el.id === 'st-prompt') q('#st-prompt-note').textContent = '已修改，按「套用」才會生效';
  });
  root.addEventListener('change', (e) => {
    const el = e.target;
    if (!el.dataset.key || !el.closest('[data-sec="settings"]')) return;
    const key = el.dataset.key;
    let v;
    if (el.type === 'checkbox') v = el.checked;
    else if (el.type === 'range') v = parseFloat(el.value);
    else if (el.dataset.kind === 'int') {
      v = Math.round(+el.value);
      const min = +el.min, max = +el.max;
      if (!Number.isFinite(v)) { delete el.dataset.dirty; render(); return; }
      v = Math.min(max, Math.max(min, v));
      el.value = v;
    } else v = el.value.trim();
    delete el.dataset.dirty;
    if (key === 'fullscreen') {
      if (v) C.enterFullscreen().then((ok) => { if (!ok) C.toast('瀏覽器這次沒有允許全螢幕；下次按「開始使用」時會再試。', 4000); });
      else C.exitFullscreen();
    }
    C.op('settings', { values: { [key]: v } });
  });
  root.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && e.target.matches('input.cl-input[data-key]')) e.target.blur();   // Enter = 套用（觸發 change）
  });
  q('#st-prompt-apply').addEventListener('click', async () => {
    const ta = q('#st-prompt');
    const r = await C.op('settings', { values: { system_prompt: ta.value } });
    if (r.ok) { delete ta.dataset.dirty; render(); C.toast('已套用提示詞。', 2000); }
  });
  q('#st-prompt-reset').addEventListener('click', async () => {
    if (!(await C.confirm('要把系統提示詞恢復成預設值嗎？', { ok: '恢復預設' }))) return;
    const ta = q('#st-prompt');
    delete ta.dataset.dirty;
    const r = await C.op('settings', { values: { system_prompt: '' } });
    if (r.ok) { ta.blur(); render(); C.toast('已恢復預設提示詞。', 2000); }
  });
  q('#st-logout').addEventListener('click', async () => {
    if (await C.confirm('確定要登出嗎？', { ok: '登出', danger: true })) C.logout();
  });
  C.on('fullscreen', (fs) => {
    const el = root.querySelector('[data-key="fullscreen"]');
    const st = (C.snap && C.snap.settings) || {};
    if (el) el.checked = fs;
    if (!fs && st.fullscreen) C.op('settings', { values: { fullscreen: false } });   // 使用者按 Esc 離開全螢幕：設定也跟著關
  });

  // ── 使用者 ──────────────────────────────────────────────────
  function profileOf(s, i) { const ps = s.profiles || []; return ps.find((p) => p.slot === i) || ps[i] || { slot: i }; }
  function renderUsers(s) {
    const ps = s.profiles || [];
    const n = Math.max(5, ps.length);
    q('#us-slots').innerHTML = Array.from({ length: n }, (_, i) => {
      const p = profileOf(s, i);
      const label = p.summary || `第 ${i + 1} 位：${p.name || p.wake_words || '未設定'}`;
      return `<button class="pn-slot${i === slot ? ' on' : ''}${p.enabled ? '' : ' off'}" data-slot="${i}" title="${esc(label)}">
        <b>第 ${i + 1} 位</b><span>${esc(p.name || (p.enabled ? p.wake_words : '') || (p.enabled ? '未命名' : '未啟用'))}</span>${p.has_voice ? '<i class="pn-vdot" title="已錄聲紋"></i>' : ''}</button>`;
    }).join('');
    const p = profileOf(s, slot);
    q('#us-title').textContent = `第 ${slot + 1} 位使用者`;
    const en = q('#us-enabled');
    if (en.dataset.dirty !== '1') en.checked = !!p.enabled;
    setVal(q('#us-name'), p.name || '');
    setVal(q('#us-wake'), p.wake_words || '');
    setVal(q('#us-info'), p.info || '');
    q('#us-voice').textContent = p.voice || (p.has_voice ? '已錄製' : '尚未錄製');
    q('#us-vdel').disabled = !p.has_voice;
    const err = q('#us-err');
    err.textContent = p.error || '';
    err.hidden = !p.error;
    q('#us-hint').textContent = s.wake_hint || '';
    q('#us-hint').closest('.pn-card').hidden = !s.wake_hint;
  }
  q('#us-slots').addEventListener('click', (e) => {
    const b = e.target.closest('[data-slot]');
    if (!b) return;
    slot = +b.dataset.slot;
    for (const id of ['#us-name', '#us-wake', '#us-info', '#us-enabled']) delete q(id).dataset.dirty;
    render();
  });
  async function profileOp(fields, el) {
    const r = await C.op('profile', { slot, ...fields });
    if (el) delete el.dataset.dirty;
    render();
    return r;
  }
  q('#us-enabled').addEventListener('change', (e) => profileOp({ enabled: e.target.checked }, e.target));
  q('#us-name').addEventListener('change', (e) => profileOp({ name: e.target.value.trim() }, e.target));
  q('#us-name').addEventListener('keydown', (e) => { if (e.key === 'Enter') e.target.blur(); });
  q('#us-wake-apply').addEventListener('click', async () => {
    const el = q('#us-wake');
    const r = await profileOp({ wake_words: el.value.trim() }, null);
    if (r.ok) { delete el.dataset.dirty; render(); C.toast('已套用喚醒詞。', 2000); }
    else { const err = q('#us-err'); err.textContent = r.error; err.hidden = false; }
  });
  q('#us-wake').addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); q('#us-wake-apply').click(); } });
  q('#us-info-save').addEventListener('click', async () => {
    const r = await profileOp({ info: q('#us-info').value }, q('#us-info'));
    if (r.ok) C.toast('已儲存。', 1500);
  });
  q('#us-vdel').addEventListener('click', async () => {
    if (!(await C.confirm(`要刪除第 ${slot + 1} 位使用者的聲紋嗎？刪除後要重新錄製才認得出來。`, { ok: '刪除聲紋', danger: true }))) return;
    C.op('voice_delete', { slot });
  });
  q('#us-clear').addEventListener('click', async () => {
    if (!(await C.confirm(`要清除第 ${slot + 1} 位使用者嗎？名稱、喚醒詞、個人資訊和聲紋都會刪掉。`, { ok: '清除', danger: true }))) return;
    for (const id of ['#us-name', '#us-wake', '#us-info', '#us-enabled']) delete q(id).dataset.dirty;
    C.op('profile_clear', { slot });
  });
  q('#us-enroll').addEventListener('click', async () => {
    if (!C.mic.on) {
      C.toast('錄聲紋需要麥克風：正在開啟麥克風……', 2500);
      const ok = await C.startMic();
      if (!ok) { C.toast(C.mic.error || '沒辦法開啟麥克風，無法錄聲紋。', 6000); return; }
    }
    const r = await C.op('enroll_start', { slot });
    if (r.ok && !enroll.layer) showEnroll({ state: 'listening', slot, word: (profileOf(C.snap || {}, slot).wake_words || '').split(/[,，、\s]+/)[0], count: 0, needed: 3, message: '請對著麥克風說喚醒詞。', can_save: false });
  });

  // ── 錄聲紋（伺服器的 enroll 事件驅動） ──────────────────────────
  const enroll = { layer: null, data: null, lvAt: 0, closing: 0 };
  function showEnroll(m) {
    enroll.data = m;
    if (!enroll.layer) {
      const l = C.modal({
        cls: 'cl-enroll', title: '錄製聲紋',
        html: `<div class="en-who"></div><div class="en-word"></div><div class="en-dots"></div>
          <div class="pn-meter en-meter"><i></i></div><div class="en-msg" aria-live="polite"></div>`,
        buttons: [
          { label: '重錄', cls: 'en-redo', onClick: () => { C.op('enroll_redo'); return false; } },
          { label: '取消', cls: 'en-cancel', onClick: () => { const d = enroll.data; if (d && ['listening', 'ready'].includes(d.state)) C.op('enroll_cancel'); enroll.data = null; } },
          { label: '儲存', cls: 'primary en-save', onClick: () => { C.op('enroll_save'); return false; } },
          { label: '關閉', cls: 'primary en-close' },
        ],
      });
      enroll.layer = l;
      l.done.then(() => {
        if (enroll.layer !== l) return;
        enroll.layer = null;
        clearTimeout(enroll.closing);
        const d = enroll.data;
        if (d && ['listening', 'ready'].includes(d.state)) C.op('enroll_cancel');   // 按 Esc 關掉
      });
    }
    const el = enroll.layer.el;
    const st = m.state;
    const p = profileOf(C.snap || {}, +m.slot || 0);
    el.querySelector('.en-who').textContent = `第 ${(+m.slot || 0) + 1} 位使用者${p.name ? `：${p.name}` : ''}`;
    el.querySelector('.en-word').innerHTML = st === 'listening' ? `請對著麥克風說「<b>${esc(m.word || '喚醒詞')}</b>」`
      : st === 'ready' ? (m.can_save ? '錄好了，可以儲存' : '錄好了，但幾次聽起來不太像')
      : st === 'saved' ? '聲紋已儲存' : st === 'cancelled' ? '已取消' : '發生問題';
    const needed = Math.max(1, +m.needed || 3), count = Math.min(needed, +m.count || 0);
    el.querySelector('.en-dots').innerHTML = Array.from({ length: needed }, (_, i) => `<i class="${i < count ? 'on' : ''}"></i>`).join('');
    el.querySelector('.en-msg').textContent = m.message || '';
    const live = st === 'listening' || st === 'ready';
    el.querySelector('.en-redo').hidden = !(live || st === 'error');
    el.querySelector('.en-cancel').hidden = !live;
    const save = el.querySelector('.en-save');
    save.hidden = !live;
    save.disabled = !(st === 'ready' && m.can_save);
    el.querySelector('.en-close').hidden = live;
    el.querySelector('.en-meter').hidden = st !== 'listening';
    if (st === 'saved') {
      C.toast('聲紋已儲存。', 2500);
      clearTimeout(enroll.closing);
      const l = enroll.layer;
      enroll.closing = setTimeout(() => l.close(), 1400);
    }
  }
  C.on('enroll', (m) => {
    if (m.state === 'cancelled') { if (enroll.layer) { enroll.data = m; enroll.layer.close(); } return; }
    showEnroll(m);
  });
  function enrollLevel(v, fromServer) {
    if (fromServer) enroll.lvAt = performance.now();
    else if (performance.now() - enroll.lvAt < 500) return;
    const i = enroll.layer && enroll.layer.el.querySelector('.en-meter i');
    if (i) i.style.width = `${Math.round(Math.min(1, v) * 100)}%`;
    const d = q('#dv-level');
    if (isOpen && tab === 'devices') d.style.width = `${Math.round(Math.min(1, v) * 100)}%`;
  }
  C.on('level', (v) => enrollLevel(v, true));
  C.on('miclevel', (v) => enrollLevel(v, false));

  // ── 記憶 ────────────────────────────────────────────────────
  function renderMemory(s) {
    const mem = s.memory || [];
    q('#mem-count').textContent = mem.length ? `（${mem.length}）` : '';
    q('#mem-list').innerHTML = mem.length ? mem.map((m, i) => `<li><div class="pn-li-main"><div class="pn-li-title">${esc(m.text)}</div>
      ${m.time ? `<div class="pn-li-sub">${esc(m.time)}</div>` : ''}</div><button class="cl-btn small danger" data-mdel="${i}">刪除</button></li>`).join('')
      : '<li class="pn-empty">還沒有記住任何事。</li>';
  }
  q('#mem-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const el = q('#mem-text');
    const text = el.value.trim();
    if (!text) return;
    const r = await C.op('memory_add', { text });
    if (r.ok) el.value = '';
  });
  q('#mem-list').addEventListener('click', async (e) => {
    const b = e.target.closest('[data-mdel]');
    if (!b) return;
    const i = +b.dataset.mdel;
    const m = ((C.snap && C.snap.memory) || [])[i];
    if (!(await C.confirm(`要忘記「${m ? m.text : ''}」嗎？`, { ok: '刪除', danger: true }))) return;
    C.op('memory_remove', { index: i });
  });

  // ── 對話紀錄 ────────────────────────────────────────────────
  const chat = new Map();
  let chatLoaded = false;
  const list = q('#ch-list');
  const nameOf = (m) => m.name || (m.role === 'user' ? '你' : '小賈維斯');
  function bubble(m) {
    const el = document.createElement('div');
    el.className = `pn-msg ${m.role === 'user' ? 'me' : 'ai'}`;
    el.dataset.id = m.id;
    el.innerHTML = '<div class="pn-who"></div><div class="pn-bub"></div>';
    fill(el, m);
    return el;
  }
  function fill(el, m) {
    el.querySelector('.pn-who').textContent = nameOf(m);
    el.querySelector('.pn-bub').textContent = m.text || '…';
  }
  function emptyNote() { if (!chat.size) list.innerHTML = '<div class="pn-empty">還沒有對話。可以直接說話，或在下面打字。</div>'; }
  function renderChat() {
    list.innerHTML = '';
    [...chat.values()].sort((a, b) => (+a.id || 0) - (+b.id || 0)).forEach((m) => list.appendChild(bubble(m)));
    emptyNote();
    scrollChat(true);
  }
  function scrollChat(force) {
    const near = list.scrollHeight - list.scrollTop - list.clientHeight < 120;
    if (force || near) requestAnimationFrame(() => { list.scrollTop = list.scrollHeight; });
  }
  const findBubble = (id) => list.querySelector(`.pn-msg[data-id="${CSS.escape(String(id))}"]`);
  C.on('chat', (m) => {
    const near = list.scrollHeight - list.scrollTop - list.clientHeight < 120;
    if (m.op === 'clear') { chat.clear(); renderChat(); return; }
    if (m.op === 'add') {
      const msg = { id: m.id, role: m.role === 'user' ? 'user' : 'ai', name: m.name || '', text: m.text || '' };
      chat.set(m.id, msg);
      list.querySelector('.pn-empty')?.remove();
      const el = findBubble(m.id);
      if (el) fill(el, msg); else list.appendChild(bubble(msg));
    } else if (m.op === 'update') {
      let msg = chat.get(m.id);
      if (!msg) { msg = { id: m.id, role: 'ai', name: '', text: '' }; chat.set(m.id, msg); list.querySelector('.pn-empty')?.remove(); list.appendChild(bubble(msg)); }
      if (m.text != null) msg.text = m.text;
      if (m.name) msg.name = m.name;
      const el = findBubble(m.id);
      if (el) fill(el, msg);
    }
    if (near) scrollChat(true);
  });
  async function loadChat() {
    try {
      const r = await C.api('/api/chatlog');
      if (!r.ok) return;
      const arr = await r.json();
      if (!Array.isArray(arr)) return;
      const maxId = arr.reduce((a, m) => Math.max(a, +m.id || 0), 0);
      const live = [...chat.values()].filter((m) => (+m.id || 0) > maxId);
      chat.clear();
      for (const m of arr) chat.set(m.id, { id: m.id, role: m.role === 'user' ? 'user' : 'ai', name: m.name || '', text: m.text || '' });
      for (const m of live) chat.set(m.id, m);
      chatLoaded = true;
      renderChat();
    } catch (e) { /* 離線 */ }
  }
  C.on('open', () => { if (isOpen || chatLoaded) loadChat(); });
  const chatText = q('#ch-text');
  const autosize = () => { chatText.style.height = 'auto'; chatText.style.height = Math.min(140, chatText.scrollHeight + 2) + 'px'; };
  chatText.addEventListener('input', autosize);
  chatText.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); q('#ch-form').requestSubmit(); }
  });
  q('#ch-form').addEventListener('submit', (e) => {
    e.preventDefault();
    const text = chatText.value.trim();
    if (!text) return;
    if (!C.send({ t: 'text', text })) { C.toast('還沒連上伺服器，請稍後再送。', 3000); return; }
    chatText.value = '';
    autosize();
  });
  q('#ch-new').addEventListener('click', async () => {
    if (chat.size && !(await C.confirm('要清空目前的對話，開始新的對話嗎？', { ok: '新對話' }))) return;
    C.op('new_chat');
  });

  // ── 裝置 ────────────────────────────────────────────────────
  const SINK_OK = !!(window.AudioContext && 'setSinkId' in AudioContext.prototype);
  async function renderDevices() {
    const devs = await C.listDevices();
    const labeled = devs.some((d) => d.label);
    fillSelect(q('#dv-mic'), devs.filter((d) => d.kind === 'audioinput'), 'lc.mic', '系統預設麥克風', '麥克風');
    fillSelect(q('#dv-spk'), devs.filter((d) => d.kind === 'audiooutput'), 'lc.speaker', '系統預設喇叭', '喇叭');
    fillSelect(q('#dv-cam'), devs.filter((d) => d.kind === 'videoinput'), 'lc.camera', '預設相機', '相機');
    q('#dv-spk').disabled = !SINK_OK;
    q('#dv-spknote').textContent = SINK_OK ? '' : '這個瀏覽器不能在網頁裡選喇叭，請在系統設定切換。';
    q('#dv-micnote').textContent = labeled ? '' : '允許使用麥克風後，才看得到裝置名稱';
  }
  function fillSelect(sel, devs, key, defLabel, noun) {
    if (document.activeElement === sel) return;
    const cur = C.store.get(key) || '';
    const items = devs.filter((d) => d.deviceId && d.deviceId !== 'default' && d.deviceId !== 'communications');
    sel.innerHTML = `<option value="">${esc(defLabel)}</option>` +
      items.map((d, i) => `<option value="${esc(d.deviceId)}">${esc(d.label || `${noun} ${i + 1}`)}</option>`).join('');
    sel.value = cur;
    if (sel.value !== cur) sel.value = '';
  }
  const MIC_TEXT = { idle: '還沒開啟（請按「開始使用」）', starting: '正在開啟……', on: '已開啟', off: '已關閉（只用打字）', denied: '瀏覽器沒有允許',
    nodevice: '找不到麥克風', busy: '被其他程式占用', error: '無法使用', insecure: '需要 HTTPS', other: '另一個分頁正在收音', lost: '中斷了' };
  function renderDeviceState() {
    const m = C.mic;
    q('#dv-micstate').textContent = MIC_TEXT[m.status] || m.status;
    q('#dv-micstate').title = m.error || '';
    const btn = q('#dv-micbtn');
    btn.textContent = m.on ? '關閉麥克風' : m.status === 'other' ? '改用這個分頁' : '開啟麥克風';
    btn.hidden = m.status === 'insecure' || m.status === 'starting';
    const s = C.snap || {};
    const srv = [];
    if (s.voice_status) srv.push(`語音狀態：${s.voice_status}`);
    if (s.mic) srv.push(s.mic.connected ? '伺服器有收到這個帳號的麥克風聲音' : '伺服器目前沒有收到麥克風聲音');
    q('#dv-server').textContent = srv.join('　');
    if (!m.on) q('#dv-level').style.width = '0%';
    const v = C.volumeState;
    q('#dv-vol').textContent = v.muted ? '靜音' : `${Math.round(v.vol * 100)}%`;
    q('#dv-mute').textContent = v.muted ? '取消靜音' : '靜音';
    q('#dv-mute').dataset.vol = v.muted ? 'unmute' : 'mute';
    const camOn = C.camera || !!(s.camera && s.camera.active);
    q('#dv-camon').checked = camOn;
    const np = 'Notification' in window ? Notification.permission : 'unsupported';
    q('#dv-notify').textContent = { granted: '已允許', denied: '已封鎖', default: '尚未允許', unsupported: '不支援' }[np];
    q('#dv-notifybtn').hidden = np !== 'default';
    if (isOpen && tab === 'devices') syncPreview();
  }
  function syncPreview() {
    const pv = q('#dv-preview');
    const st = C.cameraStream();
    if (st && isOpen) { if (pv.srcObject !== st) { pv.srcObject = st; pv.play().catch(() => {}); } pv.hidden = false; }
    else stopPreview();
  }
  function stopPreview() { const pv = q('#dv-preview'); pv.srcObject = null; pv.hidden = true; }
  q('#dv-mic').addEventListener('change', async (e) => {
    C.store.set('lc.mic', e.target.value || null);
    if (C.mic.on) { await C.restartMic(); C.toast('已切換麥克風。', 2000); }
  });
  q('#dv-spk').addEventListener('change', async (e) => {
    if (!C.audioCtx) C.ensureAudio();
    const ok = await C.setSpeaker(e.target.value);
    if (ok) C.toast('已切換喇叭，可以按「喇叭測試」試聽。', 2500);
  });
  q('#dv-cam').addEventListener('change', async (e) => {
    C.store.set('lc.camera', e.target.value || null);
    if (C.camera) { C.stopCamera(false); await C.startCamera(); }
  });
  q('#dv-camon').addEventListener('change', async (e) => {
    const on = e.target.checked;
    if (C.owner || C.camera) {            // 這個分頁就是音訊分頁：直接開關，再告訴伺服器
      if (on) await C.startCamera(); else C.stopCamera();
    } else {
      await C.op('camera', { on });       // 交給伺服器轉給音訊分頁
    }
    renderDeviceState();
  });
  q('#dv-micbtn').addEventListener('click', async () => {
    if (C.mic.on) C.micOff();
    else { const ok = await C.startMic(); if (!ok && C.mic.error) C.toast(C.mic.error, 7000); }
    renderDevices();
  });
  root.querySelector('[data-sec="devices"]').addEventListener('click', (e) => {
    const b = e.target.closest('[data-vol]');
    if (b) C.setVolume(b.dataset.vol);
  });
  // 音量滑桿（設定頁「音樂與影片」、裝置頁「喇叭」各一個）：拖動時直接套用，放開時顯示提示
  function syncVolume() {
    const v = C.volumeState;
    root.querySelectorAll('.pn-volr').forEach((r) => { if (document.activeElement !== r) r.value = String(Math.round(v.vol * 100)); });
    root.querySelectorAll('.pn-volv').forEach((o) => { o.textContent = v.muted ? '靜音' : `${Math.round(v.vol * 100)}%`; });
  }
  root.addEventListener('input', (e) => { if (e.target.classList.contains('pn-volr')) C.setVolume('set', +e.target.value, true); });
  root.addEventListener('change', (e) => { if (e.target.classList.contains('pn-volr')) { C.setVolume('set', +e.target.value); syncVolume(); } });
  C.on('volume', syncVolume);
  C.on('panel', syncVolume);
  syncVolume();
  q('#dv-test').addEventListener('click', () => {
    C.ensureAudio();
    if (!C.owner) C.toast('測試音會在「正在收音」的分頁播放。這個分頁沒有收音的話可能聽不到。', 4000);
    C.op('speaker_test');
  });
  q('#dv-notifybtn').addEventListener('click', async () => { await C.requestNotify(); renderDeviceState(); });
  for (const ev of ['mic', 'owner', 'camera', 'volume', 'audio']) C.on(ev, () => { if (isOpen) renderDeviceState(); });
  C.on('devices', () => { if (isOpen && tab === 'devices') { renderDevices(); renderDeviceState(); } });

  // ── 報告 ────────────────────────────────────────────────────
  let reports = null;
  const kb = (n) => (n >= 1024 * 1024 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round((+n || 0) / 1024))} KB`);
  const reportUrl = (file) => `/api/reports/${encodeURIComponent(file)}`;
  function renderReports(list0) {
    if (list0) reports = list0;
    const list = reports || [];
    q('#rp-list').innerHTML = list.length ? list.map((r) => `<li><div class="pn-li-main"><div class="pn-li-title">${esc(r.title || r.file)}</div>
      <div class="pn-li-sub">${esc(r.time || '')}${r.size ? `・${kb(r.size)}` : ''}</div></div>
      <span class="pn-li-btns"><button class="cl-btn small primary" data-rview="${esc(r.file)}">檢視</button>
      <a class="cl-btn small" href="${esc(reportUrl(r.file))}?download=1" download>下載</a>
      <button class="cl-btn small danger" data-rdel="${esc(r.file)}">刪除</button></span></li>`).join('')
      : '<li class="pn-empty">還沒有報告。</li>';
  }
  async function loadReports() {
    try { const r = await C.api('/api/reports'); if (r.ok) renderReports(await r.json()); } catch (e) { /* 離線 */ }
  }
  q('#rp-list').addEventListener('click', async (e) => {
    const v = e.target.closest('[data-rview]');
    if (v) { const r = (reports || []).find((x) => x.file === v.dataset.rview); openReport(reportUrl(v.dataset.rview), r && r.title); return; }
    const d = e.target.closest('[data-rdel]');
    if (d) {
      const r = (reports || []).find((x) => x.file === d.dataset.rdel);
      if (!(await C.confirm(`要刪除報告「${(r && r.title) || d.dataset.rdel}」嗎？刪除後無法復原。`, { ok: '刪除', danger: true }))) return;
      const res = await C.op('report_delete', { file: d.dataset.rdel });
      if (res.ok) loadReports();
    }
  });

  // 報告檢視：抓 Markdown 原文，簡單轉成 HTML（先跳脫，再加標題、段落、清單、表格、粗體、程式碼）
  function openReport(url, title) {
    let u;
    try { u = new URL(url, location.href); } catch (e) { return; }
    if (u.origin !== location.origin) return;            // 只開同網域的報告
    const path = u.pathname + u.search;
    const dl = path + (u.search ? '&' : '?') + 'download=1';
    const l = C.modal({
      cls: 'cl-report', title: title || '報告',
      html: '<div class="md"><p class="pn-note">載入中……</p></div>',
      buttons: [{ label: '下載', onClick: () => { download(dl); return false; } }, { label: '關閉', cls: 'primary' }],
    });
    C.api(path).then((r) => (r.ok ? r.text() : Promise.reject(new Error(`HTTP ${r.status}`)))).then((text) => {
      const box = l.el.querySelector('.md');
      box.innerHTML = md(text);
      const titleEl = l.el.querySelector('.cl-dialog-title');
      const h = box.firstElementChild;
      if (h && /^H[12]$/.test(h.tagName)) {          // 報告第一行的大標題直接當對話框標題，不重複顯示
        titleEl.textContent = h.textContent;
        h.remove();
      }
    }).catch((e) => { l.el.querySelector('.md').innerHTML = `<p class="pn-err">讀不到這份報告（${esc(e.message)}）。</p>`; });
  }
  function download(href) {
    const a = document.createElement('a');
    a.href = href;
    a.download = '';
    document.body.appendChild(a);
    a.click();
    a.remove();
  }
  function inline(s) {
    let t = esc(s);
    const codes = [];
    t = t.replace(/`([^`]+)`/g, (_, c) => { codes.push(c); return `\u0000${codes.length - 1}\u0000`; });
    t = t.replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>').replace(/__([^_]+)__/g, '<b>$1</b>')
      .replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?!\w)/g, '$1<i>$2</i>')
      .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
    return t.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${codes[+i]}</code>`);
  }
  function md(src) {
    const lines = String(src).replace(/\r\n?/g, '\n').split('\n');
    const out = [];
    let para = [], list = null, quote = [], i = 0;
    const flushPara = () => { if (para.length) { out.push(`<p>${para.map(inline).join('<br>')}</p>`); para = []; } };
    const flushList = () => { if (list) { out.push(`<${list.type}>${list.items.map((x) => `<li>${inline(x)}</li>`).join('')}</${list.type}>`); list = null; } };
    const flushQuote = () => { if (quote.length) { out.push(`<blockquote>${quote.map(inline).join('<br>')}</blockquote>`); quote = []; } };
    const flush = () => { flushPara(); flushList(); flushQuote(); };
    const cells = (row) => row.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim());
    while (i < lines.length) {
      const line = lines[i];
      let m;
      if (/^\s*```/.test(line)) {
        flush();
        const code = [];
        i++;
        while (i < lines.length && !/^\s*```/.test(lines[i])) code.push(lines[i++]);
        out.push(`<pre><code>${esc(code.join('\n'))}</code></pre>`);
        i++;
        continue;
      }
      if ((m = /^(#{1,6})\s+(.*?)\s*#*\s*$/.exec(line))) { flush(); const n = Math.min(6, m[1].length); out.push(`<h${n}>${inline(m[2])}</h${n}>`); i++; continue; }
      if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) { flush(); out.push('<hr>'); i++; continue; }
      if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\s*\|?[\s:|-]+\|?\s*$/.test(lines[i + 1]) && lines[i + 1].includes('-')) {
        flush();
        const head = cells(line);
        i += 2;
        const rows = [];
        while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) rows.push(cells(lines[i++]));
        out.push(`<div class="md-table"><table><thead><tr>${head.map((c) => `<th>${inline(c)}</th>`).join('')}</tr></thead><tbody>${
          rows.map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`);
        continue;
      }
      if ((m = /^\s*[-*+]\s+(.*)$/.exec(line))) { flushPara(); flushQuote(); if (!list || list.type !== 'ul') { flushList(); list = { type: 'ul', items: [] }; } list.items.push(m[1]); i++; continue; }
      if ((m = /^\s*\d+[.)]\s+(.*)$/.exec(line))) { flushPara(); flushQuote(); if (!list || list.type !== 'ol') { flushList(); list = { type: 'ol', items: [] }; } list.items.push(m[1]); i++; continue; }
      if ((m = /^\s*>\s?(.*)$/.exec(line))) { flushPara(); flushList(); quote.push(m[1]); i++; continue; }
      if (!line.trim()) { flush(); i++; continue; }
      if (list && /^\s{2,}\S/.test(line)) { list.items[list.items.length - 1] += ' ' + line.trim(); i++; continue; }
      flushList(); flushQuote();
      para.push(line.trim());
      i++;
    }
    flush();
    return out.join('\n');
  }

  // ── 快照更新 ────────────────────────────────────────────────
  C.on('panel', (s) => {
    render();
    if (s && s.enroll && !enroll.layer && ['listening', 'ready'].includes(s.enroll.state)) showEnroll(s.enroll);
  });

  window.Panel = {
    open, close, openReport,
    toggle() { if (isOpen) close(); else open(); },
    get isOpen() { return isOpen; },
    _md: md,
  };
})();
