// 用户端启动入口：按 uni-app 约定创建并返回 Vue 应用。
import { createSSRApp } from 'vue';
import { createPinia } from 'pinia';
import App from './App.vue';

// 创建用户端应用：用于uni-app启动流程，返回Vue实例供H5或微信运行环境接管。
export function createApp() {
  const app = createSSRApp(App);
  app.use(createPinia());
  return { app };
}
