import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The Pascal editor (furnish page) is built for Next.js: stand-ins for the few Next modules
// it imports, and the Next env variables it reads (empty: no Vercel/Supabase services).
const nextShim = (file: string) => path.resolve(__dirname, "./src/furnish/shims/next", file);
const nextEnv = [
  "__NEXT_IMAGE_OPTS",
  "NEXT_PUBLIC_APP_URL",
  "NEXT_PUBLIC_SUPABASE_URL",
  "NEXT_PUBLIC_VERCEL_ENV",
  "NEXT_PUBLIC_VERCEL_PROJECT_PRODUCTION_URL",
  "NEXT_PUBLIC_VERCEL_URL",
  "PORT",
];

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: [
      { find: /^@\//, replacement: `${path.resolve(__dirname, "./src")}/` },
      { find: /^next\/image$/, replacement: nextShim("image.tsx") },
      { find: /^next\/dist\/shared\/lib\/image-config$/, replacement: nextShim("image-config.ts") },
      {
        find: /^next\/dist\/shared\/lib\/image-config-context\.shared-runtime$/,
        replacement: nextShim("image-config-context.ts"),
      },
      {
        find: /^next\/dist\/shared\/lib\/match-remote-pattern$/,
        replacement: nextShim("match-remote-pattern.ts"),
      },
    ],
  },
  define: Object.fromEntries(
    nextEnv.map((name) => [`process.env.${name}`, name === "__NEXT_IMAGE_OPTS" ? "undefined" : '""']),
  ),
  build: {
    // The editor uses top-level await; the portal and the furnish page are separate entries.
    target: "esnext",
    chunkSizeWarningLimit: 20000,
    rollupOptions: {
      input: {
        main: path.resolve(__dirname, "index.html"),
        furnish: path.resolve(__dirname, "furnish.html"),
      },
    },
  },
  server: {
    port: 5173,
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
