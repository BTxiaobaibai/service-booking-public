// 后台路由：统一维护导航、公开页、账号准入及首次改密。
import { createRouter, createWebHistory } from 'vue-router';
import { useAdminSession } from '#admin-session';
import AdminLayout from '../layouts/AdminLayout.vue';
import LoginView from '../views/LoginView.vue';
import ChangePasswordView from '../views/ChangePasswordView.vue';
import ResultView from '../views/ResultView.vue';
import { workspaceRoutes } from './workspace.js';

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', name: 'login', component: LoginView, meta: { title: '登录' } },
    {
      path: '/change-password',
      name: 'change-password',
      component: ChangePasswordView,
      meta: { title: '修改密码' },
    },
    {
      path: '/session-unavailable',
      name: 'session-unavailable',
      component: ResultView,
      meta: { title: '连接后台失败' },
    },
    { path: '/', component: AdminLayout, meta: { workspace: true }, children: workspaceRoutes },
  ],
});

// 每次进入受保护页面都从已核验会话判断，遇到网络故障时保留凭证供重试。
router.beforeEach(async (to, from) => {
  const session = useAdminSession();
  if (session.reauthRequired) return false;
  if (session.workspaceRedirect) return to.name === session.workspaceRedirect;
  if (to.name === 'session-unavailable') return true;
  let verified;
  try {
    verified = await session.ensureSession(from.meta.workspace);
  } catch {
    if (!session.getAccessToken()) return to.name === 'login' || { name: 'login' };
    return { name: 'session-unavailable' };
  }
  if (session.reauthRequired) return false;
  if (!verified) return to.name === 'login' || { name: 'login' };
  if (session.mustChangePassword) {
    return to.name === 'change-password' || { name: 'change-password' };
  }
  if (to.name === 'login') return { name: 'workbench' };
  if (to.meta.roles && !session.canAccess(to.meta.roles)) {
    return { name: 'forbidden' };
  }
  return true;
});
