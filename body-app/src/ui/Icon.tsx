// 圖示庫：線條圖示（currentColor）＋少量彩色插圖（主畫面磚、天氣、冷氣、鬧鐘）。
// 全部內嵌 SVG，PWA 離線可用，不依賴外部字型或圖片。
import type { ReactNode } from "react";
import type { IconKey, InfoCard } from "../view/types";

type LineIconKey =
  | IconKey
  | "gear"
  | "link"
  | "battery"
  | "check"
  | "x"
  | "refresh"
  | "question"
  | "alert"
  | "keyboard"
  | "back";

const LINE: Record<LineIconKey, ReactNode> = {
  location: (
    <>
      <path d="M12 21s-7-6.2-7-11.5A7 7 0 0 1 19 9.5C19 14.8 12 21 12 21Z" fill="currentColor" stroke="none" />
      <circle cx="12" cy="9.5" r="2.6" fill="#fff" stroke="none" />
    </>
  ),
  rain: (
    <>
      <path d="M3 12a9 9 0 0 1 18 0Z" fill="currentColor" stroke="none" />
      <path d="M12 12v6.5a2 2 0 0 1-4 0" />
    </>
  ),
  wind: <path d="M3 9h11a3 3 0 1 0-3-3M3 13h15a3 3 0 1 1-3 3M3 17h7" />,
  humidity: <path d="M12 3.5s6 6.6 6 10.9a6 6 0 0 1-12 0C6 10.1 12 3.5 12 3.5Z" />,
  alarm: (
    <>
      <circle cx="12" cy="13" r="7" />
      <path d="M12 9.5V13l2.5 1.8M4.5 5.5l3-2.5M19.5 5.5l-3-2.5" />
    </>
  ),
  calendar: (
    <>
      <rect x="3.5" y="5" width="17" height="15" rx="2.5" />
      <path d="M3.5 10h17M8 3v4M16 3v4M8 14h2M14 14h2M8 17h2" />
    </>
  ),
  snowflake: <path d="M12 3v18M4.2 7.5l15.6 9M4.2 16.5l15.6-9M9.5 4.5 12 6.5l2.5-2M9.5 19.5 12 17.5l2.5 2" />,
  fan: (
    <>
      <circle cx="12" cy="12" r="1.8" />
      <path d="M12 10.2C11 6 13 3.5 15.5 4.5S16 9.5 12 10.2ZM13.6 12.9c3.6 2.3 3.5 5.5 1 6.4s-3.4-3.6-1-6.4ZM10.4 12.9c-4.1-1.3-5.2-4.3-3-5.9s4.3 2.6 3 5.9Z" />
    </>
  ),
  home: <path d="M3.5 11 12 4l8.5 7M6 9.5V20h4.5v-5h3v5H18V9.5" />,
  home_power: (
    <>
      <path d="M3.5 11 12 4l8.5 7M6 9.5V20h12V9.5" />
      <path d="M12 10.5v3.5M9.6 12.2a3.4 3.4 0 1 0 4.8 0" />
    </>
  ),
  document: (
    <>
      <path d="M6 3h8l4 4v14H6Z" />
      <path d="M9 11h6M9 14.5h6M9 18h4" />
    </>
  ),
  report: (
    <>
      <path d="M5 3h10l4 4v14H5Z" />
      <path d="M9 17v-3M12 17V10M15 17v-5" />
    </>
  ),
  pencil: <path d="M4 20l1-4.5L15.5 5a2.1 2.1 0 0 1 3 3L8 18.5Zm9.5-13 3 3" />,
  air_conditioner: (
    <>
      <rect x="2.5" y="5" width="19" height="8" rx="2" />
      <path d="M6 10.5h12M8 16v2.5M12 16v3.5M16 16v2.5" />
    </>
  ),
  send: <path d="M21 3 10 14M21 3l-6.5 18-4.5-7-7-4.5Z" />,
  gear: (
    <>
      <circle cx="12" cy="12" r="3.2" />
      <path d="M12 2.8l1.6 2.4 2.8-.8.6 2.8 2.8.6-.8 2.8 2.4 1.6-2.4 1.6.8 2.8-2.8.6-.6 2.8-2.8-.8L12 21.2l-1.6-2.4-2.8.8-.6-2.8-2.8-.6.8-2.8L2.8 12l2.4-1.6-.8-2.8 2.8-.6.6-2.8 2.8.8Z" />
    </>
  ),
  link: <path d="M5 12.5a10 10 0 0 1 14 0M8 15.5a6 6 0 0 1 8 0M12 19h.01" />,
  battery: (
    <>
      <rect x="2.5" y="7" width="17" height="10" rx="2.5" />
      <path d="M21.5 10.5v3" />
    </>
  ),
  check: <path d="M5 12.5l4.5 4.5L19 7.5" />,
  x: <path d="M6 6l12 12M18 6 6 18" />,
  refresh: (
    <path d="M19.5 9A8 8 0 0 0 5.2 7.2M4.5 15a8 8 0 0 0 14.3 1.8M19.8 4v5h-5M4.2 20v-5h5" />
  ),
  question: <path d="M8.8 8.8a3.4 3.4 0 1 1 4.9 3.1c-1.1.6-1.7 1.4-1.7 2.6v.5M12 18.6h.01" />,
  alert: <path d="M12 5v9M12 18.6h.01" />,
  keyboard: (
    <>
      <rect x="2.5" y="6" width="19" height="12" rx="2.5" />
      <path d="M6.5 10h.01M10 10h.01M14 10h.01M17.5 10h.01M7.5 14h9" />
    </>
  ),
  back: <path d="M15 5l-7 7 7 7" />,
};

