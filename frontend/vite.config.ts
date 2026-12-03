import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The API is published only through nginx in Compose. Locally it runs on 127.0.0.1:8213.
const upstream = process.env.P13_API_UPSTREAM || "http://127.0.0.1:8213";
const proxy = Object.fromEntries(
  ["/api", "/health", "/openapi.json", "/docs", "/metrics", "/redoc"].map((path) => [path, upstream]),
);

export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5213, strictPort: true, proxy },
  preview: { host: "127.0.0.1", port: 5213, strictPort: true, proxy },
});
