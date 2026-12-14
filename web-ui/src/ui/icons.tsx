// 圖示庫：全部內嵌 SVG（PWA 離線可用，不依賴外部字型或圖片）。
// - Icon：單色線條圖示（currentColor），以協定的語意名稱查表；未知名稱顯示通用圖示
// - *Art：彩色插圖（主畫面磚、天氣、設備、鬧鐘…），對應選稿的立體感
import type { ReactNode } from "react";
import type { AppId } from "../protocol";

const LINE: Record<string, ReactNode> = {
  // ---- 天氣（線條版，用在小地方） ----
  sunny: (
    <>
      <circle cx="12" cy="12" r="4.2" />
      <path d="M12 2.5v2.2M12 19.3v2.2M2.5 12h2.2M19.3 12h2.2M5.3 5.3l1.6 1.6M17.1 17.1l1.6 1.6M5.3 18.7l1.6-1.6M17.1 6.9l1.6-1.6" />
    </>
  ),
  partly_cloudy: (
    <>
      <path d="M8.5 5.2a4.2 4.2 0 0 1 6.9 3.1" />
      <path d="M7 19.5a4 4 0 0 1-.4-8 5.5 5.5 0 0 1 10.5 1.3A3.4 3.4 0 0 1 17 19.5Z" />
    </>
  ),
  cloudy: <path d="M7 18.5a4.2 4.2 0 0 1-.5-8.4 5.8 5.8 0 0 1 11 1.4 3.5 3.5 0 0 1-.3 7Z" />,
  rain: (
    <>
      <path d="M7 14.5a4 4 0 0 1-.4-8 5.5 5.5 0 0 1 10.5 1.3A3.4 3.4 0 0 1 17 14.5Z" />
      <path d="M8.5 17.5 7.5 20M12.5 17.5l-1 2.5M16.5 17.5l-1 2.5" />
    </>
  ),
  thunder: (
    <>
      <path d="M7 14.5a4 4 0 0 1-.4-8 5.5 5.5 0 0 1 10.5 1.3A3.4 3.4 0 0 1 17 14.5" />
      <path d="M12.5 12 10 16.5h3.5L11 21" />
    </>
  ),
  snow: (
    <>
      <path d="M7 14.5a4 4 0 0 1-.4-8 5.5 5.5 0 0 1 10.5 1.3A3.4 3.4 0 0 1 17 14.5Z" />
      <path d="M8.5 18.5h.01M12 20h.01M15.5 18.5h.01" />
    </>
  ),
  fog: <path d="M4 9h16M6 13h12M4 17h16" />,
  // ---- 設定與導覽 ----
  collapse: <path d="m5 9 7 7 7-7" />,
  plus: <path d="M12 5v14M5 12h14" />,
  prompt: <path d="M7 4h10a4 4 0 0 1 4 4v7a4 4 0 0 1-4 4h-7l-6 3v-5a4 4 0 0 1-1-2V8a4 4 0 0 1 4-4ZM8 9h8m-8 5h5" />,
  link: <path d="M10 13a5 5 0 0 0 7.5.4l3-3a5 5 0 0 0-7.1-7.1L11.7 5M14 11a5 5 0 0 0-7.5-.4l-3 3a5 5 0 0 0 7.1 7.1l1.7-1.7" />,
  info: <><circle cx="12" cy="12" r="9" /><path d="M12 7.5v.1M11 11h1v5h1" /></>,
  external: <path d="M13 4h7v7M20 4 10 14M9 5H6a2 2 0 0 0-2 2v11a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-3" />,
  // ---- 資訊列 ----
  location: (
    <>
      <path d="M12 21s-7-6.2-7-11.5A7 7 0 0 1 19 9.5C19 14.8 12 21 12 21Z" fill="currentColor" stroke="none" />
      <circle cx="12" cy="9.5" r="2.6" fill="#fff" stroke="none" />
    </>
  ),
  umbrella: (
    <>
      <path d="M3 12a9 9 0 0 1 18 0Z" fill="currentColor" stroke="none" />
      <path d="M12 12v6.5a2 2 0 0 1-4 0" />
    </>
  ),
  wind: <path d="M3 9h11a3 3 0 1 0-3-3M3 13h15a3 3 0 1 1-3 3M3 17h7" />,
  humidity: <path d="M12 3.5s6 6.6 6 10.9a6 6 0 0 1-12 0C6 10.1 12 3.5 12 3.5Z" />,
  calendar: (
    <>
      <rect x="3.5" y="5" width="17" height="15" rx="2.5" />
      <path d="M3.5 10h17M8 3v4M16 3v4M8 14h2M14 14h2M8 17h2" />
    </>
  ),
  // ---- 完成類 ----
  alarm: (
    <>
      <circle cx="12" cy="13" r="7" />
      <path d="M12 9.5V13l2.5 1.8M4.5 5.5l3-2.5M19.5 5.5l-3-2.5" />
    </>
  ),
  timer: (
    <>
      <circle cx="12" cy="13.5" r="7.5" />
      <path d="M12 13.5V9.5M9.5 2.5h5M12 2.5V6" />
    </>
  ),
  reminder: <path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15ZM10 21h4" />,
  check: <path d="M5 12.5l4.5 4.5L19 7.5" />,
  // ---- 設備與屬性 ----
  ac: (
    <>
      <rect x="2.5" y="5" width="19" height="8" rx="2" />
      <path d="M6 10.5h12M8 16v2.5M12 16v3.5M16 16v2.5" />
    </>
  ),
  light: <path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3Z" />,
  fan: (
    <>
      <circle cx="12" cy="12" r="1.8" />
      <path d="M12 10.2C11 6 13 3.5 15.5 4.5S16 9.5 12 10.2ZM13.6 12.9c3.6 2.3 3.5 5.5 1 6.4s-3.4-3.6-1-6.4ZM10.4 12.9c-4.1-1.3-5.2-4.3-3-5.9s4.3 2.6 3 5.9Z" />
    </>
  ),
  tv: (
    <>
      <rect x="2.5" y="4.5" width="19" height="13" rx="2" />
      <path d="M8 21h8M12 17.5V21" />
    </>
  ),
  generic: (
    <>
      <rect x="4" y="4" width="16" height="16" rx="4" />
      <circle cx="12" cy="12" r="3" />
    </>
  ),
  snowflake: <path d="M12 3v18M4.2 7.5l15.6 9M4.2 16.5l15.6-9M9.5 4.5 12 6.5l2.5-2M9.5 19.5 12 17.5l2.5 2" />,
  power: <path d="M12 3v8M7 6.3a7.5 7.5 0 1 0 10 0" />,
  thermometer: <path d="M10 14.5V5a2 2 0 0 1 4 0v9.5a4 4 0 1 1-4 0Z" />,
  home: <path d="M3.5 11 12 4l8.5 7M6 9.5V20h4.5v-5h3v5H18V9.5" />,
  apps: (
    <>
      <rect x="4" y="4" width="6.5" height="6.5" rx="1.5" />
      <rect x="13.5" y="4" width="6.5" height="6.5" rx="1.5" />
      <rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5" />
      <rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.5" />
    </>
  ),
  home_power: (
    <>
      <path d="M3.5 11 12 4l8.5 7M6 9.5V20h12V9.5" />
      <path d="M12 10.5v3.5M9.6 12.2a3.4 3.4 0 1 0 4.8 0" />
    </>
  ),
  account: <><circle cx="12" cy="7.5" r="4" /><path d="M4 21v-1a8 6 0 0 1 16 0v1" /></>,
  mail: <><rect x="2.5" y="5" width="19" height="14" rx="3" /><path d="m4 7 8 6 8-6" /></>,
  eye: <><path d="M2 12s3.4-7 10-7 10 7 10 7-3.4 7-10 7S2 12 2 12Z" /><circle cx="12" cy="12" r="3" /></>,
  eye_off: <path d="m3 3 18 18M9.8 5.2Q17 4 22 12q-1 2-3 4M6 7Q3 9 2 12q4 8 14 6m-6-8a3 3 0 0 0 4 4" />,
  arrow_right: <path d="M4 12h16m-7-7 7 7-7 7" />,
  logout: <path d="M10 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h5m-1-8h12m-5-5 5 5-5 5" />,
  lock: (
    <>
      <rect x="5" y="10.5" width="14" height="10" rx="2.5" />
      <path d="M8 10.5V8a4 4 0 0 1 8 0v2.5" />
    </>
  ),
  trash: <path d="M4 7h16M9 7V4.5h6V7M6.5 7l1 13h9l1-13" />,
  // ---- 文件、任務 ----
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
  send: <path d="M21 3 10 14M21 3l-6.5 18-4.5-7-7-4.5Z" />,
  // ---- 介面 ----
  gear: (
    <>
      <circle cx="12" cy="12" r="3.2" />
      <path d="M10.3 3h3.4l.5 2.4 1.7.9 2.3-.9 1.7 2.9-1.8 1.6v2.2l1.8 1.6-1.7 2.9-2.3-.9-1.7.9-.5 2.4h-3.4l-.5-2.4-1.7-.9-2.3.9-1.7-2.9 1.8-1.6v-2.2L3.8 8.3l1.7-2.9 2.3.9 1.7-.9Z" />
    </>
  ),
  wifi: <path d="M2.5 9.5a13.5 13.5 0 0 1 19 0M5.8 12.9a9 9 0 0 1 12.4 0M9.1 16.2a4.4 4.4 0 0 1 5.8 0M12 19.6h.01" />,
  wifi_off: <path d="M2.5 9.5a13.5 13.5 0 0 1 19 0M5.8 12.9a9 9 0 0 1 12.4 0M9.1 16.2a4.4 4.4 0 0 1 5.8 0M12 19.6h.01M3 3l18 18" />,
  x: <path d="M6 6l12 12M18 6 6 18" />,
  refresh: <path d="M19.5 9A8 8 0 0 0 5.2 7.2M4.5 15a8 8 0 0 0 14.3 1.8M19.8 4v5h-5M4.2 20v-5h5" />,
  question: <path d="M8.8 8.8a3.4 3.4 0 1 1 4.9 3.1c-1.1.6-1.7 1.4-1.7 2.6v.5M12 18.6h.01" />,
  alert: <path d="M12 5v9M12 18.6h.01" />,
  keyboard: (
    <>
      <rect x="2.5" y="6" width="19" height="12" rx="2.5" />
      <path d="M6.5 10h.01M10 10h.01M14 10h.01M17.5 10h.01M7.5 14h9" />
    </>
  ),
  back: <path d="M15 5l-7 7 7 7" />,
  mic: (
    <>
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21" />
    </>
  ),
  mic_off: <path d="M9 9V6a3 3 0 0 1 6 0v5M5.5 11a6.5 6.5 0 0 0 11 4.7M12 17.5V21M3 3l18 18" />,
  camera: (
    <>
      <rect x="2.5" y="6.5" width="13" height="11" rx="2.5" />
      <path d="M15.5 10.5l6-3.5v10l-6-3.5" />
    </>
  ),
  cloud_up: (
    <>
      <path d="M7 19a4.5 4.5 0 0 1-.5-9 6 6 0 0 1 11.5 1.5 3.8 3.8 0 0 1-.5 7.5Z" />
      <path d="M12 16v-5M9.8 13.2 12 11l2.2 2.2" />
    </>
  ),
  briefcase: (
    <>
      <rect x="3" y="7" width="18" height="13" rx="2.5" />
      <path d="M9 7V5h6v2M3 12h18" />
    </>
  ),
};

