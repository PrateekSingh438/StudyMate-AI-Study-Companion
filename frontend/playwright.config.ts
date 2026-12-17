import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 90000,
  workers: 1,
  use: { baseURL: "http://127.0.0.1:3178", reducedMotion: "reduce" },
  webServer: {
    command: "npm run dev -- --hostname 127.0.0.1 --port 3178",
    url: "http://127.0.0.1:3178/login",
    env: { NEXT_PUBLIC_API_URL: "http://127.0.0.1:8178" },
  },
});
