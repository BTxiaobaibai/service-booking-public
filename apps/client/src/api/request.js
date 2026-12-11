// 业务请求入口：统一接口地址、超时和成功/失败结构，原始响应不写入日志。
import { getStartupContext } from '../utils/startup-timing.js';

const apiBaseUrl = (import.meta.env?.VITE_API_BASE_URL || '').replace(/\/$/, '');
const diagnosticsEnabled = import.meta.env?.DEV === true;
let requestSequence = 0;

// 仅诊断本次涉及的公开读取。去掉查询串，项目编号只记成路由参数。
function getDiagnosticPath(path, method) {
  if (!diagnosticsEnabled || method !== 'GET') return '';
  const [route] = path.split(/[?#]/, 1);
  if (/^\/api\/services\/\d+$/.test(route)) return '/api/services/:service_id';
  return ['/api/store', '/api/services', '/api/services/home-preview'].includes(route) ? route : '';
}

function logRequest(trace, outcome, statusCode = null) {
  if (!diagnosticsEnabled || !trace) return;
  const now = Date.now();
  // eslint-disable-next-line no-console -- 仅开发联调用，字段不含原始地址和响应。
  console.info('[api]', {
    ...getStartupContext(now),
    requestId: trace.requestId,
    path: trace.path,
    elapsedMs: Math.max(0, now - trace.startedAt),
    outcome,
    statusCode,
  });
}

function classifyNetworkFailure(failure) {
  const detail = typeof failure?.errMsg === 'string' ? failure.errMsg : '';
  if (/\b(?:timeout|timed?\s+out|etimedout)\b/i.test(detail)) return 'timeout';
  if (/domain list|合法域名/i.test(detail)) return 'domain';
  return 'network';
}

// 请求错误承载体：页面可读取HTTP状态、后端编号、中文提示和安全字段错误。
export class RequestError extends Error {
  // 构造一次请求失败：没有收到HTTP响应时，状态和业务编号均为null。
  constructor(message, { statusCode = null, code = null, errors = [], retryAfter = null } = {}) {
    super(message);
    this.name = 'RequestError';
    this.statusCode = statusCode;
    this.code = code;
    this.errors = errors;
    this.retryAfter = retryAfter;
  }
}

// Bearer凭据只接受可见ASCII字符，避免把空白、换行或无效值放进请求头。
export function isUsableAccessToken(accessToken) {
  return typeof accessToken === 'string' && /^[!-~]+$/.test(accessToken);
}

// 判断统一业务响应：允许data为null、对象或数组，实际业务内容由对应API检查。
function isBusinessResponse(body) {
  return (
    body !== null &&
    typeof body === 'object' &&
    !Array.isArray(body) &&
    Number.isInteger(body.code) &&
    typeof body.message === 'string' &&
    Object.prototype.hasOwnProperty.call(body, 'data')
  );
}

// 429的Retry-After以整数秒返回，兼容各平台不同的响应头大小写。
function readRetryAfter(headers) {
  const raw = Object.entries(headers || {}).find(
    ([name]) => name.toLowerCase() === 'retry-after',
  )?.[1];
  if (!/^[0-9]+$/.test(String(raw))) return null;
  const seconds = Number(raw);
  return Number.isSafeInteger(seconds) && seconds > 0 ? seconds : null;
}

// JSON 请求和文件上传使用同一套业务结果及错误结构。
function readBusinessResponse(body, statusCode, headers) {
  if (!isBusinessResponse(body) || (body.code === 0 && !(statusCode >= 200 && statusCode < 300))) {
    throw new RequestError('服务返回的数据有误，请稍后重试。', { statusCode });
  }
  if (body.code === 0) return body;
  throw new RequestError(body.message || '操作未成功，请稍后重试。', {
    statusCode,
    code: body.code,
    errors: Array.isArray(body.data?.errors) ? body.data.errors : [],
    retryAfter: statusCode === 429 ? readRetryAfter(headers) : null,
  });
}

// 发起业务请求：仅访问当前配置的后端，成功保留code/message/data，失败统一抛RequestError。
export function request(path, { method = 'GET', data, timeout = 10000, accessToken } = {}) {
  return new Promise((resolve, reject) => {
    // 路径固定为应用内API，避免业务调用把用户资料发送到传入的第三方地址。
    if (typeof path !== 'string' || !path.startsWith('/api/')) {
      reject(new RequestError('请求地址配置有误，请稍后重试。'));
      return;
    }
    const header = {
      Accept: 'application/json',
      'Content-Type': 'application/json',
    };
    // 仅为调用方明确提供令牌的请求加入认证头，公开请求和主动登录不传此选项。
    if (accessToken !== undefined) {
      if (!isUsableAccessToken(accessToken)) {
        reject(new RequestError('请先登录后再操作。'));
        return;
      }
      header.Authorization = `Bearer ${accessToken}`;
    }
    const diagnosticPath = getDiagnosticPath(path, method);
    const trace = diagnosticPath
      ? {
          path: diagnosticPath,
          startedAt: Date.now(),
          requestId: ++requestSequence,
        }
      : null;
    logRequest(trace, 'pending');
    try {
      uni.request({
        url: apiBaseUrl + path,
        method,
        data,
        timeout,
        header,
        // 平台收到HTTP响应后仍须检查状态和业务编号，422等也可能进入此回调。
        success(response) {
          const statusCode = Number.isInteger(response.statusCode) ? response.statusCode : null;
          const body = response.data;
          const httpSuccess = statusCode >= 200 && statusCode < 300;
          const validBody = isBusinessResponse(body);
          const outcome = !httpSuccess
            ? 'http-error'
            : !validBody
              ? 'invalid-response'
              : body.code === 0
                ? 'success'
                : 'business-error';
          logRequest(trace, outcome, statusCode);
          try {
            resolve(readBusinessResponse(body, statusCode, response.header));
          } catch (error) {
            reject(error);
          }
        },
        // 识别失败类别，只输出安全中文提示，原始平台错误留在回调内。
        fail(failure) {
          const outcome = classifyNetworkFailure(failure);
          logRequest(trace, outcome);
          const message =
            outcome === 'timeout' ? '连接超时，请稍后重试。' : '连接失败，请检查网络后重试。';
          reject(new RequestError(message));
        },
      });
    } catch {
      logRequest(trace, 'request-error');
      reject(new RequestError('请求暂时无法发出，请稍后重试。'));
    }
  });
}

// 将本地图片作为 image 字段发给项目后端，由平台自动生成 multipart 边界。
export function uploadImage(path, filePath, accessToken) {
  return new Promise((resolve, reject) => {
    if (typeof path !== 'string' || !path.startsWith('/api/')) {
      reject(new RequestError('请求地址配置有误，请稍后重试。'));
      return;
    }
    if (!isUsableAccessToken(accessToken)) {
      reject(new RequestError('请先登录后再操作。'));
      return;
    }
    try {
      uni.uploadFile({
        url: apiBaseUrl + path,
        filePath,
        name: 'image',
        timeout: 30000,
        header: {
          Accept: 'application/json',
          Authorization: `Bearer ${accessToken}`,
        },
        // 平台将上传响应正文交付为字符串，解析后复用 JSON 请求的业务校验。
        success(response) {
          const statusCode = Number.isInteger(response.statusCode) ? response.statusCode : null;
          let body;
          try {
            body = JSON.parse(response.data);
          } catch {
            reject(
              new RequestError('服务返回的数据有误，请稍后重试。', {
                statusCode,
              }),
            );
            return;
          }
          try {
            resolve(readBusinessResponse(body, statusCode));
          } catch (error) {
            reject(error);
          }
        },
        // 把平台网络错误转换成面向用户的提示，不输出本地路径。
        fail(failure) {
          const message =
            classifyNetworkFailure(failure) === 'timeout'
              ? '上传连接超时，请稍后重试。'
              : '暂时无法上传头像，请检查网络后重试。';
          reject(new RequestError(message));
        },
      });
    } catch {
      reject(new RequestError('暂时无法上传头像，请稍后重试。'));
    }
  });
}
