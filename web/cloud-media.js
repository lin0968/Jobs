// 小賈維斯雲端版的影音播放：YouTube／Bilibili／優酷內嵌影片，以及「只有聲音」的播放（<audio>：切換 App、鎖定螢幕
// 也會繼續播，鎖定畫面／通知列有播放控制）。第一次點擊畫面就解鎖播放（之後伺服器叫播放時不用再點），播放影片或收音時
// 螢幕保持不關（Wake Lock）。cloud.js 用 CloudMedia.create(deps) 建立；通訊協定見 cloud/PROTOCOL.md 的 music。
//
// 自動播放的策略（各瀏覽器規則不同）：
//   1. 手機、平板、Safari 預設用 <audio> 播伺服器轉送的音訊（同網域、第一次點擊時已解鎖，所以能自動出聲、背景播放）。
//   2. 電腦用內嵌影片（YouTube IFrame API，Chrome／Edge／Firefox 點過頁面後可以自動出聲）。
//   3. 影片被擋（onAutoplayBlocked 或幾秒內沒開始播）：有音訊就改用 <audio>；沒有就先靜音播放，卡片上顯示大大的
//      「點一下開啟聲音」；還是不行就讓使用者直接點影片本身的播放鍵。
//   4. 伺服器取不到音訊（例如機房 IP 被擋）：<audio> 出錯就改用內嵌影片。
(() => {
  'use strict';
  const UA = navigator.userAgent || '';
  const IOS = /iPad|iPhone|iPod/.test(UA) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const ANDROID = /Android/i.test(UA);
  const COARSE = (() => { try { return matchMedia('(pointer: coarse)').matches && !matchMedia('(pointer: fine)').matches; } catch (e) { return false; } })();
  const MOBILE = IOS || ANDROID || /Mobi|Tablet|Silk|Kindle|HarmonyOS/i.test(UA) || COARSE;
  const SAFARI = !IOS && /^((?!chrome|chromium|crios|fxios|edg|opr|android).)*safari/i.test(UA);
  // iPhone／iPad 不能用程式調整媒體音量（設了也還是 1），只能靜音
  const CAN_SET_VOLUME = (() => { try { const a = document.createElement('audio'); a.volume = 0.5; return Math.abs(a.volume - 0.5) < 0.01; } catch (e) { return false; } })();
  const NAMES = { youtube: 'YouTube', bilibili: 'Bilibili', youku: '優酷' };
  const ICON = {
    close: '<svg viewBox="0 0 24 24"><path d="M6.5 6.5l11 11M17.5 6.5l-11 11" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/></svg>',
    speaker: '<svg viewBox="0 0 24 24"><path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" fill="currentColor"/><path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
    play: '<svg viewBox="0 0 24 24"><path d="M8 5v14l11-7z" fill="currentColor"/></svg>',
    pause: '<svg viewBox="0 0 24 24"><rect x="6" y="5" width="4" height="14" rx="1" fill="currentColor"/><rect x="14" y="5" width="4" height="14" rx="1" fill="currentColor"/></svg>',
    stop: '<svg viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor"/></svg>',
  };

  // 這個瀏覽器的資訊：放在 hello 裡給伺服器決定平台（中國大陸用優酷）與播放方式
  function deviceInfo() {
    let tz = '';
    try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || ''; } catch (e) { /* 舊瀏覽器 */ }
    return { tz, lang: navigator.language || '', mobile: MOBILE, ios: IOS, audio_first: MOBILE || SAFARI };
  }

  // 0.1 秒的無聲 WAV：第一次點擊時用它「解鎖」<audio>（iOS 規定要在使用者手勢裡播放過一次）
  function silentUrl() {
    const n = 800, rate = 8000;
    const buf = new ArrayBuffer(44 + n * 2);
    const dv = new DataView(buf);
    const w = (o, s) => { for (let i = 0; i < s.length; i++) dv.setUint8(o + i, s.charCodeAt(i)); };
    w(0, 'RIFF'); dv.setUint32(4, 36 + n * 2, true); w(8, 'WAVE'); w(12, 'fmt ');
    dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 1, true);
    dv.setUint32(24, rate, true); dv.setUint32(28, rate * 2, true); dv.setUint16(32, 2, true); dv.setUint16(34, 16, true);
    w(36, 'data'); dv.setUint32(40, n * 2, true);
    try { return URL.createObjectURL(new Blob([buf], { type: 'audio/wav' })); } catch (e) { return ''; }
  }

  // deps：{ send(obj), toast(text, ms), on(event, fn), volume() → {vol, muted}, setVolume(dir, level, quiet), resumeAudio(),
  //         systemVolume }。systemVolume：桌面版，＋／－調電腦的音量（沒有滑桿），播放器本身固定 100%。
  function create(d) {
    document.body.insertAdjacentHTML('beforeend', `
      <div id="cl-music" class="noact" hidden data-view="video">
        <button class="cl-mx" data-m="close" title="關閉" aria-label="關閉播放器">${ICON.close}</button>
        <div class="cl-mv"><div id="cl-yt"></div>
          <iframe class="cl-mframe" hidden title="影片" allow="autoplay; encrypted-media; fullscreen; picture-in-picture" allowfullscreen referrerpolicy="strict-origin-when-cross-origin"></iframe></div>
        <div class="cl-mrow"><img class="cl-mart" alt="" referrerpolicy="no-referrer" hidden>
          <div class="cl-music-info"><div class="cl-music-title"></div><div class="cl-music-state"></div></div>
          <div class="cl-music-btns"><button class="cl-icbtn" data-m="toggle" title="暫停／繼續" aria-label="暫停或繼續"></button>
            <button class="cl-icbtn" data-m="stop" title="停止" aria-label="停止">${ICON.stop}</button></div></div>
        <div class="cl-mvol"><button class="cl-icbtn small" data-m="vdown" title="小聲一點" aria-label="小聲一點">－</button>
          <input type="range" min="0" max="100" step="5" aria-label="音量"><button class="cl-icbtn small" data-m="vup" title="大聲一點" aria-label="大聲一點">＋</button>
          <output class="cl-mpct"></output></div>
        <div class="cl-mfoot"><span class="cl-mplat"></span><span class="cl-mnote"></span><button class="cl-link" data-m="view" hidden></button></div>
        <button class="cl-mtap" hidden><span class="cl-mtap-ic"></span><span class="cl-mtap-tx"></span></button>
      </div>
      <audio id="cl-audio" preload="auto" playsinline aria-hidden="true"></audio>`);
    const card = document.getElementById('cl-music');
    const q = (s) => card.querySelector(s);
    const frame = q('.cl-mframe'), tap = q('.cl-mtap'), art = q('.cl-mart'), range = q('.cl-mvol input');
    const el = document.getElementById('cl-audio');
    el.setAttribute('webkit-playsinline', '');
    if (d.systemVolume) card.classList.add('sysvol');
    const SILENT = silentUrl();

    const M = {
      items: [], idx: 0, title: '', platform: 'youtube', mode: 'video', view: 'video', state: '', lastSent: '', note: '',
      want: false, kick: 0, endTimer: 0, tapKind: '', blockedFor: null, forceVideo: false,
      yt: null, ytReady: false, ytApi: null, ytMuted: false, ytStart: 0,
      frameAt: 0, frameOffset: 0, audioOn: false, seekTo: 0, unlocked: false, unlocking: false, posAt: 0,
    };
    const cur = () => M.items[M.idx] || null;

    // ── 回報伺服器 ───────────────────────────────────────────
    function report(state, extra = {}) {
      if (state === M.lastSent && !extra.code) return;
      M.lastSent = state;
      const it = cur();
      d.send({ t: 'music', state, title: (it && it.title) || M.title, platform: (it && it.platform) || M.platform, ...extra });
    }

    // ── 卡片 ────────────────────────────────────────────────
    function render(stateText) {
      const it = cur();
      card.hidden = false;
      card.dataset.view = M.view;
      q('.cl-music-title').textContent = (it && it.title) || M.title || '音樂';
      if (stateText != null) q('.cl-music-state').textContent = stateText;
      q('[data-m="toggle"]').innerHTML = M.state === 'playing' ? ICON.pause : ICON.play;
      q('.cl-mplat').textContent = (NAMES[M.platform] || '') + (M.view === 'audio' ? '・只有聲音' : '');
      const vb = q('[data-m="view"]');
      if (M.view === 'audio') { vb.textContent = '看影片'; vb.hidden = !it; }
      else { vb.textContent = '只聽聲音'; vb.hidden = !(it && it.audio && !it.audioFailed); }
      const thumb = M.view === 'audio' && it && it.thumb;
      art.hidden = !thumb;
      if (thumb && art.getAttribute('src') !== it.thumb) art.src = it.thumb;
      volUI();
    }
    function hide() { card.hidden = true; hideTap(); }
    function volNote() {
      const it = cur();
      if (d.systemVolume || !it || !M.state || M.state === 'ended') return '';
      if (M.view === 'video' && it.platform !== 'youtube') return '這個影片的音量請用影片上的控制或裝置的音量鍵調整';
      if (!CAN_SET_VOLUME) return 'iPhone／iPad 的音樂、影片音量請用側邊的音量鍵調整';
      return '';
    }
    function volUI() {
      const { vol, muted } = d.volume();
      const pct = Math.round(vol * 100);
      if (document.activeElement !== range) range.value = String(pct);
      q('.cl-mpct').textContent = d.systemVolume ? '電腦音量' : (muted ? '靜音' : `${pct}%`);
      q('.cl-mnote').textContent = volNote() || M.note || '';
    }
    function showTap(kind) {
      M.tapKind = kind;
      q('.cl-mtap-ic').innerHTML = kind === 'unmute' ? ICON.speaker : ICON.play;
      q('.cl-mtap-tx').textContent = kind === 'unmute' ? '點一下開啟聲音' : '點一下開始播放';
      tap.hidden = false;
    }
    function hideTap() { tap.hidden = true; M.tapKind = ''; }

    // ── 音量（0～100%，cloud.js 管數值；這裡套到播放器） ─────────────────
    function applyVolume() {
      const { vol, muted } = d.volume();
      try { el.muted = muted; el.volume = Math.min(1, Math.max(0, Math.pow(vol, 1.5))); } catch (e) { /* iOS 不能設音量 */ }
      if (M.yt && M.ytReady) {
        try {
          if (muted) M.yt.mute();
          else if (!M.ytMuted) { M.yt.unMute(); M.yt.setVolume(Math.round(vol * 100)); }
          else M.yt.setVolume(Math.round(vol * 100));
        } catch (e) { /* 播放器還沒好 */ }
      }
      volUI();
    }

    // ── 解鎖：第一次點擊／按鍵時播一小段無聲音訊，之後同一個 <audio> 就能自動播放 ─────────
    function unlock() {
      if (d.resumeAudio) d.resumeAudio();
      if (M.unlocked || M.unlocking || M.audioOn || !SILENT) return;
      M.unlocking = true;
      try {
        el.src = SILENT;
        const p = el.play();
        const ok = () => { M.unlocking = false; if (M.audioOn) return; M.unlocked = true; try { el.pause(); } catch (e) { /* 已停 */ } };
        if (p && p.then) p.then(ok, () => { M.unlocking = false; });
        else ok();
      } catch (e) { M.unlocking = false; }
    }
    for (const ev of ['touchend', 'click', 'keydown']) addEventListener(ev, unlock, { capture: true, passive: true });

    // ── 螢幕恆亮：收音或播放影片時（切回頁面時要重新要求） ───────────────────
    const wake = { want: {}, lock: null, busy: false, again: false,
      set(k, on) { this.want[k] = !!on; this.sync(); },
      async sync() {
        if (!('wakeLock' in navigator)) return;
        if (this.busy) { this.again = true; return; }
        this.busy = true;
        try {
          do {
            this.again = false;
            const need = !document.hidden && Object.values(this.want).some(Boolean);
            if (need && !this.lock) {
              try {
                const lock = await navigator.wakeLock.request('screen');
                this.lock = lock;
                lock.addEventListener('release', () => { if (this.lock === lock) this.lock = null; });
              } catch (e) { /* 省電模式、沒有權限：算了 */ }
            } else if (!need && this.lock) {
              const lock = this.lock;
              this.lock = null;
              try { await lock.release(); } catch (e) { /* 已釋放 */ }
            }
          } while (this.again);
        } finally { this.busy = false; }
      } };
    if (d.on) d.on('mic', (m) => wake.set('mic', m && m.on));

    // ── 鎖定畫面／通知列的播放控制（只有 <audio> 播放時） ──────────────────────
    const MS = navigator.mediaSession;
    function setSession(it) {
      if (!MS || !it) return;
      try {
        MS.metadata = new MediaMetadata({ title: it.title || M.title || '音樂', artist: NAMES[it.platform] || '', album: '小賈維斯',
          artwork: it.thumb ? [{ src: it.thumb, sizes: '480x360', type: 'image/jpeg' }] : [] });
      } catch (e) { /* 舊瀏覽器 */ }
      const acts = {
        play: () => resume(), pause: () => pause(), stop: () => close(),
        seekbackward: (e) => seekBy(-((e && e.seekOffset) || 10)), seekforward: (e) => seekBy((e && e.seekOffset) || 10),
        seekto: (e) => { if (e && e.seekTime != null) { try { el.currentTime = e.seekTime; } catch (err) { /* 還不能拖 */ } posState(true); } },
        nexttrack: M.idx + 1 < M.items.length ? () => next() : null,
      };
      for (const [k, fn] of Object.entries(acts)) { try { MS.setActionHandler(k, fn); } catch (e) { /* 不支援這個動作 */ } }
    }
    function clearSession() {
      if (!MS) return;
      try { MS.metadata = null; MS.playbackState = 'none'; } catch (e) { /* 舊瀏覽器 */ }
      for (const k of ['play', 'pause', 'stop', 'seekbackward', 'seekforward', 'seekto', 'nexttrack']) {
        try { MS.setActionHandler(k, null); } catch (e) { /* 不支援 */ }
      }
    }
    function posState(force) {
      if (!MS || !MS.setPositionState) return;
      const now = performance.now();
      if (!force && now - M.posAt < 1000) return;
      M.posAt = now;
      const dur = el.duration;
      if (!Number.isFinite(dur) || dur <= 0) return;
      try { MS.setPositionState({ duration: dur, position: Math.min(dur, Math.max(0, el.currentTime || 0)), playbackRate: el.playbackRate || 1 }); } catch (e) { /* 忽略 */ }
    }
    function seekBy(sec) { if (!M.audioOn) return; try { el.currentTime = Math.max(0, (el.currentTime || 0) + sec); } catch (e) { /* 還不能拖 */ } posState(true); }

    // ── 只有聲音（<audio>） ────────────────────────────────────
    el.addEventListener('playing', () => {
      if (!M.audioOn) return;
      M.state = 'playing';
      hideTap();
      render(M.note || '播放中');
      report('playing');
      if (MS) try { MS.playbackState = 'playing'; } catch (e) { /* 忽略 */ }
      wake.set('video', false);
    });
    el.addEventListener('pause', () => {
      if (!M.audioOn || el.ended) return;
      M.state = 'paused';
      render('已暫停');
      report('paused');
      if (MS) try { MS.playbackState = 'paused'; } catch (e) { /* 忽略 */ }
    });
    el.addEventListener('ended', () => { if (M.audioOn) finish(); });
    el.addEventListener('error', () => { const it = cur(); if (M.audioOn && it) audioFailed(it); });
    el.addEventListener('waiting', () => { if (M.audioOn && M.state !== 'paused') render('緩衝中…'); });
    el.addEventListener('loadedmetadata', () => {
      if (M.audioOn && M.seekTo) { try { el.currentTime = M.seekTo; } catch (e) { /* 忽略 */ } M.seekTo = 0; }
      posState(true);
    });
    el.addEventListener('timeupdate', () => { if (M.audioOn) posState(false); });

    function playAudio(it, pos) {
      haltVideo();
      M.view = 'audio';
      M.audioOn = true;
      M.state = 'loading';
      hideTap();
      render('載入中…');
      const src = new URL(it.audio, location.href).href;
      M.seekTo = pos > 1 ? pos : 0;
      if (el.src !== src) el.src = src;
      else if (M.seekTo) { try { el.currentTime = M.seekTo; M.seekTo = 0; } catch (e) { /* 等 loadedmetadata */ } }
      applyVolume();
      setSession(it);
      let p;
      try { p = el.play(); } catch (e) { p = Promise.reject(e); }
      if (p && p.catch) {
        p.catch((e) => {
          if (!M.audioOn || cur() !== it) return;
          if (e && e.name === 'NotAllowedError') { M.state = 'paused'; render('瀏覽器要你先點一下'); showTap('play'); }
          else if (!(e && e.name === 'AbortError')) audioFailed(it);
        });
      }
    }
    function haltAudio() {
      if (!M.audioOn) return;
      M.audioOn = false;
      try { el.pause(); } catch (e) { /* 已停 */ }
      clearSession();
    }
    function releaseAudio() {               // 停止時放掉音訊連線（換回無聲音訊，<audio> 仍保持解鎖）
      haltAudio();
      try { if (SILENT && el.src !== SILENT) { el.src = SILENT; el.load(); } } catch (e) { /* 忽略 */ }
    }
    function audioFailed(it) {
      // 伺服器取不到音訊（例如機房 IP 被 YouTube 擋、優酷沒有音訊）：改用內嵌影片
      it.audioFailed = true;
      const pos = el.currentTime || 0;
      haltAudio();
      if (cur() === it) playVideo(it, pos > 1 ? pos : 0);
    }

    // ── 內嵌影片 ────────────────────────────────────────────────
    function loadApi() {
      if (window.YT && window.YT.Player) return Promise.resolve();
      if (!M.ytApi) {
        M.ytApi = new Promise((resolve, reject) => {
          const prev = window.onYouTubeIframeAPIReady;
          window.onYouTubeIframeAPIReady = () => { try { prev && prev(); } finally { resolve(); } };
          const s = document.createElement('script');
          s.src = 'https://www.youtube.com/iframe_api';
          s.async = true;
          s.onerror = () => { M.ytApi = null; reject(new Error('無法載入 YouTube')); };
          document.head.appendChild(s);
          setTimeout(() => { if (!(window.YT && window.YT.Player)) { M.ytApi = null; reject(new Error('載入 YouTube 逾時')); } }, 15000);
        });
      }
      return M.ytApi;
    }
    function ytFrame() { return document.getElementById('cl-yt'); }
    function haltVideo() {
      clearTimeout(M.kick);
      clearTimeout(M.endTimer);
      hideTap();
      if (M.yt && M.ytReady) { try { M.yt.stopVideo(); } catch (e) { /* 播放器已移除 */ } }
      if (frame.getAttribute('src')) { frame.removeAttribute('src'); }
      frame.hidden = true;
      wake.set('video', false);
    }
    function playVideo(it, pos) {
      haltAudio();
      M.view = 'video';
      M.state = 'loading';
      hideTap();
      render('載入中…');
      if (it.platform === 'youtube') playYouTube(it, pos);
      else playFrame(it, pos);
    }
    async function playYouTube(it, pos) {
      frame.hidden = true;
      if (frame.getAttribute('src')) frame.removeAttribute('src');
      const yf = ytFrame();
      if (yf) yf.hidden = false;
      try { await loadApi(); } catch (e) { if (cur() === it && M.view === 'video') fail(-1); return; }
      if (cur() !== it || M.view !== 'video' || !M.want) return;
      M.ytMuted = false;
      M.ytStart = Math.floor(pos || 0);
      if (!M.yt) {
        M.yt = new YT.Player('cl-yt', {
          width: '100%', height: '100%', videoId: it.id,
          playerVars: { autoplay: 1, playsinline: 1, rel: 0, controls: 1, fs: 1, iv_load_policy: 3, start: M.ytStart },
          events: {
            onReady: () => {
              M.ytReady = true;
              applyVolume();
              const c = cur();
              if (!M.want || M.view !== 'video' || !c || c.platform !== 'youtube') return;
              let id = '';
              try { id = (M.yt.getVideoData() || {}).video_id || ''; } catch (e) { /* 舊版 */ }
              try { if (id && id !== c.id) M.yt.loadVideoById({ videoId: c.id, startSeconds: M.ytStart }); else M.yt.playVideo(); } catch (e) { /* 忽略 */ }
            },
            onStateChange: (e) => ytState(e.data),
            onError: (e) => ytError(e.data),
            onAutoplayBlocked: () => blocked(),
          },
        });
      } else if (M.ytReady) {
        applyVolume();
        try { M.yt.loadVideoById({ videoId: it.id, startSeconds: M.ytStart }); } catch (e) { /* 忽略 */ }
      }
      clearTimeout(M.kick);
      M.kick = setTimeout(() => {           // 幾秒內沒開始播：當成瀏覽器擋了自動播放
        if (M.want && M.view === 'video' && cur() === it && M.state !== 'playing') blocked();
      }, 4500);
    }
    function ytState(s) {
      const PS = window.YT.PlayerState;
      const it = cur();
      if (M.view !== 'video' || !it || it.platform !== 'youtube') {       // 已經換成別的播放方式：不要讓它在背景出聲
        if (s === PS.PLAYING) { try { M.yt.stopVideo(); } catch (e) { /* 忽略 */ } }
        return;
      }
      if (s === PS.PLAYING) {
        clearTimeout(M.kick);
        M.state = 'playing';
        if (M.ytMuted) showTap('unmute'); else hideTap();
        render(M.ytMuted ? '靜音播放中' : (M.note || '播放中'));
        report('playing');
        wake.set('video', true);
      } else if (s === PS.PAUSED) {
        if (M.state === 'loading') return;   // 被擋自動播放時也會停在這裡，交給 blocked() 處理
        M.state = 'paused';
        render('已暫停');
        report('paused');
        wake.set('video', false);
      } else if (s === PS.ENDED) {
        finish();
      } else if (s === PS.BUFFERING) {
        if (M.state !== 'paused') render('緩衝中…');
      }
    }
    function ytError(code) {
      // 101／150：不允許嵌入；100：影片不存在；其他錯誤也換下一個候選試試
      if (M.idx + 1 < M.items.length) { M.idx++; start(0); return; }
      fail(+code || 0);
    }
    function blocked() {
      const it = cur();
      if (!it || M.view !== 'video' || M.blockedFor === it || (M.state === 'playing' && !M.ytMuted)) return;
      M.blockedFor = it;
      if (!M.forceVideo && it.audio && !it.audioFailed && M.unlocked) {   // 改用只有聲音（<audio> 已經解鎖，可以自動出聲）
        M.mode = 'audio';
        playAudio(it, videoTime());
        M.note = '瀏覽器不讓影片自動出聲，先只播放聲音';
        volUI();
        return;
      }
      if (it.platform === 'youtube' && M.yt && M.ytReady) {   // 先靜音播放，再請使用者點一下開聲音
        M.ytMuted = true;
        try { M.yt.mute(); M.yt.playVideo(); } catch (e) { /* 忽略 */ }
        showTap('unmute');
        setTimeout(() => { if (cur() === it && M.view === 'video' && M.state !== 'playing') showTap('play'); }, 2500);
        return;
      }
      showTap('play');
    }
    function playFrame(it, pos) {
      // Bilibili／優酷：一般的內嵌網頁（沒有控制介面可用），暫停＝先卸載、記住時間；有片長就時間到當成播完
      if (M.yt && M.ytReady) { try { M.yt.stopVideo(); } catch (e) { /* 忽略 */ } }
      const yf = ytFrame();
      if (yf) yf.hidden = true;
      if (!it.embed) { fail(0); return; }
      let src = it.embed;
      if (pos > 1 && it.platform === 'bilibili') src += `&t=${Math.floor(pos)}`;
      frame.hidden = false;
      frame.src = src;
      M.frameOffset = pos || 0;
      M.frameAt = performance.now();
      M.state = 'playing';
      render('播放中・沒有聲音的話請點一下影片');
      report('playing');
      wake.set('video', true);
      clearTimeout(M.endTimer);
      if (it.duration) {
        M.endTimer = setTimeout(() => { if (cur() === it && M.view === 'video' && M.state === 'playing') finish(); },
          Math.max(10, it.duration - (pos || 0) + 8) * 1000);
      }
    }
    function frameTime() { return M.state === 'playing' ? M.frameOffset + (performance.now() - M.frameAt) / 1000 : M.frameOffset; }
    function videoTime() {
      const it = cur();
      if (!it) return 0;
      if (it.platform === 'youtube') { try { return (M.yt && M.ytReady && M.yt.getCurrentTime()) || 0; } catch (e) { return 0; } }
      return frameTime();
    }

    // ── 播放流程 ────────────────────────────────────────────────
    function start(pos) {
      const it = cur();
      if (!it) { fail(0); return; }
      M.want = true;
      if (M.mode === 'audio' && it.audio && !it.audioFailed) playAudio(it, pos);
      else playVideo(it, pos);
    }
    function play(m) {
      const platform = NAMES[m.platform] ? m.platform : 'youtube';
      let items = Array.isArray(m.items) && m.items.length ? m.items
        : (Array.isArray(m.candidates) ? m.candidates : []).map((id) => ({ id, title: m.title, thumb: `https://i.ytimg.com/vi/${id}/hqdefault.jpg` }));
      items = items.filter((x) => x && x.id).map((x) => ({ ...x, platform }));
      haltAll();
      M.items = items;
      M.idx = 0;
      M.platform = platform;
      M.title = m.title || (items[0] && items[0].title) || '';
      M.note = m.note || '';
      M.mode = m.mode === 'audio' || m.mode === 'video' ? m.mode : (deviceInfo().audio_first ? 'audio' : 'video');
      M.state = '';
      M.lastSent = '';
      M.blockedFor = null;
      M.forceVideo = false;
      if (!items.length) { report('error', { code: 0 }); return; }
      start(0);
    }
    function pause() {
      const it = cur();
      if (!it || !M.state || M.state === 'ended') return;
      M.want = false;
      if (M.view === 'audio') { try { el.pause(); } catch (e) { /* 已停 */ } return; }
      if (it.platform === 'youtube') {
        if (M.yt && M.ytReady) { try { M.yt.pauseVideo(); } catch (e) { /* 忽略 */ } }
        if (M.state === 'loading') { M.state = 'paused'; render('已暫停'); report('paused'); }
        return;
      }
      M.frameOffset = frameTime();
      clearTimeout(M.endTimer);
      frame.removeAttribute('src');
      M.state = 'paused';
      render('已暫停');
      report('paused');
      wake.set('video', false);
    }
    function resume() {
      const it = cur();
      if (!it || !M.state || M.state === 'ended') return;
      M.want = true;
      render();
      if (M.view === 'audio') {
        let p;
        try { p = el.play(); } catch (e) { p = null; }
        if (p && p.catch) p.catch((e) => { if (e && e.name === 'NotAllowedError') showTap('play'); });
      } else if (it.platform === 'youtube') {
        if (M.yt && M.ytReady) { try { M.yt.playVideo(); } catch (e) { /* 忽略 */ } } else start(videoTime());
      } else playFrame(it, M.frameOffset);
    }
    function toggle() { if (M.state === 'playing') pause(); else resume(); }
    function next() { if (M.idx + 1 < M.items.length) { M.idx++; M.blockedFor = null; start(0); } }
    function haltAll() {
      clearTimeout(M.kick);
      clearTimeout(M.endTimer);
      releaseAudio();
      haltVideo();
      hideTap();
    }
    function finish() {                     // 播完：收起卡片
      haltAll();
      M.state = 'ended';
      M.want = false;
      hide();
      report('ended');
    }
    function fail(code) {
      haltAll();
      M.state = 'error';
      M.want = false;
      hide();
      report('error', { code });           // 伺服器會改用下一個平台，或告訴使用者不能播
    }
    function stop(reportIt, kind = 'ended') {
      const was = ['playing', 'paused', 'loading'].includes(M.state);
      haltAll();
      M.state = '';
      M.want = false;
      hide();
      if (reportIt && was) report(kind);
    }
    function close() { stop(true, 'closed'); }
    function switchView() {
      const it = cur();
      if (!it) return;
      M.want = true;
      // 使用者自己選的播放方式：之後影片被擋也不再自動改回只有聲音
      if (M.view === 'audio') { const pos = el.currentTime || 0; M.mode = 'video'; M.forceVideo = true; M.blockedFor = null; playVideo(it, pos); }
      else if (it.audio && !it.audioFailed) { const pos = videoTime(); M.mode = 'audio'; M.forceVideo = false; playAudio(it, pos); }
    }

    // ── 卡片上的按鈕 ─────────────────────────────────────────────
    card.addEventListener('click', (e) => {
      const b = e.target.closest('[data-m]');
      if (!b) return;
      const k = b.dataset.m;
      if (k === 'close') close();
      else if (k === 'toggle') toggle();
      else if (k === 'stop') stop(true);
      else if (k === 'view') switchView();
      else if (k === 'vup') { d.setVolume('up'); unmuteVideo(); }
      else if (k === 'vdown') d.setVolume('down');
    });
    range.addEventListener('input', () => { d.setVolume('set', +range.value, true); });
    range.addEventListener('change', () => { d.setVolume('set', +range.value, true); unmuteVideo(); });
    function unmuteVideo() {                // 使用者在卡片上點了東西（手勢）：順便試著把靜音播放中的影片打開聲音
      if (!M.ytMuted || !M.yt || !M.ytReady) return;
      M.ytMuted = false;
      try { M.yt.unMute(); } catch (e) { /* 忽略 */ }
      applyVolume();
      if (M.tapKind === 'unmute') hideTap();
    }
    tap.addEventListener('click', () => {
      const it = cur();
      const kind = M.tapKind;
      hideTap();
      unlock();
      if (!it) return;
      if (M.view === 'audio') {
        let p;
        try { p = el.play(); } catch (e) { p = null; }
        if (p && p.catch) p.catch(() => { audioFailed(it); });
        return;
      }
      if (it.platform === 'youtube' && M.yt && M.ytReady) {
        M.ytMuted = false;
        try { M.yt.unMute(); applyVolume(); M.yt.playVideo(); } catch (e) { /* 忽略 */ }
        setTimeout(() => {
          let bad = M.state !== 'playing';
          try { bad = bad || M.yt.isMuted(); } catch (e) { /* 忽略 */ }
          if (bad && cur() === it) render(kind === 'unmute' ? '請點影片上的喇叭圖示開啟聲音' : '請直接點影片上的播放鍵');
        }, 1500);
      } else if (it.platform !== 'youtube') {
        playFrame(it, frameTime());
      }
    });

    // 手機切到背景時，瀏覽器會停掉內嵌影片：有音訊就改用 <audio> 從同一個位置接著播（長駐）
    document.addEventListener('visibilitychange', () => {
      wake.sync();
      if (!document.hidden || !MOBILE) return;
      const it = cur();
      if (M.view === 'video' && M.state === 'playing' && it && it.audio && !it.audioFailed) {
        M.mode = 'audio';
        playAudio(it, videoTime());
      }
    });

    return {
      handle(m) {
        if (m.op === 'play') { play(m); return; }
        if (!cur() || !M.state || M.state === 'ended' || M.state === 'error') return;
        if (m.op === 'pause') pause();
        else if (m.op === 'resume') resume();
        else if (m.op === 'stop') stop(false);
      },
      stop: (reportIt) => stop(reportIt),
      applyVolume,
      volumeNote: volNote,
      unlock,
      info: deviceInfo,
      resync() {                            // 重新連線後：告訴伺服器音樂還在播（之後的控制才會送到這個連線）
        M.lastSent = '';
        if (M.state === 'playing' || M.state === 'paused') report(M.state);
      },
      get state() { return M.state; },
    };
  }

  window.CloudMedia = { create, info: deviceInfo, MOBILE, IOS };
})();
