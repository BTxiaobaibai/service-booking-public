// 独立历史栈。业务路由的相对地址和名称继续共用。
import { createRouter, createWebHistory } from 'vue-router';
import ChangePasswordView from '../src/views/ChangePasswordView.vue';
import { workspaceRoutes } from '../src/router/workspace.js';
import { useAdminSession } from './session.js';
import { demoData } from './fixtures/data.js';
import TouristHome from './TouristHome.vue';
import TouristLayout from './TouristLayout.vue';

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/welcome', name: 'login', component: TouristHome, meta: { title: '游客演示' } },
    {
      path: '/change-password',
      name: 'change-password',
      component: ChangePasswordView,
      props: { helper: '初始演示密码为 tourist-demo-12345。若已修改，请填写刚设置的演示密码。' },
      meta: { title: '修改演示密码' },
    },
    { path: '/', component: TouristLayout, children: workspaceRoutes },
  ],
});

router.beforeEach((to) => {
  const session = useAdminSession();
  if (!session.account && to.name !== 'login') return { name: 'login' };
  if (to.meta.roles && !session.canAccess(to.meta.roles)) return { name: 'forbidden' };
  if (
    to.name === 'service-detail' &&
    !demoData.projects.some((row) => row.id === Number(to.params.serviceId))
  ) {
    return { name: 'service-list' };
  }
  return true;
});
