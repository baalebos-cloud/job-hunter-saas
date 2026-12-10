import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite'; // 1. Import the v4 plugin
import { publicPages } from './seo-build.js';

export default defineConfig({
  plugins: [
    react(),
    tailwindcss(), // 2. Add it here
    publicPages(),
  ],
  server: {
    port: 5173,
    host: true
  }
});
