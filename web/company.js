// 小賈維斯雲端版：主畫面右下角的公司官網按鈕（小太陽 AI）。換網址或文字改這裡就好；登入頁的官網卡片在 login.html。
// 位置：電腦在右下角；有麥克風提示條又是窄螢幕時往上移；手機在下方置中；播放卡出現時讓位（播放卡也在右下角）。
(() => {
  'use strict';
  const JOBS = window.JOBS;
  if (JOBS && JOBS.demo) return;
  const SITE = 'https://sunai-j7q8bw37.manus.space/';
  const SUN = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4.3" fill="currentColor"/>'
    + '<path d="M12 2.6v2.3M12 19.1v2.3M2.6 12h2.3M19.1 12h2.3M5.4 5.4l1.6 1.6M17 17l1.6 1.6M5.4 18.6 7 17M17 7l1.6-1.6" '
    + 'stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none"/></svg>';

  document.head.insertAdjacentHTML('beforeend', `<style>
    #cl-company { position: fixed; z-index: 85; right: max(14px, env(safe-area-inset-right)); bottom: max(14px, env(safe-area-inset-bottom));
      display: flex; align-items: center; gap: 10px; padding: 7px 20px 7px 7px; border-radius: 999px; text-decoration: none; white-space: nowrap;
      background: linear-gradient(135deg, rgba(255, 249, 240, .98), rgba(255, 222, 182, .97)); border: 2px solid #fff;
      box-shadow: 0 12px 28px rgba(200, 120, 40, .22), 0 2px 6px rgba(70, 100, 150, .12); font-family: var(--font, sans-serif);
      font-size: 17px; font-weight: 900; letter-spacing: 1px; color: #3d2400; transition: transform .15s ease, filter .15s ease; }
    #cl-company:hover { filter: brightness(1.03); transform: translateY(-2px); }
    #cl-company:focus-visible { outline: 3px solid rgba(240, 140, 30, .55); outline-offset: 2px; }
    #cl-company .cl-co-sun { width: 42px; height: 42px; flex: none; border-radius: 50%; display: grid; place-items: center;
      background: #1d2433; color: #f39a2b; }
    #cl-company .cl-co-sun svg { width: 27px; height: 27px; display: block; }
    #cl-company .cl-co-go { color: #d9730d; font-size: 18px; }
    body:has(#cl-music:not([hidden])) #cl-company { display: none; }
    @media (max-width: 1100px) { body.cl-has-micbar #cl-company { bottom: 74px; } }
    @media (max-width: 640px) {
      #cl-company { right: auto; left: 50%; transform: translateX(-50%); font-size: 15.5px; padding: 6px 16px 6px 6px; }
      #cl-company .cl-co-sun { width: 36px; height: 36px; }
      #cl-company .cl-co-sun svg { width: 23px; height: 23px; }
      #cl-company:hover { transform: translateX(-50%); }
    }
  </style>`);

  const a = document.createElement('a');
  a.id = 'cl-company';
  a.className = 'noact';
  a.href = SITE;
  a.target = '_blank';
  a.rel = 'noopener';
  a.title = '小太陽 AI 官方網站（在新分頁開啟）';
  a.setAttribute('aria-label', '小太陽 AI 官方網站（在新分頁開啟）');
  a.innerHTML = `<span class="cl-co-sun">${SUN}</span><span>小太陽 AI 官網</span><span class="cl-co-go" aria-hidden="true">↗</span>`;
  document.body.appendChild(a);
})();
