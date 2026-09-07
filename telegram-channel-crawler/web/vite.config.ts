import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath, URL } from "node:url";

// The dev server proxies /api to the running FastAPI process, so the browser sees ONE origin
// in development exactly as it does in production behind nginx. That matters more than
// convenience: the session cookie is SameSite=Strict, and a cross-origin dev setup would drop
// it on every request and look like a broken login.
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  server: {
    port: 5173,
    proxy: {
      "/api": { target: "http://127.0.0.1:8601", changeOrigin: false },
    },
  },
  build: { outDir: "dist", sourcemap: true },
});
