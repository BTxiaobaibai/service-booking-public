// 游客身份及页面能力只存内存。真实登录仓库由正式构建选用。
import { defineStore } from 'pinia';
import { ref, shallowRef } from 'vue';
import { changeAdminPassword } from '../src/api/auth.js';
import { enterDemoAccount, leaveDemoAccount } from './api/accounts.js';
import { demoData } from './fixtures/data.js';

export const useAdminSession = defineStore('tourist-session', () => {
  const account = shallowRef({ ...demoData.account });
  const roleLabel = '游客';
  const busy = ref(false);

  // 接收共用菜单的可见条件，给演示身份开放已模拟的后台操作。
  function canAccess(roles) {
    return Boolean(account.value && (roles.includes('admin') || roles.includes('operator')));
  }

  function enter() {
    if (!account.value) account.value = enterDemoAccount();
  }

  async function signOut() {
    leaveDemoAccount();
    account.value = null;
    return true;
  }

  function getAccessToken() {
    return null;
  }

  function applySavedProfile(profile) {
    if (!account.value || account.value.id !== profile.id) return false;
    account.value = profile;
    return true;
  }

  async function updatePassword(oldPassword, newPassword) {
    if (busy.value) return false;
    busy.value = true;
    try {
      await changeAdminPassword(oldPassword, newPassword);
      return true;
    } finally {
      busy.value = false;
    }
  }

  return {
    account,
    roleLabel,
    busy,
    canAccess,
    enter,
    signOut,
    getAccessToken,
    applySavedProfile,
    updatePassword,
  };
});
