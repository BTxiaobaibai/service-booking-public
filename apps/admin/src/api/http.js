// 后台请求：统一校验目标、携带后台凭证并转换接口错误。
import axios from 'axios';
import { RequestError, readResponse } from './response.js';

export { RequestError, getFieldError } from './response.js';

const apiBaseUrl = import.meta.env?.VITE_API_BASE_URL;
const managementPath = /^\/api\/admin\/[a-zA-Z0-9_/-]+$/;
let session;
const interruptedSessionMessage = '登录恢复后，请重试刚才的操作。';

// 注入会话读取和异常处理，让请求层不依赖页面或路由。
export function configureRequestSession(value) {
  session = value;
}

export const http = axios.create({ baseURL: apiBaseUrl, timeout: 12_000 });

// 校验管理路径，在调用配置中的 API 时附上当前后台凭证。
http.interceptors.request.use((config) => {
  if (config.baseURL !== apiBaseUrl || !managementPath.test(config.url ?? '')) {
    throw new RequestError('后台接口地址不正确。');
  }
  config.headers.delete('Authorization');
  // 新令牌必须先通过本人核验，且只能借此例外调用 GET /me。
  if (
    config.accountVerificationToken &&
    config.method === 'get' &&
    config.url === '/api/admin/auth/me'
  ) {
    config.headers.set('Authorization', 'Bearer ' + config.accountVerificationToken);
  } else if (config.skipAuth !== true) {
    if (session?.isWorkspaceLocked()) throw new RequestError(interruptedSessionMessage, 401);
    const token = session?.getAccessToken();
    if (token && session.isTokenExpired()) {
      const error = new RequestError('登录已过期，请重新登录。', 401);
      const destination = session.onAuthorizationError(error, token);
      if (destination === 'reauth') error.message = interruptedSessionMessage;
      throw error;
    }
    if (token) {
      config.headers.set('Authorization', 'Bearer ' + token);
      config.sentAccessToken = token;
    }
  }
  return config;
});

// 保留后端公开错误字段，隔离含有密码或凭证的原始 Axios 对象。
function handleResponseError(error) {
  if (error instanceof RequestError) throw error;
  const response = error.response;
  if (!response) {
    const message =
      error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT'
        ? '请求超时，请稍后重试。'
        : '暂时无法连接后台，请检查网络后重试。';
    throw new RequestError(message);
  }
  const body = response.data;
  const retryHeader = response.headers?.['retry-after'];
  const retrySeconds = /^[1-9]\d*$/.test(String(retryHeader)) ? Number(retryHeader) : null;
  const code = Number.isInteger(body?.code) ? body.code : null;
  const message =
    typeof body?.message === 'string' && body.message ? body.message : '请求未完成，请稍后重试。';
  const errors = Array.isArray(body?.data?.errors) ? body.data.errors : [];
  const failure = new RequestError(message, response.status, code, errors, retrySeconds);
  const sentToken = error.config?.sentAccessToken;
  if (sentToken && session?.onAuthorizationError(failure, sentToken) === 'reauth') {
    failure.message = interruptedSessionMessage;
  }
  throw failure;
}

http.interceptors.response.use(readResponse, handleResponseError);