export function Icon({ name, className }: { name: LineIconKey; className?: string }) {
  return (
    <svg
      className={`icon ${className ?? ""}`}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {LINE[name]}
    </svg>
  );
}

// ---------------------------------------------------------------------------
// 彩色插圖
// ---------------------------------------------------------------------------

/** 主畫面四宮格圖示 */
export function TileArt({ app }: { app: "monitor" | "drive" | "docs" | "butler" }) {
  switch (app) {
    case "monitor":
      return (
        <svg viewBox="0 0 64 48" className="tile-art" aria-hidden="true">
          <rect x="4" y="8" width="40" height="32" rx="7" fill="#b8d3f0" stroke="#5b86b8" strokeWidth="3.5" />
          <path d="M46 20l13-8v24l-13-8Z" fill="#9cc0e8" stroke="#5b86b8" strokeWidth="3.5" strokeLinejoin="round" />
        </svg>
      );
    case "drive":
      return (
        <svg viewBox="0 0 64 48" className="tile-art" aria-hidden="true">
          <path
            d="M18 40a12 12 0 0 1-1.5-23.9A16 16 0 0 1 47 13a11.5 11.5 0 0 1 0 27Z"
            fill="#d9c8f0"
            stroke="#8a6cb8"
            strokeWidth="3.5"
            strokeLinejoin="round"
          />
          <path d="M32 34V20M25.5 26 32 19.5 38.5 26" fill="none" stroke="#8a6cb8" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      );
    case "docs":
      return (
        <svg viewBox="0 0 64 48" className="tile-art" aria-hidden="true">
          <path d="M24 12V8a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3v4" fill="none" stroke="#9a7650" strokeWidth="3.5" />
          <rect x="8" y="12" width="48" height="32" rx="6" fill="#e2c7a5" stroke="#9a7650" strokeWidth="3.5" />
          <path d="M8 24h48" stroke="#9a7650" strokeWidth="3" />
          <rect x="28" y="20" width="8" height="8" rx="2" fill="#f4e3cc" stroke="#9a7650" strokeWidth="2.5" />
        </svg>
      );
    case "butler":
      return (
        <svg viewBox="0 0 64 48" className="tile-art" aria-hidden="true">
          <path d="M10 24 32 5l22 19" fill="none" stroke="#5b9a7c" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
          <path d="M16 20v24h32V20" fill="#cde6d8" stroke="#5b9a7c" strokeWidth="4" strokeLinejoin="round" />
          <path d="M27 44V33a5 5 0 0 1 10 0v11" fill="#f2faf5" stroke="#5b9a7c" strokeWidth="3.5" />
        </svg>
      );
  }
}

/** 天氣插圖 */
export function WeatherArt({ visual }: { visual: NonNullable<InfoCard["visual"]> }) {
  const sun = (
    <>
      <defs>
        <radialGradient id="wa-sun" cx="40%" cy="35%" r="70%">
          <stop offset="0" stopColor="#ffe680" />
          <stop offset="1" stopColor="#f5b42a" />
        </radialGradient>
        <linearGradient id="wa-cloud" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#ffffff" />
          <stop offset="1" stopColor="#cfe3fa" />
        </linearGradient>
      </defs>
      <circle cx="38" cy="26" r="18" fill="url(#wa-sun)" />
    </>
  );
  const cloud = (
    <path
      d="M22 66a13 13 0 0 1-1-26 18 18 0 0 1 34-4 14 14 0 0 1 17 15 11 11 0 0 1-3 15Z"
      fill="url(#wa-cloud)"
      stroke="#b9d3f1"
      strokeWidth="1.5"
    />
  );
  return (
    <svg viewBox="0 0 84 72" className="weather-art" aria-hidden="true">
      {sun}
      {visual === "sunny" ? null : cloud}
      {visual === "rainy" && <path d="M30 70l-3 5M44 70l-3 5M58 70l-3 5" stroke="#5b9be8" strokeWidth="3" strokeLinecap="round" />}
    </svg>
  );
}

