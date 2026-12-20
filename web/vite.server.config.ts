// Node bundle of the furnish scene builder (server/furnishBase.ts): the same adapter code as
// the page, run by the portal on the server. web-ifc stays external (it ships a Node build).
import { fileURLToPath } from "node:url";

import { defineConfig } from "vite";

export default defineConfig({
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  ssr: { noExternal: true, external: ["web-ifc"], target: "node" },
  logLevel: "warn",
  build: {
    target: "node22",
    ssr: "server/furnishBase.ts",
    outDir: "dist-server",
    emptyOutDir: true,
    rollupOptions: {
      output: { entryFileNames: "furnish-base.mjs" },
      // Pascal marks its React modules "use client": meaningless in a Node bundle
      onwarn(warning, warn) {
        if (warning.code !== "MODULE_LEVEL_DIRECTIVE") warn(warning);
      },
    },
  },
});
