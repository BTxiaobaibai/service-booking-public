// 微信隐私：复用平台授权与正文入口，本机只记录首页授权提示是否已处理。
const homeNoticeKey = 'wechat-home-privacy-notice-handled';
let homeNoticeRequested = false;
let pendingAuthorization = null;

// 首页和静默恢复查询微信授权状态，无法判断时允许继续公开浏览。
export function getWechatPrivacyRequirement() {
  if (typeof wx === 'undefined' || typeof wx.getPrivacySetting !== 'function') {
    return Promise.resolve(null);
  }
  return new Promise((resolve) => {
    wx.getPrivacySetting({
      success(result) {
        const required = result?.needAuthorization;
        resolve(typeof required === 'boolean' ? required : null);
      },
      fail: () => resolve(null),
    });
  }).catch(() => null);
}

// 共用微信原生授权，区分通过、明确拒绝和平台无法完成授权。
export function requireWechatPrivacyAuthorization() {
  if (pendingAuthorization) return pendingAuthorization;
  if (typeof wx === 'undefined' || typeof wx.requirePrivacyAuthorize !== 'function') {
    return Promise.resolve(null);
  }
  pendingAuthorization = new Promise((resolve) => {
    wx.requirePrivacyAuthorize({
      success: () => resolve(true),
      // 微信原生直弹隐私框以 104 表示用户未同意，其他失败留给下次尝试。
      fail: (error) => resolve(error?.errno === 104 || error?.errCode === 104 ? false : null),
    });
  })
    .catch(() => null)
    .finally(() => {
      pendingAuthorization = null;
    });
  return pendingAuthorization;
}

// 首页就绪时请求一次原生提示，拒绝后仍可浏览，主动登录可以再次请求授权。
export async function showInitialWechatPrivacyNotice() {
  if (
    homeNoticeRequested ||
    typeof wx === 'undefined' ||
    typeof wx.requirePrivacyAuthorize !== 'function'
  ) {
    return;
  }
  homeNoticeRequested = true;
  try {
    if (uni.getStorageSync(homeNoticeKey) === true) return;
  } catch {
    // 本机读取失败时，本次运行仍只从首页请求一次。
  }
  // 指引未生效时，微信可能报告无需授权。此时留待下次重新进入检查。
  if ((await getWechatPrivacyRequirement()) !== true) return;
  const result = await requireWechatPrivacyAuthorization();
  if (result === null) return;
  try {
    uni.setStorageSync(homeNoticeKey, true);
  } catch {
    // 写入失败不影响浏览或主动登录。
  }
}

// 账号与隐私菜单打开微信后台维护的正文，阅读本身不会同意授权。
export function openWechatPrivacyContract() {
  if (typeof wx === 'undefined' || typeof wx.openPrivacyContract !== 'function') {
    return Promise.resolve(false);
  }
  return new Promise((resolve) => {
    wx.openPrivacyContract({
      success: () => resolve(true),
      fail: () => resolve(false),
    });
  }).catch(() => false);
}
