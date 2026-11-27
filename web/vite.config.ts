import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const target = process.env.AGENT_URL ?? "http://127.0.0.1:8000";

export default defineConfig({
  base: "./",
  plugins: [react()],
  // a fixed port of its own: backend/loop.py blocks the agent's browser from it (BLOCKED), and 5173 stays free for projects the agent runs
  server: { port: 5199, strictPort: true, proxy: { "/api": target, "/out": target, "/local": target } },
});
