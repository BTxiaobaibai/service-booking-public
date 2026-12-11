// 单独从游客入口出包，正式 Vite 配置不解析任何游客模块。
import { fileURLToPath } from 'node:url';
import vue from '@vitejs/plugin-vue';
import { defineConfig } from 'vite';

export default defineConfig({
  root: fileURLToPath(new URL('.', import.meta.url)),
  base: '/tourist/',
  publicDir: false,
  plugins: [vue()],
  resolve: {
    alias: {
      '#admin-http': fileURLToPath(new URL('./api/http.js', import.meta.url)),
      '#admin-session': fileURLToPath(new URL('./session.js', import.meta.url)),
    },
  },
  build: {
    outDir: fileURLToPath(new URL('../dist-tourist', import.meta.url)),
    emptyOutDir: true,
  },
  preview: { host: '127.0.0.1', port: 5176, strictPort: true },
});
