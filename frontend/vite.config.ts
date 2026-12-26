import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5180,
    strictPort: true, // say so if the port is taken, instead of quietly using another one
    // The browser only talks to this address; calls to /api are passed on to the Python server.
    proxy: { "/api": process.env.API_URL ?? "http://127.0.0.1:8010" },
  },
  test: { environment: "jsdom", setupFiles: "src/test-setup.ts" },
});