/** 線條圖示；name 為協定的語意名稱，未知名稱顯示 generic */
export function Icon({ name, className }: { name: string; className?: string }) {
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
      {LINE[name] ?? LINE.generic}
    </svg>
  );
}

export const hasIcon = (name: string) => name in LINE;

// ---------------------------------------------------------------------------
// 彩色插圖
// ---------------------------------------------------------------------------

/** 主畫面四宮格（UI-01）：顏色取自選稿（藍、紫、棕、綠） */
export function TileArt({ app }: { app: AppId | string }) {
  switch (app) {
    case "camera":
      return (
        <svg viewBox="0 0 64 48" className="tile-art" aria-hidden="true">
          <rect x="4" y="8" width="40" height="32" rx="7" fill="#c4dbf3" stroke="#5b86b8" strokeWidth="3.5" />
          <path d="M46 20l13-8v24l-13-8Z" fill="#a9c8eb" stroke="#5b86b8" strokeWidth="3.5" strokeLinejoin="round" />
        </svg>
      );
    case "drive":
      return (
        <svg viewBox="0 0 64 48" className="tile-art" aria-hidden="true">
          <path
            d="M18 41a12 12 0 0 1-1.5-23.9A16 16 0 0 1 47 14a11.5 11.5 0 0 1 0 27Z"
            fill="#e2d4f4"
            stroke="#8a6cb8"
            strokeWidth="3.5"
            strokeLinejoin="round"
          />
          <path d="M32 35V21M25.5 27 32 20.5 38.5 27" fill="none" stroke="#8a6cb8" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      );
    case "docs":
      return (
        <svg viewBox="0 0 64 48" className="tile-art" aria-hidden="true">
          <path d="M24 13V9a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3v4" fill="none" stroke="#9a7650" strokeWidth="3.5" />
          <rect x="8" y="13" width="48" height="31" rx="6" fill="#ead3b5" stroke="#9a7650" strokeWidth="3.5" />
          <path d="M8 25c8 3 40 3 48 0" fill="none" stroke="#9a7650" strokeWidth="3" />
          <rect x="28" y="22" width="8" height="7" rx="2" fill="#f6e8d4" stroke="#9a7650" strokeWidth="2.5" />
        </svg>
      );
    case "home_butler":
      return (
        <svg viewBox="0 0 64 48" className="tile-art" aria-hidden="true">
          <path d="M16 21v24h32V21" fill="#d3eadc" stroke="#5b9a7c" strokeWidth="4" strokeLinejoin="round" />
          <path d="M9 25 32 5l23 20" fill="none" stroke="#5b9a7c" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
          <path d="M27 45V34a5 5 0 0 1 10 0v11" fill="#f2faf5" stroke="#5b9a7c" strokeWidth="3.5" />
        </svg>
      );
    default:
      return (
        <svg viewBox="0 0 24 24" className="tile-art" aria-hidden="true">
          <Icon name="generic" />
        </svg>
      );
  }
}

