import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: [{ find: /^@\//, replacement: `${path.resolve(__dirname, "./src")}/` }],
  },
  build: {
    // <model-viewer> (the phone 3D view) carries three.js: one chunk of about 1.7 MB.
    chunkSizeWarningLimit: 2000,
  },
  server: {
    port: 5173,
    // The design tokens live in docs/design/tokens.json, one level above the app.
    fs: { allow: [".."] },
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8090",
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    globals: true,
    exclude: ["node_modules", "dist", "e2e/**"],
  },
});
