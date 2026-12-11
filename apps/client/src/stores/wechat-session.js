// 微信会话：统一处理登录前隐私授权、本人核验、续签和受保护操作。
import { defineStore } from 'pinia';
import { ref, shallowRef } from 'vue';
import { isUsableAccessToken, RequestError } from '../api/request.js';
import {
  closeWechatAccount,
  getWechatLoginCode,
  getWechatMe,
  loginWechat,
  logoutWechat,
  renewWechat,
} from '../api/wechat-auth.js';
import { saveWechatProfile } from '../api/wechat-profile.js';
import { forgetStoreCancellationNotices } from '../utils/store-cancellation-notices.js';
import {
  getWechatPrivacyRequirement,
  requireWechatPrivacyAuthorization,
} from '../utils/wechat-privacy.js';

const storageKey = 'wechat-session';
const invalidSessionCodes = new Set([200001, 200002, 200003]);
const unavailableAccountCode = 200004;
const revokedTokenCode = 200003;
const renewWithinMs = 30_000;
const reauthMessage = '登录已失效，请重新登录。';
const unavailableMessage = '当前账号无法使用，请联系管理员。';

function isSessionRecord(record) {
  return (
    isUsableAccessToken(record?.accessToken) &&
    Number.isSafeInteger(record.expiresAt) &&
    record.expiresAt > 0
  );
}

// 读取和识别过期是两件事，已有格式正确但已到期的令牌仍要提示重新登录。
function readStoredSession() {
  try {
    const record = uni.getStorageSync(storageKey);
    return isSessionRecord(record)
      ? { accessToken: record.accessToken, expiresAt: record.expiresAt }
      : null;
  } catch {
    return null;
  }
}

function rememberSession(record) {
  try {
    uni.setStorageSync(storageKey, record);
  } catch {
    // 本地不可写时仍可在本次运行中使用已验证会话。
  }
}

function forgetSession() {
  try {
    uni.removeStorageSync(storageKey);
  } catch {
    // 清理内存仍然生效。下次读取旧记录时，后端会重新校验其有效性。
  }
}

function failureMessage(error, fallback) {
  return error instanceof RequestError ? error.message : fallback;
}

