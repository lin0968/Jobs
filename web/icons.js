// Ssun JOBS 介面用的圖示（內嵌 SVG，不連網）。配色對照設計稿：功能卡用柔和的藍、紫、棕、綠，資訊用藍色系。
const ICONS = {
  // ── 頂列 ──
  wifi: `<svg viewBox="0 0 48 36"><g fill="none" stroke="currentColor" stroke-width="4.5" stroke-linecap="round">
    <path d="M5 13 Q24 -3 43 13"/><path d="M12 20 Q24 9 36 20"/><path d="M19 27 Q24 23 29 27"/></g>
    <circle cx="24" cy="32" r="3.2" fill="currentColor"/></svg>`,
  wifiOff: `<svg viewBox="0 0 48 36"><g fill="none" stroke="currentColor" stroke-width="4.5" stroke-linecap="round" opacity=".45">
    <path d="M5 13 Q24 -3 43 13"/><path d="M12 20 Q24 9 36 20"/><path d="M19 27 Q24 23 29 27"/></g>
    <path d="M8 4 L40 34" stroke="#d65a5a" stroke-width="4.5" stroke-linecap="round"/></svg>`,
  battery: (pct, charging) => `<svg viewBox="0 0 58 30"><rect x="2" y="3" width="48" height="24" rx="6" fill="none" stroke="currentColor" stroke-width="3.5"/>
    <rect x="52" y="10" width="4" height="10" rx="1.5" fill="currentColor"/>
    <rect x="6.5" y="7.5" width="${Math.max(3, 39 * pct / 100)}" height="15" rx="3" fill="${pct <= 20 ? '#e06b5b' : '#5cc46a'}"/>
    ${charging ? '<path d="M27 6 L20 16 H27 L24 25 L33 13 H26 Z" fill="#fff" stroke="#3d7d4a" stroke-width="1.2"/>' : ''}</svg>`,
  gear: `<svg viewBox="0 0 64 64"><g fill="none" stroke="currentColor" stroke-width="4.6" stroke-linejoin="round">
    <path d="M27.2 6h9.6l1.6 7.1a20 20 0 0 1 5.3 3.1l6.9-2.3 4.8 8.3-5.4 4.9a20 20 0 0 1 0 6.2l5.4 4.9-4.8 8.3-6.9-2.3a20 20 0 0 1-5.3 3.1L36.8 58h-9.6l-1.6-7.1a20 20 0 0 1-5.3-3.1l-6.9 2.3-4.8-8.3 5.4-4.9a20 20 0 0 1 0-6.2l-5.4-4.9 4.8-8.3 6.9 2.3a20 20 0 0 1 5.3-3.1z"/>
    <circle cx="32" cy="32" r="8.5"/></g></svg>`,

  // ── 四大功能 ──
  camera: `<svg viewBox="0 0 120 72"><defs><linearGradient id="cg" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="#dbe8f8"/><stop offset="1" stop-color="#b9cfee"/></linearGradient></defs>
    <rect x="5" y="6" width="80" height="60" rx="13" fill="url(#cg)" stroke="#5d84b6" stroke-width="5"/>
    <path d="M88 26 L114 12 V60 L88 46 Z" fill="#c6d8f1" stroke="#5d84b6" stroke-width="5" stroke-linejoin="round"/></svg>`,
  cloudUp: `<svg viewBox="0 0 120 80"><defs><linearGradient id="ug" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="#eadff8"/><stop offset="1" stop-color="#cbb8ec"/></linearGradient></defs>
    <path d="M30 70 H92 A22 22 0 0 0 95 27 A30 30 0 0 0 39 21 A24 24 0 0 0 30 70 Z" fill="url(#ug)" stroke="#8b6dbd" stroke-width="5" stroke-linejoin="round"/>
    <path d="M60 60 V33 M48 44 L60 32 L72 44" fill="none" stroke="#8b6dbd" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
  briefcase: `<svg viewBox="0 0 110 86"><defs><linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="#f3dfc3"/><stop offset="1" stop-color="#dcbb90"/></linearGradient></defs>
    <path d="M38 22 V13 a6 6 0 0 1 6-6 h22 a6 6 0 0 1 6 6 V22" fill="none" stroke="#9a7651" stroke-width="5"/>
    <rect x="6" y="22" width="98" height="58" rx="12" fill="url(#bg)" stroke="#9a7651" stroke-width="5"/>
    <path d="M6 44 H104" stroke="#9a7651" stroke-width="4"/><rect x="47" y="38" width="16" height="12" rx="3" fill="#f6e6cf" stroke="#9a7651" stroke-width="3.5"/></svg>`,
  house: `<svg viewBox="0 0 96 88"><path d="M10 42 L48 8 L86 42" fill="none" stroke="#5c977e" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>
    <path d="M20 36 V80 H76 V36" fill="#e3f0ea" stroke="#5c977e" stroke-width="6" stroke-linejoin="round"/>
    <path d="M38 80 V58 a10 10 0 0 1 20 0 V80" fill="#cfe5da" stroke="#5c977e" stroke-width="5.5"/></svg>`,

  // ── 天氣與資訊 ──
  pin: `<svg viewBox="0 0 40 52"><path d="M20 50 C20 50 4 30 4 19 a16 16 0 0 1 32 0 C36 30 20 50 20 50 Z" fill="#5f8fd8"/><circle cx="20" cy="19" r="6.5" fill="#fff"/></svg>`,
  umbrella: `<svg viewBox="0 0 48 48"><path d="M4 22 A20 18 0 0 1 44 22 Q38 18 33 22 Q28 18 24 22 Q20 18 15 22 Q10 18 4 22 Z" fill="#5f8fd8"/>
    <path d="M24 22 V39 a4 4 0 0 1-8 0" fill="none" stroke="#3f6fb8" stroke-width="3.2" stroke-linecap="round"/></svg>`,
  wind: `<svg viewBox="0 0 52 40"><g fill="none" stroke="#5f8fd8" stroke-width="4" stroke-linecap="round">
    <path d="M4 14 H34 a7 7 0 1 0 -7 -7"/><path d="M4 22 H44 a6 6 0 1 1 -6 6"/><path d="M4 30 H26"/></g></svg>`,
  drop: `<svg viewBox="0 0 36 48"><path d="M18 4 C18 4 5 21 5 30 a13 13 0 0 0 26 0 C31 21 18 4 18 4 Z" fill="none" stroke="#5f8fd8" stroke-width="4.2"/></svg>`,
  sun: `<svg viewBox="0 0 160 120"><defs><radialGradient id="sg" cx=".4" cy=".35"><stop offset="0" stop-color="#ffe98a"/><stop offset="1" stop-color="#f4b62a"/></radialGradient></defs>
    <circle cx="80" cy="60" r="44" fill="url(#sg)"/></svg>`,
  partly: `<svg viewBox="0 0 160 120"><defs><radialGradient id="pg" cx=".4" cy=".35"><stop offset="0" stop-color="#ffe98a"/><stop offset="1" stop-color="#f4b62a"/></radialGradient>
    <linearGradient id="pc" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#cfe0f6"/></linearGradient></defs>
    <circle cx="70" cy="44" r="36" fill="url(#pg)"/>
    <path d="M42 108 H130 a22 22 0 0 0 0-44 a30 30 0 0 0 -56 -6 a24 24 0 0 0 -32 50 Z" fill="url(#pc)" stroke="#b9cfee" stroke-width="2"/></svg>`,
  cloud: `<svg viewBox="0 0 160 120"><defs><linearGradient id="cc" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#c3d3ea"/></linearGradient></defs>
    <path d="M36 98 H128 a24 24 0 0 0 0-48 a32 32 0 0 0 -60 -8 a26 26 0 0 0 -32 56 Z" fill="url(#cc)" stroke="#aac0e0" stroke-width="2"/></svg>`,
  rain: `<svg viewBox="0 0 160 120"><path d="M36 76 H128 a22 22 0 0 0 0-44 a30 30 0 0 0 -56 -8 a24 24 0 0 0 -36 52 Z" fill="#dfe8f5" stroke="#9fb6d8" stroke-width="2"/>
    <g stroke="#5f8fd8" stroke-width="6" stroke-linecap="round"><path d="M58 88 L52 104"/><path d="M82 88 L76 104"/><path d="M106 88 L100 104"/></g></svg>`,
  storm: `<svg viewBox="0 0 160 120"><path d="M36 72 H128 a22 22 0 0 0 0-44 a30 30 0 0 0 -56 -8 a24 24 0 0 0 -36 52 Z" fill="#cdd8e8" stroke="#91a7c8" stroke-width="2"/>
    <path d="M84 76 L70 98 H84 L76 116 L100 90 H86 L94 76 Z" fill="#f4b62a"/></svg>`,
  fog: `<svg viewBox="0 0 160 120"><g stroke="#9fb6d8" stroke-width="8" stroke-linecap="round"><path d="M30 48 H130"/><path d="M42 68 H118"/><path d="M30 88 H130"/></g></svg>`,
  snow: `<svg viewBox="0 0 160 120"><path d="M36 72 H128 a22 22 0 0 0 0-44 a30 30 0 0 0 -56 -8 a24 24 0 0 0 -36 52 Z" fill="#eef3fa" stroke="#aac0e0" stroke-width="2"/>
    <g fill="#7fa6dd"><circle cx="58" cy="94" r="6"/><circle cx="82" cy="104" r="6"/><circle cx="106" cy="94" r="6"/></g></svg>`,

  // ── 任務 ──
  check: `<svg viewBox="0 0 64 64"><defs><linearGradient id="kg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#6fd38a"/><stop offset="1" stop-color="#2f9e57"/></linearGradient></defs>
    <circle cx="32" cy="32" r="29" fill="url(#kg)"/><path d="M18 33 L28 43 L47 22" fill="none" stroke="#fff" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
  checkBig: `<svg viewBox="0 0 64 64"><path d="M13 34 L27 47 L52 18" fill="none" stroke="#3aa765" stroke-width="9" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
  alarm: `<svg viewBox="0 0 96 96"><g fill="none" stroke="#3f74c4" stroke-width="6" stroke-linecap="round">
    <circle cx="48" cy="52" r="30" fill="#eaf2fd"/><path d="M48 34 V52 L60 60"/><path d="M14 24 L26 13"/><path d="M82 24 L70 13"/><path d="M28 82 L22 90"/><path d="M68 82 L74 90"/></g>
    <g fill="none" stroke="#7fa6dd" stroke-width="4" stroke-linecap="round"><path d="M6 44 a14 14 0 0 0 0 16"/><path d="M90 44 a14 14 0 0 1 0 16"/></g></svg>`,
  calendar: `<svg viewBox="0 0 40 40"><g fill="none" stroke="#4a5b72" stroke-width="3.4"><rect x="5" y="8" width="30" height="27" rx="5"/><path d="M5 16 H35 M13 4 V11 M27 4 V11"/></g>
    <g fill="#4a5b72"><rect x="11" y="21" width="5" height="4" rx="1"/><rect x="19" y="21" width="5" height="4" rx="1"/><rect x="11" y="28" width="5" height="4" rx="1"/></g></svg>`,
  snowflake: `<svg viewBox="0 0 40 40"><g stroke="#3f74c4" stroke-width="3.4" stroke-linecap="round"><path d="M20 3 V37 M5 11.5 L35 28.5 M5 28.5 L35 11.5"/>
    <path d="M15 6 L20 10 L25 6 M15 34 L20 30 L25 34"/></g></svg>`,
  fan: `<svg viewBox="0 0 40 40"><g fill="#3f74c4"><path d="M20 20 C12 18 9 10 15 6 C20 3 24 10 20 20 Z"/><path d="M20 20 C22 12 30 9 34 15 C37 20 30 24 20 20 Z" opacity=".8"/>
    <path d="M20 20 C28 22 31 30 25 34 C20 37 16 30 20 20 Z" opacity=".65"/><path d="M20 20 C18 28 10 31 6 25 C3 20 10 16 20 20 Z" opacity=".5"/></g><circle cx="20" cy="20" r="3.5" fill="#fff"/></svg>`,
  ac: `<svg viewBox="0 0 220 150"><defs><linearGradient id="ag" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#dfe7f2"/></linearGradient>
    <linearGradient id="af" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#8fc0ff" stop-opacity=".9"/><stop offset="1" stop-color="#8fc0ff" stop-opacity="0"/></linearGradient></defs>
    <rect x="10" y="12" width="200" height="66" rx="18" fill="url(#ag)" stroke="#c9d6e8" stroke-width="2.5"/>
    <path d="M24 64 H196" stroke="#b7c6dc" stroke-width="3"/><path d="M30 72 H190" stroke="#d2dcea" stroke-width="3"/>
    <g stroke="#4d8ae0" stroke-width="4" stroke-linecap="round"><path d="M110 24 V54 M97 31 L123 47 M97 47 L123 31"/></g>
    <g class="airflow" fill="url(#af)"><path d="M40 84 L30 140 H52 L56 84 Z"/><path d="M76 84 L72 146 H94 L92 84 Z"/><path d="M112 84 L114 146 H136 L128 84 Z"/><path d="M148 84 L156 140 H178 L164 84 Z"/></g></svg>`,
  acOffline: `<svg viewBox="0 0 220 150"><rect x="10" y="12" width="200" height="66" rx="18" fill="#f7f9fc" stroke="#c9d6e8" stroke-width="2.5"/>
    <path d="M24 64 H196" stroke="#b7c6dc" stroke-width="3"/>
    <g stroke="#4d8ae0" stroke-width="4" stroke-linecap="round"><path d="M110 24 V54 M97 31 L123 47 M97 47 L123 31"/></g>
    <g fill="#8fc0ff" opacity=".35"><path d="M50 84 L40 136 H62 L66 84 Z"/><path d="M90 84 L86 142 H108 L106 84 Z"/></g>
    <g fill="none" stroke="#4a5b72" stroke-width="5" stroke-linecap="round"><path d="M150 118 Q170 100 190 118"/><path d="M158 128 Q170 118 182 128"/></g>
    <circle cx="170" cy="138" r="4" fill="#4a5b72"/><circle cx="196" cy="132" r="13" fill="#e2504a"/><path d="M190 126 L202 138 M202 126 L190 138" stroke="#fff" stroke-width="3.4" stroke-linecap="round"/></svg>`,
  homePower: `<svg viewBox="0 0 240 170"><g fill="none" stroke="#3f74c4" stroke-width="7" stroke-linecap="round" stroke-linejoin="round">
    <path d="M78 92 L120 56 L162 92"/><path d="M88 84 V136 H152 V84"/><path d="M120 92 V108"/><path d="M108 98 a16 16 0 1 0 24 0"/></g>
    <rect x="70" y="16" width="44" height="18" rx="5" fill="#fff" stroke="#b9c9df" stroke-width="2.5"/><path d="M76 28 H108" stroke="#d0dbea" stroke-width="2"/>
    <path d="M150 34 L162 14 L174 34 Z" fill="#7c8da6"/><path d="M162 34 V44" stroke="#7c8da6" stroke-width="3"/>
    <rect x="10" y="78" width="46" height="32" rx="4" fill="#cfe1f8" stroke="#6f8fb8" stroke-width="3"/><path d="M26 116 H40" stroke="#6f8fb8" stroke-width="3"/>
    <rect x="38" y="128" width="30" height="34" rx="5" fill="#fff" stroke="#b9c9df" stroke-width="2.5"/><circle cx="53" cy="147" r="8" fill="#cfe1f8" stroke="#6f8fb8" stroke-width="2.5"/>
    <circle cx="200" cy="86" r="20" fill="#fff" stroke="#b9c9df" stroke-width="2.5"/>
    <path d="M200 86 l-9 -10 M200 86 l13 -4 M200 86 l-4 13" stroke="#6f8fb8" stroke-width="4" stroke-linecap="round"/>
    <rect x="174" y="132" width="50" height="22" rx="6" fill="#fff" stroke="#b9c9df" stroke-width="2.5"/><circle cx="214" cy="143" r="3" fill="#5cc46a"/></svg>`,
  question: `<svg viewBox="0 0 64 64"><path d="M22 23 a10 10 0 1 1 15 8.5 c-3.5 2-5 4-5 8 V42" fill="none" stroke="#2f62b8" stroke-width="7" stroke-linecap="round"/>
    <circle cx="32" cy="52" r="4.5" fill="#2f62b8"/></svg>`,
  exclaim: `<svg viewBox="0 0 64 64"><path d="M26 8 h12 l-2 34 h-8 Z" fill="#f5a623" stroke="#f5a623" stroke-width="3" stroke-linejoin="round"/>
    <circle cx="32" cy="54" r="6.5" fill="#f29a1e"/></svg>`,
  refresh: `<svg viewBox="0 0 64 64"><g fill="none" stroke="#3f74c4" stroke-width="6.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M50 24 A20 20 0 0 0 14 26"/><path d="M50 12 V25 H37"/><path d="M14 40 A20 20 0 0 0 50 38"/><path d="M14 52 V39 H27"/></g></svg>`,
  doc: `<svg viewBox="0 0 48 60"><path d="M6 6 a4 4 0 0 1 4-4 H30 L42 14 V54 a4 4 0 0 1-4 4 H10 a4 4 0 0 1-4-4 Z" fill="#eaf2fd" stroke="#5f8fd8" stroke-width="4" stroke-linejoin="round"/>
    <path d="M30 2 V14 H42" fill="none" stroke="#5f8fd8" stroke-width="4" stroke-linejoin="round"/>
    <g stroke="#5f8fd8" stroke-width="4" stroke-linecap="round"><path d="M14 26 H34 M14 35 H34 M14 44 H26"/></g></svg>`,
  report: `<svg viewBox="0 0 48 56"><rect x="4" y="3" width="40" height="50" rx="6" fill="#eaf2fd" stroke="#5f8fd8" stroke-width="4"/>
    <g stroke="#5f8fd8" stroke-width="4" stroke-linecap="round"><path d="M13 13 H35"/><path d="M14 44 V34 M24 44 V26 M34 44 V31"/></g></svg>`,
  pencil: `<svg viewBox="0 0 48 48"><path d="M8 40 L10 30 L32 8 a5 5 0 0 1 7 7 L17 37 Z" fill="none" stroke="#3f74c4" stroke-width="4.2" stroke-linejoin="round"/>
    <path d="M28 12 L35 19" stroke="#3f74c4" stroke-width="4.2"/></svg>`,
  close: `<svg viewBox="0 0 40 40"><path d="M9 9 L31 31 M31 9 L9 31" stroke="currentColor" stroke-width="5.5" stroke-linecap="round"/></svg>`,
  closeCircle: `<svg viewBox="0 0 48 48"><circle cx="24" cy="24" r="21" fill="#7d8796"/><path d="M16 16 L32 32 M32 16 L16 32" stroke="#fff" stroke-width="5" stroke-linecap="round"/></svg>`,
  wave: `<svg viewBox="0 0 60 30"><g stroke="currentColor" stroke-width="3.2" stroke-linecap="round"><path d="M6 12 V18"/><path d="M14 8 V22"/><path d="M22 4 V26"/><path d="M30 10 V20"/><path d="M38 6 V24"/><path d="M46 11 V19"/><path d="M54 13 V17"/></g></svg>`,
  bell: `<svg viewBox="0 0 64 64"><path d="M32 8 a4 4 0 0 1 4 4 v2 a16 16 0 0 1 12 16 v10 l5 7 H11 l5-7 V30 a16 16 0 0 1 12-16 v-2 a4 4 0 0 1 4-4 Z" fill="#ffd25a" stroke="#c98a12" stroke-width="3"/>
    <path d="M26 51 a6 6 0 0 0 12 0" fill="#c98a12"/></svg>`,
  light: `<svg viewBox="0 0 40 40"><path d="M20 4 a11 11 0 0 1 7 19.5 V29 H13 V23.5 A11 11 0 0 1 20 4 Z" fill="#ffe7a0" stroke="#3f74c4" stroke-width="3"/><path d="M14 33 H26 M16 37 H24" stroke="#3f74c4" stroke-width="3" stroke-linecap="round"/></svg>`,
  tv: `<svg viewBox="0 0 40 40"><rect x="4" y="7" width="32" height="22" rx="3" fill="#cfe1f8" stroke="#3f74c4" stroke-width="3"/><path d="M14 35 H26 M20 29 V35" stroke="#3f74c4" stroke-width="3" stroke-linecap="round"/></svg>`,
  // 附近美食：冒著熱氣的碗和筷子（清單標題、查詢失敗畫面）
  dish: `<svg viewBox="0 0 220 150"><defs><linearGradient id="dsg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#d9e5f6"/></linearGradient></defs>
    <g fill="none" stroke="#9fb6d8" stroke-width="6" stroke-linecap="round"><path d="M72 52 c-10-10 10-18 0-32"/><path d="M100 48 c-10-10 10-18 0-32"/></g>
    <g stroke="#c98a12" stroke-width="7" stroke-linecap="round"><path d="M176 10 L118 66"/><path d="M196 22 L130 70"/></g>
    <path d="M26 70 H194 a84 64 0 0 1 -168 0 Z" fill="url(#dsg)" stroke="#3f74c4" stroke-width="6" stroke-linejoin="round"/>
    <path d="M52 92 H168" stroke="#f5a623" stroke-width="6" stroke-linecap="round" opacity=".8"/>
    <path d="M84 142 H136" stroke="#3f74c4" stroke-width="7" stroke-linecap="round"/></svg>`,
};

// 天氣代碼對應的圖示名稱（後端會直接給 icon 名稱，這裡只做保險）
function weatherIcon(name) { return ICONS[name] || ICONS.partly; }
