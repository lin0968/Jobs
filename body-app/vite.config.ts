import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

// core 的位址（開發時代理 /ws 與 /api）
const CORE = process.env.JARVIS_CORE ?? "http://localhost:8000";

export default defineConfig({
  // 打包後由 core 托管於 /body/
  base: "/body/",
  plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      manifest: {
        name: "假維斯・身體",
        short_name: "假維斯・身體",
        description: "平板身體面板",
        display: "fullscreen",
        orientation: "landscape",
        background_color: "#eef4fc",
        theme_color: "#eef4fc",
        icons: [{ src: "icon.svg", sizes: "any", type: "image/svg+xml", purpose: "any" }],
      },
      workbox: {
        // 離線時仍可開啟 App 殼；/api 回應以 NetworkFirst 快取
        navigateFallbackDenylist: [/^\/api/, /^\/ws/],
        runtimeCaching: [
          { urlPattern: /\/api\//, handler: "NetworkFirst", options: { cacheName: "jarvis-api" } },
        ],
      },
    }),
  ],
  server: {
    host: true,
    port: 5174,
    proxy: {
      "/api": CORE,
      "/ws": { target: CORE.replace(/^http/, "ws"), ws: true },
    },
  },
});
