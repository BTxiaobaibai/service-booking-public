// 启动游客版。页签与表格组件沿用后台实现，数据和鉴权均由演示入口提供。
import { createApp } from 'vue';
import { createPinia } from 'pinia';
import { registerElementPlus } from '../src/plugins/element-plus.js';
import '../src/styles/index.scss';
import { useAdminTabs } from '../src/stores/tabs.js';
import App from './App.vue';
import { router } from './router.js';

const app = createApp(App);
const pinia = createPinia();
app.use(pinia);
const tabs = useAdminTabs(pinia);

router.afterEach((route, _from, failure) => {
  if (failure) return;
  if (route.meta.parentTab && !tabs.tabs.some((tab) => tab.name === route.meta.parentTab)) {
    tabs.open(router.resolve({ name: route.meta.parentTab }));
  }
  tabs.open(route);
  document.title = route.meta.title + ' · 若瑶安康堂游客演示';
});

registerElementPlus(app);
app.use(router);
app.mount('#app');