const SKY_DEFS = (
  <defs>
    <radialGradient id="wa-sun" cx="40%" cy="35%" r="70%">
      <stop offset="0" stopColor="#ffe680" />
      <stop offset="1" stopColor="#f5b42a" />
    </radialGradient>
    <linearGradient id="wa-cloud" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stopColor="#ffffff" />
      <stop offset="1" stopColor="#cfe3fa" />
    </linearGradient>
    <linearGradient id="wa-dark" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stopColor="#eef3f9" />
      <stop offset="1" stopColor="#a9bdd6" />
    </linearGradient>
  </defs>
);

/** 天氣插圖（UI-02 天氣膠囊、UI-06）；icon 為語意名稱 */
export function WeatherArt({ icon }: { icon: string }) {
  const sun = <circle cx="38" cy="27" r="18" fill="url(#wa-sun)" />;
  const bigSun = <circle cx="42" cy="36" r="24" fill="url(#wa-sun)" />;
  const cloud = (fill = "url(#wa-cloud)") => (
    <path
      d="M22 66a13 13 0 0 1-1-26 18 18 0 0 1 34-4 14 14 0 0 1 17 15 11 11 0 0 1-3 15Z"
      fill={fill}
      stroke="#b9d3f1"
      strokeWidth="1.5"
    />
  );
  let body: ReactNode;
  switch (icon) {
    case "sunny":
    case "clear":
      body = bigSun;
      break;
    case "cloudy":
    case "overcast":
      body = cloud();
      break;
    case "drizzle":
      body = (
        <>
          {cloud()}
          <path d="M32 71l-1.5 3M46 71l-1.5 3M60 71l-1.5 3" stroke="#6aa6ea" strokeWidth="3" strokeLinecap="round" />
        </>
      );
      break;
    case "rain":
    case "rainy":
    case "showers":
    case "heavy_rain":
      body = (
        <>
          {cloud("url(#wa-dark)")}
          <path d="M30 70l-3 6M44 70l-3 6M58 70l-3 6" stroke="#4f95e6" strokeWidth="3.5" strokeLinecap="round" />
        </>
      );
      break;
    case "thunder":
    case "thunderstorm":
      body = (
        <>
          {cloud("url(#wa-dark)")}
          <path d="M46 56l-8 12h8l-6 10" fill="none" stroke="#f2b32a" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
        </>
      );
      break;
    case "snow":
      body = (
        <>
          {cloud()}
          <path d="M30 72h.1M44 74h.1M58 72h.1" stroke="#8fbbe8" strokeWidth="5" strokeLinecap="round" />
        </>
      );
      break;
    case "fog":
      body = (
        <>
          {cloud()}
          <path d="M14 72h56M22 78h40" stroke="#b9c8da" strokeWidth="3.5" strokeLinecap="round" />
        </>
      );
      break;
    default: // partly_cloudy 與未知
      body = (
        <>
          {sun}
          {cloud()}
        </>
      );
  }
  return (
    <svg viewBox="0 0 84 80" className="weather-art" aria-hidden="true">
      {SKY_DEFS}
      {body}
    </svg>
  );
}

