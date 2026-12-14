/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

// 開發時 agent 的位址（/ws、/api 代理目標）；可用環境變數 SSUN_AGENT 覆寫
const AGENT = process.env.SSUN_AGENT ?? "http://localhost:8000";

export default defineConfig({
  // 打包後由 agent 托管於根路徑 /
  base: "/",
  worker: { format: "es" },
  plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      injectRegister: "auto",
      includeAssets: ["icon.svg"],
      manifest: {
        name: "Ssun JOBS",
        short_name: "Ssun",
        description: "Ssun JOBS 機器人電腦介面",
        lang: "zh-Hant-TW",
        display: "fullscreen",
        start_url: "/",
        scope: "/",
        background_color: "#eef4fc",
        theme_color: "#eef4fc",
        icons: [{ src: "icon.svg", sizes: "any", type: "image/svg+xml", purpose: "any" }],
      },
      workbox: {
        // 只快取 App 殼（HTML/JS/CSS/圖示）；/api、/ws 一律走網路，不快取 TTS 或影格
        globPatterns: ["**/*.{js,css,html,svg,webmanifest}"],
        navigateFallback: "/index.html",
        navigateFallbackDenylist: [/^\/api/, /^\/ws/],
      },
    }),
  ],
  server: {
    host: true,
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": { target: AGENT, changeOrigin: true },
      "/ws": { target: AGENT, ws: true, changeOrigin: true },
    },
  },
  preview: {
    host: true,
    port: 4173,
    proxy: {
      "/api": { target: AGENT, changeOrigin: true },
      "/ws": { target: AGENT, ws: true, changeOrigin: true },
    },
  },
  build: {
    outDir: "dist",
    target: "es2020",
    sourcemap: true,
  },
  test: {
    environment: "node",
    include: ["src/**/*.test.ts"],
  },
});
