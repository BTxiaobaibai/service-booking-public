// 微信认证接口：登录、续期、查询本人、退出和注销使用统一业务响应。
import { isUsableAccessToken, request, RequestError } from './request.js';

const wechatAuthPath = '/api/wechat/auth';
const wechatRoles = new Set(['customer', 'operator', 'admin']);

function isWechatLoginCode(code) {
  return typeof code === 'string' && code.trim() !== '' && code.length <= 512;
}

// 每次登录重新获取微信临时码。平台原始异常可能含内部信息，不交给页面。
export function getWechatLoginCode() {
  return new Promise((resolve, reject) => {
    // #ifdef MP-WEIXIN
    if (typeof uni !== 'undefined' && typeof uni.login === 'function') {
      const loginFailure = () => reject(new RequestError('暂时无法登录微信，请重试。'));
      try {
        uni.login({
          provider: 'weixin',
          success(result) {
            if (isWechatLoginCode(result?.code)) {
              resolve(result.code);
            } else {
              loginFailure();
            }
          },
          fail: loginFailure,
        });
      } catch {
        loginFailure();
      }
      return;
    }
    // #endif
    reject(new RequestError('请在微信小程序中登录。'));
  });
}

// 主动登录只提交新码，自动登录同时提交上次已核验的微信令牌。
export async function loginWechat(code, previousToken = undefined) {
  if (!isWechatLoginCode(code)) {
    throw new RequestError('暂时无法取得微信登录凭据，请重试。');
  }
  return readWechatToken(
    await request(`${wechatAuthPath}/login`, {
      method: 'POST',
      data: { code },
      accessToken: previousToken,
    }),
  );
}

// 续签使用仍有效的微信令牌，无需提交微信临时码。
export async function renewWechat(accessToken) {
  return readWechatToken(
    await request(`${wechatAuthPath}/renew`, { method: 'POST', accessToken: accessToken ?? null }),
  );
}

// 登录和续期都返回服务端签发的令牌及实际剩余秒数。
function readWechatToken(result) {
  const { data } = result;
  if (
    !isUsableAccessToken(data?.access_token) ||
    data.token_type !== 'bearer' ||
    !Number.isSafeInteger(data.expires_in) ||
    data.expires_in <= 0
  ) {
    throw new RequestError('登录结果暂时无法使用，请重试。');
  }
  return result;
}

// 已登录的“我的”资料只读取当前微信账号，不接收客户端指定的用户 ID。
export async function getWechatMe(accessToken) {
  const result = await request(`${wechatAuthPath}/me`, { accessToken: accessToken ?? null });
  const { data } = result;
  if (
    !Number.isSafeInteger(data?.id) ||
    data.id <= 0 ||
    !wechatRoles.has(data.role) ||
    typeof data.is_active !== 'boolean'
  ) {
    throw new RequestError('账号资料暂时无法显示，请重试。');
  }
  return result;
}

// 服务端撤销账号此前签发的令牌，成功后页面可清除自己的登录状态。
export async function logoutWechat(accessToken) {
  const result = await request(`${wechatAuthPath}/logout`, {
    method: 'POST',
    accessToken: accessToken ?? null,
  });
  if (result.data !== null) {
    throw new RequestError('退出结果暂时无法确认，请重试。');
  }
  return result;
}

// 注销页弹出最终确认前，只读取当前账号是否可注销。
export async function checkWechatAccountClosure(accessToken) {
  const result = await request(`${wechatAuthPath}/account-closure`, {
    accessToken: accessToken ?? null,
  });
  if (result.data !== null) {
    throw new RequestError('暂时无法核对注销条件，请重试。');
  }
  return result;
}

// 用户二次确认后只提交当前微信新临时码，由后端再次检查并执行清理。
export async function closeWechatAccount(code, accessToken) {
  if (!isWechatLoginCode(code)) {
    throw new RequestError('暂时无法验证当前微信身份，请重试。');
  }
  const result = await request(`${wechatAuthPath}/account-closure`, {
    method: 'POST',
    data: { code, confirm: true },
    accessToken: accessToken ?? null,
  });
  if (result.data !== null) {
    throw new RequestError('暂时无法确认注销结果，请重试。');
  }
  return result;
}
