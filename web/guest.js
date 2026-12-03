// 小賈維斯雲端版：免註冊體驗（訪客帳號）的提示條與「註冊」提醒。
// 剩餘次數由伺服器計算（cloud/session.py _handle），這裡只負責顯示：GET /api/me 取得初始值，之後 WebSocket 送 {"t": "guest", ...}。
(() => {
  'use strict';
  const JOBS = window.JOBS, C = window.Cloud;
  if (!C || (JOBS && JOBS.demo)) return;
  const REGISTER = '/login.html#register';

  document.head.insertAdjacentHTML('beforeend', `<style>
    #cl-guest { position: fixed; z-index: 95; left: max(14px, env(safe-area-inset-left)); bottom: max(14px, env(safe-area-inset-bottom));
      display: flex; align-items: center; gap: 10px; max-width: calc(100vw - 28px); padding: 7px 8px 7px 16px; border-radius: 999px;
      background: rgba(255, 249, 232, .96); border: 1.5px solid #fff; box-shadow: var(--shadow, 0 10px 24px rgba(70, 100, 150, .16));
      font-size: 15px; font-weight: 700; color: #6b4e12; }
    #cl-guest[hidden] { display: none; }
    #cl-guest .cl-guest-txt { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    #cl-guest b { color: #b45f06; font-size: 17px; margin: 0 2px; }
    #cl-guest.out { background: rgba(255, 236, 232, .97); color: #8a2f22; }
    body.cl-has-micbar #cl-guest { bottom: 74px; }
    @media (max-width: 640px) {
      #cl-guest { left: 50%; transform: translateX(-50%); bottom: auto; top: max(10px, env(safe-area-inset-top)); font-size: 14px; }
      body.cl-has-micbar #cl-guest { bottom: auto; }
      body.cl-guest-on #cl-toasts { top: 64px; }
    }
  </style>`);
  const bar = document.createElement('div');
  bar.id = 'cl-guest';
  bar.className = 'noact';
  bar.hidden = true;
  bar.setAttribute('role', 'status');
  bar.innerHTML = '<span class="cl-guest-txt"></span><button class="cl-btn small primary" type="button">註冊</button>';
  document.body.appendChild(bar);
  bar.querySelector('button').addEventListener('click', () => { location.href = REGISTER; });

  let guest = false, remaining = null, asked = false;

  function render() {
    bar.hidden = !guest;
    document.body.classList.toggle('cl-guest-on', guest);
    if (!guest) return;
    const left = Math.max(0, Number(remaining) || 0);
    bar.classList.toggle('out', left === 0);
    bar.querySelector('.cl-guest-txt').innerHTML = left > 0
      ? `體驗模式：還可以對話 <b>${left}</b> 次`
      : '體驗模式：免費對話已經用完了';
    bar.title = '免註冊體驗的帳號 24 小時後會自動刪除；註冊後設定和對話都會保留。';
  }

  function askRegister() {
    if (asked) return;
    asked = true;
    C.modal({
      title: '免費體驗已經用完了',
      html: '<p>註冊帳號（免費）就能繼續使用。現在註冊，體驗時的設定和對話都會保留到新帳號。</p>',
      buttons: [{ label: '稍後再說', value: false }, { label: '註冊帳號', cls: 'primary', value: true }],
    }).done.then((ok) => {
      asked = false;
      if (ok) location.href = REGISTER;
    });
  }

  C.on('guest', (m) => {
    if (m.guest === false) { guest = false; render(); return; }      // 已經轉成正式帳號
    guest = true;
    if (m.remaining != null) remaining = m.remaining;
    render();
    if (m.exhausted) setTimeout(askRegister, 1200);                    // 先讓「體驗已經用完了」的回覆顯示出來
    else C.toast(remaining > 0 ? `體驗模式：還可以對話 ${remaining} 次` : '這是最後一次免費對話了，註冊就能繼續使用。', 3500);   // 設定頁開著時提示條被蓋住，用提示訊息告訴他
  });

  fetch('/api/me', { credentials: 'same-origin' }).then((r) => (r.ok ? r.json() : null)).then((me) => {
    if (!me || !me.guest) return;
    guest = true;
    remaining = me.remaining;
    render();
  }).catch(() => {});
})();
