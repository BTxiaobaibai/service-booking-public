// 后台会话：保管令牌、核验本人，并处理过期、改密和退出。
import { defineStore } from 'pinia';
import { computed, ref, shallowRef } from 'vue';
import { changeAdminPassword, getAdminAccount, loginAdmin, logoutAdmin } from '../api/auth.js';

export const SESSION_KEY = 'admin-session';
const sessionFailureCodes = [200001, 200003, 200004, 200006];
const expiredMessage = '登录已过期，请重新登录。';

// 浏览器刷新后只读已保存的凭证和期限，账号角色需要重新核验。
function readCredentials() {
  try {
    const record = JSON.parse(sessionStorage.getItem(SESSION_KEY));
    if (
      typeof record?.accessToken === 'string' &&
      /^[a-zA-Z0-9._~-]+$/.test(record.accessToken) &&
      Number.isSafeInteger(record.expiresAt)
    )
      return record;
  } catch {
    // 浏览器禁用存储或保存过损坏内容时，按未登录处理。
  }
  return null;
}

// 存储不可用时维持本标签页的内存会话。
function saveCredentials(record) {
  try {
    if (record) sessionStorage.setItem(SESSION_KEY, JSON.stringify(record));
    else sessionStorage.removeItem(SESSION_KEY);
  } catch {
    // 不将存储故障当作业务请求失败。
  }
}