export const useWechatSession = defineStore('wechatSession', () => {
  const user = shallowRef(null);
  const hasSession = ref(false);
  const busy = ref('');
  const message = ref('');
  const needsReauth = ref(false);
  const sessionEndReason = ref('');
  const accountConfirmOpen = ref(false);
  // Token 留在当前 store 的闭包，不进入公开页面状态或本人资料。
  let credentials = null;
  let lastVerifiedSession = null;
  let restored = false;
  let operation = 0;
  let pendingCheck = null;
  let sessionGeneration = 0;
  let renewAttempted = null;

  // 切换令牌记录，新的令牌才可再次尝试后台续签。
  function setCredentials(record) {
    if (credentials !== record) renewAttempted = null;
    credentials = record;
    hasSession.value = Boolean(record);
  }

  // 从本机读取之前核验过的记录，游客没有记录时不发身份请求。
  function restoreStoredSession() {
    if (restored) return;
    restored = true;
    lastVerifiedSession = readStoredSession();
    setCredentials(lastVerifiedSession);
  }

  // 本人校验或续期成功后，缓存当前令牌作为下次进入时的会话凭证。
  function persistVerifiedSession() {
    lastVerifiedSession = credentials;
    rememberSession(lastVerifiedSession);
  }

  // 结束当前会话。自然到期时可保留旧凭证，仅供下次进应用时证明原会话。
  function endSession(text, reason, keepVerifiedSession = false) {
    sessionGeneration++;
    setCredentials(null);
    if (!keepVerifiedSession) {
      lastVerifiedSession = null;
      forgetSession();
    }
    sessionEndReason.value = reason;
    user.value = null;
    message.value = text;
    needsReauth.value = reason === 'expired';
  }

  function begin(kind) {
    busy.value = kind;
    message.value = '';
    pendingCheck = null;
    return ++operation;
  }

  function finish(ticket) {
    if (ticket !== operation) return;
    busy.value = '';
    pendingCheck = null;
  }

  function isInvalidSession(error) {
    return (
      error instanceof RequestError &&
      error.statusCode === 401 &&
      invalidSessionCodes.has(error.code)
    );
  }

  function isUnavailableAccount(error) {
    return (
      error instanceof RequestError &&
      error.statusCode === 401 &&
      error.code === unavailableAccountCode
    );
  }

  // 用当前凭据的期限本地阻止已到期的业务请求。
  function checkCurrentExpiry() {
    if (!credentials || credentials.expiresAt > Date.now()) return false;
    endSession(reauthMessage, 'expired', true);
    return true;
  }

  // 退出、换号或会话失效令旧结果无效，同一次会话内续签仍可完成原业务。
  function handleProtectedError(error, record, generation, fallback) {
    if (generation !== sessionGeneration) return;
    if (isUnavailableAccount(error)) {
      endSession(unavailableMessage, 'unavailable');
    } else if (isInvalidSession(error)) {
      if (record === credentials || error.code === revokedTokenCode) {
        endSession(reauthMessage, 'expired');
      } else {
        message.value = '登录已更新，请重试。';
      }
    } else {
      message.value = failureMessage(error, fallback);
    }
  }

  // 异步续签只替换发起时仍有效的会话，旧请求继续使用原令牌。
  async function renewSession(record, generation) {
    const requestedAt = Date.now();
    try {
      const { data } = await renewWechat(record.accessToken);
      if (credentials !== record || generation !== sessionGeneration) return;
      if (data.access_token === record.accessToken) return;
      const next = {
        accessToken: data.access_token,
        expiresAt: requestedAt + data.expires_in * 1000,
      };
      if (next.expiresAt <= record.expiresAt) return;
      setCredentials(next);
      persistVerifiedSession();
    } catch (error) {
      if (credentials !== record || generation !== sessionGeneration) return;
      if (
        isUnavailableAccount(error) ||
        (isInvalidSession(error) && error.code === revokedTokenCode)
      ) {
        handleProtectedError(error, record, generation, '暂时无法续期。');
      }
      if (import.meta.env?.DEV) {
        // eslint-disable-next-line no-console -- 仅开发诊断，勿记录令牌、头像路径及原始消息。
        console.warn('[auth-renew]', {
          statusCode: error instanceof RequestError ? error.statusCode : null,
          code: error instanceof RequestError ? error.code : null,
        });
      }
    }
  }

  // 本人查询、文字保存和上传共用预检，每份令牌只有一次后台续签尝试。
  function prepareProtectedRequest(record) {
    if (checkCurrentExpiry()) return false;
    const remaining = record.expiresAt - Date.now();
    if (user.value && remaining > 0 && remaining < renewWithinMs && renewAttempted !== record) {
      renewAttempted = record;
      void renewSession(record, sessionGeneration);
    }
    return true;
  }

  // /me 是账号资料的来源。退出发起后，新操作编号会让之前的查询结果失效。
  async function verify(ticket, record) {
    if (!prepareProtectedRequest(record)) return false;
    const generation = sessionGeneration;
    try {
      const { data } = await getWechatMe(record.accessToken);
      if (ticket !== operation || generation !== sessionGeneration || checkCurrentExpiry())
        return false;
      if (!data.is_active) {
        endSession(unavailableMessage, 'unavailable');
        return false;
      }
      user.value = data;
      sessionEndReason.value = '';
      needsReauth.value = false;
      persistVerifiedSession();
      return true;
    } catch (error) {
      if (ticket === operation) {
        handleProtectedError(error, record, generation, '暂时无法验证登录，请重试。');
      }
      return false;
    }
  }

  // 页面显示时复核现有令牌，和应用入口并行时复用同一次本人查询。
  function refresh() {
    restoreStoredSession();
    if (pendingCheck) return pendingCheck;
    if (!credentials || busy.value) return Promise.resolve(false);
    const ticket = begin('check');
    pendingCheck = verify(ticket, credentials).finally(() => finish(ticket));
    return pendingCheck;
  }

  // 应用回前台时尝试恢复。临时失败留给下次进入或主动登录重试。
  async function restoreOnOpen() {
    restoreStoredSession();
    if (busy.value || needsReauth.value || accountConfirmOpen.value) return false;
    if (credentials && credentials.expiresAt > Date.now()) {
      return user.value ? true : refresh();
    }
    if (!lastVerifiedSession) return false;
    if (credentials) endSession('', 'expired', true);
    return login(lastVerifiedSession);
  }

  // 主动登录用新码换令牌，自动恢复额外带旧令牌给后端核对当前版本。
  async function login(previous = null) {
    if (busy.value || credentials) return false;
    restored = true;
    needsReauth.value = false;
    const ticket = begin('login');
    try {
      // 静默恢复不打断公开浏览，主动登录则允许微信按需弹出原生授权。
      const authorized = previous
        ? (await getWechatPrivacyRequirement()) === false
        : await requireWechatPrivacyAuthorization();
      if (!authorized) {
        if (!previous) message.value = '未完成隐私授权，暂未登录。';
        return false;
      }
      const code = await getWechatLoginCode();
      const requestedAt = Date.now();
      const { data } = await loginWechat(code, previous?.accessToken);
      const record = {
        accessToken: data.access_token,
        expiresAt: requestedAt + data.expires_in * 1000,
      };
      setCredentials(record);
      // 本人验证完成再持久化。若暂时失败，可用内存令牌重试 /me。
      return await verify(ticket, record);
    } catch (error) {
      if (isUnavailableAccount(error)) {
        endSession(unavailableMessage, 'unavailable');
      } else if (previous && isInvalidSession(error)) {
        endSession(reauthMessage, 'expired');
        dismissReauth();
      } else {
        message.value = failureMessage(error, '微信登录未完成，请重试。');
      }
      return false;
    } finally {
      finish(ticket);
    }
  }

  async function logout() {
    if (!credentials || (busy.value && busy.value !== 'check')) return false;
    const record = credentials;
    const ticket = begin('logout');
    sessionGeneration++;
    try {
      await logoutWechat(record.accessToken);
      endSession('已退出登录，此账号的其他设备也需重新登录。', 'logout');
      return true;
    } catch (error) {
      if (isUnavailableAccount(error)) endSession(unavailableMessage, 'unavailable');
      else if (isInvalidSession(error)) endSession('本机登录已失效。', 'logout');
      else message.value = '退出结果未确认，请重试。';
      return false;
    } finally {
      finish(ticket);
    }
  }

  // 注销只为刚确认的账号提交，成功后清除凭据、恢复记录和本人资料。
  async function closeAccount(code, expectedUserId) {
    const record = credentials;
    if (
      !record ||
      !user.value ||
      user.value.id !== expectedUserId ||
      busy.value ||
      checkCurrentExpiry()
    ) {
      return false;
    }
    const ticket = begin('closure');
    const generation = sessionGeneration;
    try {
      await closeWechatAccount(code, record.accessToken);
      if (generation !== sessionGeneration) return false;
      forgetStoreCancellationNotices(expectedUserId);
      endSession('账号已注销。', 'closed');
      return true;
    } catch (error) {
      if (generation !== sessionGeneration) return false;
      if (isInvalidSession(error) || isUnavailableAccount(error)) {
        handleProtectedError(error, record, generation, '暂时无法确认注销结果，请重试。');
        return false;
      }
      throw error;
    } finally {
      finish(ticket);
    }
  }

  // 顾客预约等受保护操作复用当前已核验会话，令牌只在回调内使用。
  async function runProtectedRequest(send) {
    const record = credentials;
    if (!user.value || !record || !prepareProtectedRequest(record)) return null;
    const generation = sessionGeneration;
    try {
      const result = await send(record.accessToken, user.value.id);
      return generation === sessionGeneration ? result : null;
    } catch (error) {
      if (generation !== sessionGeneration) return null;
      if (isInvalidSession(error) || isUnavailableAccount(error)) {
        handleProtectedError(error, record, generation, '登录状态不可用，请重试。');
        if (generation !== sessionGeneration) return null;
      }
      throw error;
    }
  }

  // 资料页保存后仅更新本人对应字段，令牌和账号状态仍由会话统一维护。
  async function saveProfile(field, value) {
    const record = credentials;
    if (!user.value || !record || busy.value || !prepareProtectedRequest(record)) return false;
    const ticket = begin('save');
    const generation = sessionGeneration;
    try {
      const patch = await saveWechatProfile(field, value, record.accessToken, user.value.id);
      if (generation !== sessionGeneration) return false;
      user.value = { ...user.value, ...patch };
      return true;
    } catch (error) {
      handleProtectedError(error, record, generation, '资料暂时无法保存，请重试。');
      return false;
    } finally {
      finish(ticket);
    }
  }

  // 消费一次失效提示，稍后仍可从受保护页面主动登录。
  function dismissReauth() {
    needsReauth.value = false;
  }

  // 复用同页登录和手动重试，已有未核验令牌时只重新查询本人。
  function continueSignIn() {
    dismissReauth();
    return hasSession.value ? refresh() : login();
  }

  return {
    user,
    hasSession,
    busy,
    message,
    needsReauth,
    sessionEndReason,
    accountConfirmOpen,
    checkCurrentExpiry,
    continueSignIn,
    restoreOnOpen,
    refresh,
    login,
    logout,
    closeAccount,
    saveProfile,
    runProtectedRequest,
    dismissReauth,
  };
});
