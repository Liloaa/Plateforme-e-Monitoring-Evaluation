// Compilation des écrans React de e-M&E : le résultat va dans static/frontend/, servi par Django.
// Noms de fichiers fixes (app.js, app.css) : Django (WhiteNoise) ajoute lui-même l'empreinte en production.
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  base: "/static/frontend/",
  build: {
    outDir: "../static/frontend",
    emptyOutDir: true,
    sourcemap: false,
    rollupOptions: {
      input: "src/main.jsx",
      output: { entryFileNames: "app.js", chunkFileNames: "[name].js", assetFileNames: "app[extname]" },
    },
  },
});