/** 設備插圖（UI-08 左側）；device_icon：ac | light | fan | tv | generic */
export function DeviceArt({ icon, broken = false }: { icon: string; broken?: boolean }) {
  let body: ReactNode;
  switch (icon) {
    case "ac":
      body = (
        <>
          <defs>
            <linearGradient id="ac-body" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor="#ffffff" />
              <stop offset="1" stopColor="#dfe8f3" />
            </linearGradient>
            <linearGradient id="ac-air" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor="#6fb0f5" stopOpacity="0.9" />
              <stop offset="1" stopColor="#6fb0f5" stopOpacity="0" />
            </linearGradient>
          </defs>
          <rect x="6" y="10" width="108" height="36" rx="9" fill="url(#ac-body)" stroke="#c8d6e8" strokeWidth="1.5" />
          <rect x="14" y="38" width="92" height="4" rx="2" fill="#3f78c6" opacity="0.75" />
          <path d="M60 16v16M53 20l14 8M53 28l14-8" stroke="#3b8de6" strokeWidth="2.4" strokeLinecap="round" />
          <path d="M20 48l-8 34M40 48l-4 36M60 48v38M80 48l4 36M100 48l8 34" stroke="url(#ac-air)" strokeWidth="5" strokeLinecap="round" />
        </>
      );
      break;
    case "light":
      body = (
        <>
          <defs>
            <radialGradient id="lamp-glow" cx="50%" cy="20%" r="80%">
              <stop offset="0" stopColor="#ffe9a8" stopOpacity="0.95" />
              <stop offset="1" stopColor="#ffe9a8" stopOpacity="0" />
            </radialGradient>
          </defs>
          <path d="M60 4v14" stroke="#8aa0b8" strokeWidth="3" />
          <path d="M30 44 44 18h32l14 26Z" fill="#e8eef6" stroke="#9fb3c9" strokeWidth="2" />
          <path d="M22 44h76L120 90H0Z" fill="url(#lamp-glow)" />
          <circle cx="60" cy="47" r="6" fill="#ffd36b" />
        </>
      );
      break;
    case "fan":
      body = (
        <>
          <circle cx="60" cy="38" r="30" fill="#f4f8fd" stroke="#9fb3c9" strokeWidth="2.5" />
          <g fill="#8fc0f0">
            <path d="M60 38c-4-14 2-24 10-22s4 16-10 22Z" />
            <path d="M60 38c12 8 12 20 4 22s-10-12-4-22Z" />
            <path d="M60 38c-14 4-24-2-22-10s16-4 22 10Z" />
          </g>
          <circle cx="60" cy="38" r="4" fill="#3b86d8" />
          <path d="M60 68v14M44 84h32" stroke="#9fb3c9" strokeWidth="4" strokeLinecap="round" />
        </>
      );
      break;
    case "tv":
      body = (
        <>
          <rect x="10" y="8" width="100" height="62" rx="6" fill="#2f3f55" stroke="#9fb3c9" strokeWidth="2" />
          <rect x="16" y="14" width="88" height="50" rx="3" fill="#6ea8e8" opacity="0.6" />
          <path d="M44 84h32M60 70v14" stroke="#9fb3c9" strokeWidth="4" strokeLinecap="round" />
        </>
      );
      break;
    default:
      body = (
        <>
          <rect x="26" y="10" width="68" height="68" rx="16" fill="#f4f8fd" stroke="#9fb3c9" strokeWidth="2.5" />
          <circle cx="60" cy="44" r="14" fill="none" stroke="#3b86d8" strokeWidth="5" />
          <path d="M60 30v10" stroke="#3b86d8" strokeWidth="5" strokeLinecap="round" />
        </>
      );
  }
  return (
    <svg viewBox="0 0 120 92" className="device-art" aria-hidden="true">
      {body}
      {broken && (
        <g transform="translate(84 56)">
          <path d="M2 12a16 16 0 0 1 22 0M7 17a9 9 0 0 1 12 0" fill="none" stroke="#2f4258" strokeWidth="3" strokeLinecap="round" />
          <circle cx="13" cy="22" r="2" fill="#2f4258" />
          <circle cx="26" cy="24" r="8" fill="#e5484d" />
          <path d="M23 21l6 6M29 21l-6 6" stroke="#fff" strokeWidth="2.2" strokeLinecap="round" />
        </g>
      )}
    </svg>
  );
}