export const useAdminSession = defineStore('admin-session', () => {
  const account = shallowRef(null);
  const mustChangePassword = ref(false);
  const busy = ref(false);
  const notice = ref(null);
  const reauthRequired = ref(false);
  const workspaceRedirect = ref('');
  const workspaceLocked = computed(() => reauthRequired.value || Boolean(workspaceRedirect.value));
  let credentials = readCredentials();
  let pendingVerification = null;
  let pendingToast = null;

  const roleLabel = computed(() => (account.value?.role === 'admin' ? '管理员' : '运营人员'));

  // 页面菜单和按钮沿用原角色条件，接口权限仍由服务端判断。
  function canAccess(roles) {
    return roles.includes(account.value?.role);
  }

  // 请求层在发送前读取当前后台令牌。
  function getAccessToken() {
    return credentials?.accessToken ?? null;
  }

  // 本人资料保存成功后同步顶部栏，丢弃账号切换前发出的结果。
  function applySavedProfile(profile, accessToken) {
    if (!account.value || getAccessToken() !== accessToken || profile.id !== account.value.id) {
      return false;
    }
    account.value = {
      ...account.value,
      display_name: profile.display_name,
      avatar: profile.avatar,
    };
    return true;
  }

  function clearCredentials() {
    credentials = null;
    pendingVerification = null;
    saveCredentials(null);
  }

  // 撤销本地会话并清除当前工作区的身份。
  function clearSession(nextNotice = null, toast = null) {
    clearCredentials();
    reauthRequired.value = false;
    workspaceRedirect.value = '';
    account.value = null;
    mustChangePassword.value = false;
    notice.value = nextNotice;
    pendingToast = toast;
  }

  function isTokenExpired() {
    return Boolean(credentials && credentials.expiresAt <= Date.now());
  }

  function expireSession(canReauthenticate = false) {
    if (canReauthenticate && account.value && !mustChangePassword.value) {
      // 保留原账号所拥有的页面，立即删除已失效的凭证。
      clearCredentials();
      reauthRequired.value = true;
      return 'reauth';
    }
    const expired = { message: expiredMessage, type: 'error' };
    clearSession(expired, expired);
    return 'login';
  }

  function leaveLockedWorkspace(message = '') {
    clearSession(message ? { message, type: 'error' } : null);
    workspaceRedirect.value = 'login';
  }

  // 登录页只显示一次跨页轻提示，表单内的持续提示单独保留。
  function takeNoticeToast() {
    const toast = pendingToast;
    pendingToast = null;
    return toast;
  }

  // 登录和刷新入口共享一次本人查询。
  function verifyAccount() {
    if (pendingVerification) return pendingVerification;
    const record = credentials;
    if (!record) return Promise.resolve(false);
    const verification = getAdminAccount()
      .then((profile) => {
        if (credentials !== record) return false;
        if (record.expiresAt <= Date.now()) {
          expireSession();
          return false;
        }
        account.value = profile;
        mustChangePassword.value = profile.must_change_password;
        saveCredentials(record);
        return true;
      })
      .finally(() => {
        if (pendingVerification === verification) pendingVerification = null;
      });
    pendingVerification = verification;
    return verification;
  }

  // 进入受保护页面前核对期限，刷新后的首个页面会重新查询本人。
  function ensureSession(canReauthenticate = false) {
    if (!credentials) return Promise.resolve(false);
    if (isTokenExpired()) {
      expireSession(canReauthenticate);
      return Promise.resolve(false);
    }
    if (account.value) return Promise.resolve(true);
    return verifyAccount();
  }

  // 账号密码登录成功后读取本人，通过核验才持久化会话。
  async function signIn(username, password) {
    if (busy.value) return false;
    busy.value = true;
    notice.value = null;
    try {
      const requestedAt = Date.now();
      const token = await loginAdmin(username, password);
      const record = {
        accessToken: token.access_token,
        expiresAt: requestedAt + token.expires_in * 1000,
      };
      // 候选令牌只用于这次本人核验，工作区请求仍然处于锁定状态。
      const profile = await getAdminAccount(record.accessToken);
      if (record.expiresAt <= Date.now()) throw new Error(expiredMessage);
      if (
        reauthRequired.value &&
        (profile.id !== account.value.id ||
          profile.role !== account.value.role ||
          profile.must_change_password)
      ) {
        workspaceRedirect.value = profile.must_change_password ? 'change-password' : 'workbench';
      }
      credentials = record;
      account.value = profile;
      mustChangePassword.value = profile.must_change_password;
      saveCredentials(record);
      reauthRequired.value = false;
      return true;
    } catch (error) {
      if (
        reauthRequired.value &&
        username.toLowerCase() === account.value.username?.toLowerCase() &&
        [200004, 200006].includes(error.code)
      ) {
        leaveLockedWorkspace(error.message);
      }
      throw error;
    } finally {
      busy.value = false;
    }
  }

  // 改密成功后丢弃旧凭证，等待用新密码登录。
  async function updatePassword(oldPassword, newPassword) {
    if (busy.value) return false;
    busy.value = true;
    try {
      await changeAdminPassword(oldPassword, newPassword);
      clearSession({ message: '密码已修改，请使用新密码重新登录。', type: 'success' });
      return true;
    } finally {
      busy.value = false;
    }
  }

  // 退出成功后清会话，网络异常由页面保留当前登录并允许重试。
  async function signOut() {
    if (busy.value) return false;
    busy.value = true;
    try {
      await logoutAdmin();
      clearSession(null, { message: '已退出登录', type: 'success' });
      return true;
    } finally {
      busy.value = false;
    }
  }

  // 处理使用当前令牌的授权错误，旧请求的失败不会清除新会话。
  function handleAuthorizationError(error, sentToken, canReauthenticate = false) {
    if (sentToken !== getAccessToken()) return null;
    if (error.code === 200002 || (error.statusCode === 401 && !error.code)) {
      return expireSession(canReauthenticate);
    }
    if (sessionFailureCodes.includes(error.code)) {
      clearSession({ message: error.message, type: 'error' });
      return 'login';
    }
    if (error.code === 200008) {
      mustChangePassword.value = true;
      return 'change-password';
    }
    if (error.code === 200007) return 'forbidden';
    return null;
  }

  return {
    account,
    roleLabel,
    canAccess,
    mustChangePassword,
    busy,
    notice,
    reauthRequired,
    workspaceRedirect,
    workspaceLocked,
    getAccessToken,
    isTokenExpired,
    leaveLockedWorkspace,
    applySavedProfile,
    takeNoticeToast,
    ensureSession,
    signIn,
    updatePassword,
    signOut,
    handleAuthorizationError,
  };
});
