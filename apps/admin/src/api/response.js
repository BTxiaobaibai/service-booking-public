// 后台共用响应格式：解析业务成功结果及字段提示。
export class RequestError extends Error {
  constructor(message, statusCode = null, code = null, errors = [], retryAfter = null) {
    super(message);
    this.name = 'RequestError';
    this.statusCode = statusCode;
    this.code = code;
    this.errors = errors;
    this.retryAfter = retryAfter;
  }
}

// 从后端结构化错误中取出指定表单字段的提示。
export function getFieldError(error, field) {
  for (const item of error?.errors ?? []) {
    if (Array.isArray(item?.loc) && item.loc.at(-1) === field && typeof item.message === 'string')
      return item.message;
  }
  return '';
}

// 登录直接返回令牌对象，其余接口读取现有业务响应外层。
export function readResponse(response) {
  const data = response.data;
  if (response.config.responseKind === 'token') return data;
  if (data?.code !== 0 || typeof data.message !== 'string' || !Object.hasOwn(data, 'data')) {
    throw new RequestError('后台接口返回的数据格式不正确。', response.status);
  }
  return data;
}
