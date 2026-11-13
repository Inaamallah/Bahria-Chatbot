import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In development the chat API runs separately (`python -m chat_api` in backend/, port 8000);
// Vite passes every /api request on to it, so the browser sees one address.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
});
