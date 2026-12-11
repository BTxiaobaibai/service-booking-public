// 后台启动入口：挂载 Vue、Pinia、路由、Element Plus 和品牌样式。
import { createApp, watch } from 'vue';
import { createPinia } from 'pinia';
import { registerElementPlus } from './plugins/element-plus.js';
import './styles/index.scss';
import App from './App.vue';
import { configureRequestSession } from './api/http.js';
import { router } from './router/index.js';
import { useAdminBookingList } from './stores/booking-list.js';
import { useServiceList } from './stores/service-list.js';
import { useAdminSession } from './stores/session.js';
import { useAdminTabs } from './stores/tabs.js';

const app = createApp(App);
const pinia = createPinia();
app.use(pinia);

const session = useAdminSession(pinia);
const tabs = useAdminTabs(pinia);
const bookingList = useAdminBookingList(pinia);
const serviceList = useServiceList(pinia);

configureRequestSession({
  getAccessToken: session.getAccessToken,
  isTokenExpired: session.isTokenExpired,
  isWorkspaceLocked: () => session.workspaceLocked,
  onAuthorizationError(error, token) {
    const route = router.currentRoute.value;
    const destination = session.handleAuthorizationError(error, token, route.meta.workspace);
    if (destination && destination !== 'reauth' && route.name && route.name !== destination) {
      void router.replace({ name: destination });
    }
    return destination;
  },
});

watch(
  () => [session.account?.id, session.account?.role, session.mustChangePassword],
  ([id, role, mustChange], [previousId, previousRole]) => {
    if (previousId && (id !== previousId || role !== previousRole || mustChange)) {
      tabs.reset();
      bookingList.$reset();
      serviceList.$reset();
    }
  },
);

router.afterEach((route, _from, failure) => {
  if (failure) return;
  if (route.meta.parentTab && !tabs.tabs.some((tab) => tab.name === route.meta.parentTab)) {
    tabs.open(router.resolve({ name: route.meta.parentTab }));
  }
  tabs.open(route);
  document.title = route.meta.title + ' · 若瑶安康堂管理后台';
});

registerElementPlus(app);
app.use(router);
app.mount('#app');
