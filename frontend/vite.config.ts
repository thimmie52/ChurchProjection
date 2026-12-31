import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The build goes to ../static, which FastAPI serves. It is committed, so running the app needs only Python.
export default defineConfig(({ command }) => ({
  base: command === "build" ? "/static/" : "/",
  plugins: [react()],
  build: {
    outDir: "../static",
    emptyOutDir: true,
    rollupOptions: { input: ["operator.html", "display.html"] },
  },
  server: {
    proxy: { "/api": "http://localhost:8000", "/media": "http://localhost:8000", "/ws": { target: "ws://localhost:8000", ws: true } },
  },
}));