/** 失敗卡的通用插圖（協定的 error 卡沒有設備圖示）：斷線的連線圖示 */
export function ErrorArt() {
  return (
    <svg viewBox="0 0 120 92" className="device-art" aria-hidden="true">
      <circle cx="60" cy="46" r="40" fill="#fff6e6" stroke="#f6d08a" strokeWidth="2" />
      <path d="M30 40a42 42 0 0 1 60 0M40 51a27 27 0 0 1 40 0M50 62a12 12 0 0 1 20 0" fill="none" stroke="#7d8da3" strokeWidth="5" strokeLinecap="round" />
      <circle cx="84" cy="66" r="12" fill="#e5484d" />
      <path d="M79 61l10 10M89 61 79 71" stroke="#fff" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}

/** 鬧鐘插圖（UI-07） */
export function QuickDoneArt({ icon }: { icon: string }) {
  if (icon === "alarm") {
    return (
      <svg viewBox="0 0 80 72" className="quick-art" aria-hidden="true">
        <path d="M8 28a22 22 0 0 1 4-12M72 28a22 22 0 0 0-4-12M2 34a30 30 0 0 1 4-18M78 34a30 30 0 0 0-4-18" fill="none" stroke="#7aaee6" strokeWidth="3" strokeLinecap="round" />
        <path d="M22 14a7 7 0 0 1 9-4M58 14a7 7 0 0 0-9-4" fill="#3b86d8" stroke="#3b86d8" strokeWidth="5" strokeLinecap="round" />
        <circle cx="40" cy="38" r="22" fill="#eaf3fd" stroke="#3b86d8" strokeWidth="5" />
        <path d="M40 26v12l8 5" fill="none" stroke="#2c4a6e" strokeWidth="4" strokeLinecap="round" />
        <path d="M26 58l-5 7M54 58l5 7" stroke="#3b86d8" strokeWidth="5" strokeLinecap="round" />
      </svg>
    );
  }
  return (
    <span className="quick-art quick-art--icon">
      <Icon name={hasIcon(icon) ? icon : "check"} />
    </span>
  );
}

/** 家電群組插圖（UI-09 確認卡，icon = home_power） */
export function HomeAppliancesArt() {
  return (
    <svg viewBox="0 0 160 120" className="confirm-art" aria-hidden="true">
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
