import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// En développement, l'API tourne sur 127.0.0.1:8000 : /api est réécrit vers /.
// Dans Docker, nginx joue le même rôle.
const proxy = {
  "/api": {
    target: "http://127.0.0.1:8000",
    changeOrigin: true,
    rewrite: (path) => path.replace(/^\/api/, ""),
  },
};

export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5173, proxy },
  preview: { host: "127.0.0.1", port: 4173, proxy },
});