/** 分離式冷氣插圖（UI-08 / UI-10） */
export function AirConditionerArt({ offline = false }: { offline?: boolean }) {
  return (
    <svg viewBox="0 0 120 90" className="ac-art" aria-hidden="true">
      <defs>
        <linearGradient id="ac-body" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#ffffff" />
          <stop offset="1" stopColor="#dfe8f3" />
        </linearGradient>
        <linearGradient id="ac-air" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#7fb8f5" stopOpacity="0.9" />
          <stop offset="1" stopColor="#7fb8f5" stopOpacity="0" />
        </linearGradient>
      </defs>
      <rect x="6" y="8" width="108" height="36" rx="9" fill="url(#ac-body)" stroke="#c8d6e8" strokeWidth="1.5" />
      <rect x="14" y="36" width="92" height="4" rx="2" fill="#a9bcd3" />
      <path d="M60 15v16M53 19l14 8M53 27l14-8" stroke="#3b8de6" strokeWidth="2.4" strokeLinecap="round" />
      <path d="M18 46l-8 36M38 46l-4 38M60 46v40M82 46l4 38M102 46l8 36" stroke="url(#ac-air)" strokeWidth="5" strokeLinecap="round" />
      {offline && (
        <g transform="translate(86 52)">
          <path d="M2 10a14 14 0 0 1 20 0M6 14a8 8 0 0 1 12 0" fill="none" stroke="#2f4258" strokeWidth="3" strokeLinecap="round" />
          <circle cx="24" cy="20" r="7.5" fill="#e5484d" />
          <path d="M21 17l6 6M27 17l-6 6" stroke="#fff" strokeWidth="2.2" strokeLinecap="round" />
        </g>
      )}
    </svg>
  );
}

/** 鬧鐘插圖（UI-07） */
export function AlarmArt() {
  return (
    <svg viewBox="0 0 80 72" className="alarm-art" aria-hidden="true">
      <path d="M10 26a20 20 0 0 1 4-10M70 26a20 20 0 0 0-4-10M4 32a28 28 0 0 1 4-16M76 32a28 28 0 0 0-4-16" fill="none" stroke="#7aaee6" strokeWidth="3" strokeLinecap="round" />
      <path d="M22 14a7 7 0 0 1 9-4M58 14a7 7 0 0 0-9-4" fill="#3b86d8" stroke="#3b86d8" strokeWidth="5" strokeLinecap="round" />
      <circle cx="40" cy="38" r="22" fill="#eaf3fd" stroke="#3b86d8" strokeWidth="5" />
      <path d="M40 26v12l8 5" fill="none" stroke="#2c4a6e" strokeWidth="4" strokeLinecap="round" />
      <path d="M26 58l-5 7M54 58l5 7" stroke="#3b86d8" strokeWidth="5" strokeLinecap="round" />
    </svg>
  );
}

/** 家電群組插圖（UI-09） */
export function HomeAppliancesArt() {
  return (
    <svg viewBox="0 0 160 120" className="appliances-art" aria-hidden="true">
      <g fill="#f4f8fd" stroke="#8fb2d8" strokeWidth="2">
        <rect x="44" y="8" width="40" height="14" rx="3" />
        <rect x="6" y="46" width="34" height="24" rx="3" />
        <rect x="26" y="88" width="26" height="28" rx="4" />
        <circle cx="39" cy="103" r="7" />
        <rect x="112" y="92" width="36" height="16" rx="4" />
        <circle cx="140" cy="60" r="12" />
      </g>
      <path d="M118 28h28l-6-12h-16Z" fill="#c7d6e8" />
      <circle cx="132" cy="31" r="4" fill="#ffd36b" />
      <path d="M140 52v16M132 60h16" stroke="#8fb2d8" strokeWidth="2" />
      <path d="M58 70 84 48l26 22M64 65v35h40V65" fill="none" stroke="#3b86d8" strokeWidth="6" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M84 70v9M77 74a10 10 0 1 0 14 0" fill="none" stroke="#3b86d8" strokeWidth="4.5" strokeLinecap="round" />
    </svg>
  );
}
