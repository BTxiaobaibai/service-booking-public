// 微信会话回归：模拟微信隐私授权、平台请求、令牌续签、退出、注销和资料保存。
import assert from 'node:assert/strict';
import { afterEach, beforeEach, test } from 'node:test';
import { createPinia, setActivePinia } from 'pinia';
import { checkWechatAccountClosure } from '../src/api/wechat-auth.js';
import { useWechatSession } from '../src/stores/wechat-session.js';
import {
  openWechatPrivacyContract,
  showInitialWechatPrivacyNotice,
} from '../src/utils/wechat-privacy.js';

const storageKey = 'wechat-session';
const token = 'test-wechat-token';
const profile = {
  id: 42,
  display_name: null,
  role: 'customer',
  is_active: true,
  booking_phone_masked: null,
  booking_restricted_until: null,
  avatar: null,
};

let storage;
let requests;
let codeCalls;
let respond;
let uploads;
let privacyRequired;
let privacyPrompts;
let privacyChecks;
let policyViews;

function reply(request, data, statusCode = 200, code = 0, message = '成功。') {
  request.success({ statusCode, data: { code, message, data } });
}

function expectRequest({ url, method, header }, path, expectedMethod, auth) {
  assert.equal(url, '/api/wechat/auth/' + path);
  assert.equal(method, expectedMethod);
  assert.equal(header.Authorization, auth ? 'Bearer ' + token : undefined);
}

// 在本地放置尚未核验的会话，调整有效期以触发续签窗口。
function keepValidSession(remainingMs = 60_000) {
  storage.set(storageKey, {
    accessToken: token,
    expiresAt: Date.now() + remainingMs,
  });
}

// 将续签留在请求队列中，由用例决定返回时间及结果。
function deferRenewal() {
  keepValidSession(20_000);
  const oneRequest = respond;
  respond = (request) => {
    if (!request.url.endsWith('/renew')) oneRequest(request);
  };
  return useWechatSession();
}

// 等待后台续签处理本轮响应，不用真实计时等待令牌到期。
function settleRenewal() {
  return new Promise((resolve) => setImmediate(resolve));
}

beforeEach(() => {
  setActivePinia(createPinia());
  storage = new Map();
  requests = [];
  uploads = [];
  codeCalls = 0;
  privacyRequired = false;
  privacyPrompts = [];
  privacyChecks = 0;
  policyViews = 0;
  globalThis.wx = {
    // 已同意时平台立即成功，需要同意时等待测试模拟用户选择。
    requirePrivacyAuthorize(options) {
      if (privacyRequired) {
        privacyPrompts.push(options);
      } else {
        options.success();
      }
    },
    // 静默恢复查询微信状态，由测试决定是否还需要弹窗。
    getPrivacySetting({ success }) {
      privacyChecks += 1;
      success({ needAuthorization: privacyRequired });
    },
    // 模拟成功打开微信维护的隐私指引。
    openPrivacyContract({ success }) {
      policyViews += 1;
      success();
    },
  };
  respond = (request) => {
    if (request.url.endsWith('/login')) {
      reply(request, {
        access_token: token,
        token_type: 'bearer',
        expires_in: 1800,
      });
    } else if (request.url.endsWith('/me')) {
      reply(request, profile);
    } else {
      reply(request, null);
    }
  };
  globalThis.uni = {
    login({ success }) {
      codeCalls += 1;
      success({ code: 'mock-native-code-' + codeCalls });
    },
    request(options) {
      requests.push(options);
      respond(options);
    },
    // 模拟平台上传回调，上传协议的 data 是 JSON 字符串。
    uploadFile(options) {
      uploads.push(options);
    },
    getStorageSync: (key) => storage.get(key),
    setStorageSync: (key, data) => storage.set(key, data),
    removeStorageSync: (key) => storage.delete(key),
  };
});

afterEach(() => {
  delete globalThis.uni;
  delete globalThis.wx;
  setActivePinia(undefined);
});

test('home denial keeps browsing, login asks again and consent precedes the login code', async () => {
  privacyRequired = true;
  const session = useWechatSession();
  const initialNotice = showInitialWechatPrivacyNotice();
  await new Promise((resolve) => setImmediate(resolve));
  const firstLogin = session.continueSignIn();
  assert.equal(privacyPrompts.length, 1);
  assert.equal(codeCalls, 0);
  privacyPrompts[0].fail({ errno: 104 });
  await initialNotice;
  assert.equal(await firstLogin, false);
  assert.equal(session.user, null);
  assert.equal(requests.length, 0);

  await showInitialWechatPrivacyNotice();
  assert.equal(privacyPrompts.length, 1);
  assert.equal(storage.get('wechat-home-privacy-notice-handled'), true);

  const manualLogin = session.continueSignIn();
  assert.equal(await session.continueSignIn(), false);
  assert.equal(privacyPrompts.length, 2);
  assert.equal(codeCalls, 0);
  privacyRequired = false;
  privacyPrompts[1].success();
  assert.equal(await manualLogin, true);
  assert.equal(codeCalls, 1);
  expectRequest(requests[0], 'login', 'POST', false);

  assert.equal(await session.logout(), true);
  assert.equal(await session.continueSignIn(), true);
  assert.equal(privacyPrompts.length, 2);
  assert.equal(codeCalls, 2);
});

test('home leaves unreviewed or failed privacy prompts eligible after reopening', async () => {
  const noticeKey = 'wechat-home-privacy-notice-handled';
  storage.set('wechat-home-privacy-notice-requested', true);
  const beforeApproval = await import('../src/utils/wechat-privacy.js?before-approval');
  await beforeApproval.showInitialWechatPrivacyNotice();
  assert.equal(privacyChecks, 1);
  assert.equal(privacyPrompts.length, 0);
  assert.equal(storage.has(noticeKey), false);

  privacyRequired = true;
  const afterApproval = await import('../src/utils/wechat-privacy.js?after-approval');
  const failedNotice = afterApproval.showInitialWechatPrivacyNotice();
  await new Promise((resolve) => setImmediate(resolve));
  privacyPrompts[0].fail({ errno: 112 });
  await failedNotice;
  assert.equal(storage.has(noticeKey), false);

  const reopened = await import('../src/utils/wechat-privacy.js?reopened');
  const notice = reopened.showInitialWechatPrivacyNotice();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(privacyPrompts.length, 2);
  privacyRequired = false;
  privacyPrompts[1].success();
  await notice;
  assert.equal(storage.get(noticeKey), true);
  assert.equal(codeCalls, 0);
  assert.equal(requests.length, 0);
});

test('silent recovery waits for manual login when privacy consent is required', async () => {
  keepValidSession(-1000);
  privacyRequired = true;
  const session = useWechatSession();
  assert.equal(await session.restoreOnOpen(), false);
  assert.equal(privacyChecks, 1);
  assert.equal(session.needsReauth, false);
  assert.equal(privacyPrompts.length, 0);
  assert.equal(requests.length, 0);
  assert.equal(codeCalls, 0);
  assert.equal(storage.has(storageKey), true);

  const manualLogin = session.continueSignIn();
  assert.equal(privacyPrompts.length, 1);
  privacyPrompts[0].fail();
  assert.equal(await manualLogin, false);
  assert.equal(codeCalls, 0);
});

test('reading the privacy contract neither checks authorization nor logs in', async () => {
  privacyRequired = true;
  assert.equal(await openWechatPrivacyContract(), true);
  assert.equal(policyViews, 1);
  assert.equal(privacyChecks, 0);
  assert.equal(privacyPrompts.length, 0);
  assert.equal(requests.length, 0);
  assert.equal(codeCalls, 0);
});

test('visitor makes no identity request; login verifies me before persisting and restart restores only by me', async () => {
  const session = useWechatSession();
  assert.equal(await session.restoreOnOpen(), false);
  assert.equal(await session.refresh(), false);
  assert.equal(requests.length, 0);
  assert.equal(codeCalls, 0);
  assert.equal(await session.login(), true);
  assert.deepEqual(session.user, profile);
  expectRequest(requests[0], 'login', 'POST', false);
  assert.deepEqual(requests[0].data, { code: 'mock-native-code-1' });
  expectRequest(requests[1], 'me', 'GET', true);
  const stored = storage.get(storageKey);
  assert.deepEqual(Object.keys(stored).sort(), ['accessToken', 'expiresAt']);
  assert.equal(stored.accessToken, token);
  assert.ok(stored.expiresAt > Date.now());

  setActivePinia(createPinia());
  const reopened = useWechatSession();
  assert.equal(reopened.user, null);
  assert.equal(await reopened.restoreOnOpen(), true);
  assert.equal(reopened.user.id, profile.id);
  expectRequest(requests[2], 'me', 'GET', true);
  assert.equal(codeCalls, 1);
});

test('reopen takes a fresh WeChat code and uses the saved token as continuity proof once', async () => {
  keepValidSession(-24 * 60 * 60 * 1000);
  const session = useWechatSession();
  const restoring = session.restoreOnOpen();
  assert.equal(await session.restoreOnOpen(), false);
  assert.equal(await session.refresh(), false);
  assert.equal(await restoring, true);
  assert.equal(session.needsReauth, false);
  assert.equal(codeCalls, 1);
  assert.equal(requests.length, 2);
  expectRequest(requests[0], 'login', 'POST', true);
  expectRequest(requests[1], 'me', 'GET', true);
  assert.equal(storage.get(storageKey).accessToken, token);
  assert.ok(storage.get(storageKey).expiresAt > Date.now());
});

test('revoked auto login clears the saved session and leaves the user signed out on reopen', async () => {
  keepValidSession(-1000);
  respond = (request) => reply(request, null, 401, 200003, '登录已退出。');
  const session = useWechatSession();
  assert.equal(await session.restoreOnOpen(), false);
  assert.equal(session.needsReauth, false);
  assert.equal(session.user, null);
  assert.equal(storage.has(storageKey), false);
  setActivePinia(createPinia());
  assert.equal(await useWechatSession().restoreOnOpen(), false);
  assert.equal(codeCalls, 1);
});

test('network failure keeps the saved token for another opening without prompting for login', async () => {
  keepValidSession(-1000);
  const original = respond;
  respond = (request) => request.fail({ errMsg: 'request:fail timeout' });
  const session = useWechatSession();
  assert.equal(await session.restoreOnOpen(), false);
  assert.equal(session.needsReauth, false);
  assert.equal(storage.has(storageKey), true);
  respond = original;
  assert.equal(await session.restoreOnOpen(), true);
  assert.equal(codeCalls, 2);
});

test('duplicate login is blocked and retry replaces a rejected one-use code', async () => {
  const downstream = respond;
  respond = (request) => {
    if (request.data?.code === 'mock-native-code-1') {
      reply(request, null, 401, 200019, '微信登录凭证已失效，请重新登录。');
      return;
    }
    downstream(request);
  };
  const session = useWechatSession();
  const first = session.login();
  assert.equal(await session.login(), false);
  assert.equal(await first, false);
  assert.equal(session.needsReauth, false);
  assert.equal(codeCalls, 1);
  assert.equal(await session.login(), true);
  assert.equal(codeCalls, 2);
  assert.deepEqual(requests[1].data, { code: 'mock-native-code-2' });
});

test('profile edits send only their own field and preserve the rest of the verified session', async () => {
  const session = useWechatSession();
  assert.equal(await session.saveProfile('display_name', '测试名称'), false);
  assert.equal(requests.length, 0);
  await session.login();
  respond = (request) => {
    if (request.url.endsWith('/booking-phone')) {
      reply(request, { booking_phone_masked: '138****2208' });
    } else {
      reply(request, {
        id: profile.id,
        display_name: '测试名称',
        avatar: null,
      });
    }
  };
  assert.equal(await session.saveProfile('display_name', '测试名称'), true);
  assert.equal(await session.saveProfile('booking_phone', '13800002208'), true);
  assert.equal(requests[2].url, '/api/wechat/profile');
  assert.equal(requests[3].url, '/api/wechat/profile/booking-phone');
  for (const request of requests.slice(2)) {
    assert.equal(request.method, 'PUT');
    assert.equal(request.header.Authorization, 'Bearer ' + token);
  }
  assert.deepEqual(requests[2].data, { display_name: '测试名称' });
  assert.deepEqual(requests[3].data, { booking_phone: '13800002208' });
  assert.deepEqual(session.user, {
    ...profile,
    display_name: '测试名称',
    booking_phone_masked: '138****2208',
  });
});

test('avatar upload uses image form field, keeps state on failure, and surfaces revoked sessions', async () => {
  const session = useWechatSession();
  await session.login();
  const filePath = 'wxfile://mock-avatar.png';
  const first = session.saveProfile('avatar', filePath);
  assert.equal(await session.saveProfile('avatar', filePath), false);
  assert.equal(await session.logout(), false);
  assert.equal(uploads[0].url, '/api/wechat/profile/avatar');
  assert.equal(uploads[0].filePath, filePath);
  assert.equal(uploads[0].name, 'image');
  assert.equal(uploads[0].header.Authorization, 'Bearer ' + token);
  assert.equal(uploads[0].header['Content-Type'], undefined);
  const avatar = { media_id: 5 };
  uploads[0].success({
    statusCode: 200,
    data: JSON.stringify({
      code: 0,
      message: '成功',
      data: { id: profile.id, avatar },
    }),
  });
  assert.equal(await first, true);
  assert.deepEqual(session.user.avatar, avatar);

  const second = session.saveProfile('avatar', filePath);
  uploads[1].success({ statusCode: 502, data: '<html>' });
  assert.equal(await second, false);
  assert.deepEqual(session.user.avatar, avatar);

  const third = session.saveProfile('avatar', filePath);
  uploads[2].success({
    statusCode: 401,
    data: JSON.stringify({ code: 200003, message: '请重新登录', data: null }),
  });
  assert.equal(await third, false);
  assert.equal(session.user, null);
  assert.equal(session.needsReauth, true);
  assert.equal(storage.has(storageKey), false);
});

test('expiry during active use prompts once and leaves the proof for a future opening', async () => {
  storage.set(storageKey, { accessToken: token, expiresAt: Date.now() - 1 });
  const session = useWechatSession();
  assert.equal(await session.refresh(), false);
  assert.equal(session.hasSession, false);
  assert.equal(session.needsReauth, true);
  assert.equal(storage.get(storageKey).accessToken, token);
  session.dismissReauth();
  assert.equal(await session.refresh(), false);
  assert.equal(session.needsReauth, false);
  assert.equal(requests.length, 0);
  assert.equal(codeCalls, 0);
  assert.equal(await session.login(), true);
});

test('revocation prompts login and an unavailable account shows contact guidance without opening a prompt', async () => {
  keepValidSession();
  respond = (request) => reply(request, null, 401, 200003, '当前登录已失效，请重新登录。');
  const session = useWechatSession();
  assert.equal(await session.refresh(), false);
  assert.equal(storage.has(storageKey), false);
  assert.equal(session.needsReauth, true);

  keepValidSession();
  setActivePinia(createPinia());
  respond = (request) => reply(request, null, 401, 200004, '当前账号无法使用，请联系管理员。');
  const unavailable = useWechatSession();
  assert.equal(await unavailable.refresh(), false);
  assert.equal(unavailable.needsReauth, false);
  assert.equal(unavailable.hasSession, false);
  assert.match(unavailable.message, /联系管理员/);
});

test('failed me validation after exchange keeps an in-memory retry and coalesces repeated checks', async () => {
  const downstream = respond;
  respond = (request) => {
    if (request.url.endsWith('/me')) reply(request, null, 503, 900010, '资料暂不可用。');
    else downstream(request);
  };
  const session = useWechatSession();
  assert.equal(await session.login(), false);
  assert.equal(session.user, null);
  assert.equal(session.hasSession, true);
  assert.equal(storage.has(storageKey), false);

  let pending;
  respond = (request) => {
    pending = request;
  };
  const first = session.refresh();
  const second = session.refresh();
  assert.equal(requests.length, 3);
  reply(pending, profile);
  assert.deepEqual(await Promise.all([first, second]), [true, true]);
  assert.equal(storage.has(storageKey), true);
  assert.equal(codeCalls, 1);
});

test('successful logout clears local state and an earlier me response cannot restore it', async () => {
  const session = useWechatSession();
  await session.login();
  const downstream = respond;
  let staleMe;
  respond = (request) => {
    if (request.url.endsWith('/me')) staleMe = request;
    else downstream(request);
  };
  const check = session.refresh();
  assert.equal(await session.logout(), true);
  expectRequest(requests.at(-1), 'logout', 'POST', true);
  assert.equal(requests.at(-1).data, undefined);
  reply(staleMe, { ...profile, display_name: '迟到的资料' });
  assert.equal(await check, false);
  assert.equal(session.user, null);
  assert.equal(session.busy, '');
  assert.equal(session.needsReauth, false);
  assert.equal(storage.has(storageKey), false);
});

test('failed logout or development protection preserves session for retry', async () => {
  const session = useWechatSession();
  await session.login();
  respond = (request) => request.fail({ errMsg: 'request:fail' });
  assert.equal(await session.logout(), false);
  assert.match(session.message, /退出结果未确认/);
  assert.deepEqual(session.user, profile);
  assert.equal(storage.has(storageKey), true);

  respond = (request) => reply(request, null, 403, 200018, '仅支持本机开发。');
  assert.equal(await session.refresh(), false);
  assert.equal(session.needsReauth, false);
  assert.equal(session.hasSession, true);
  assert.match(session.message, /本机开发/);
});

test('protected query and upload share one background renewal while an older upload may finish', async () => {
  const session = deferRenewal();
  assert.equal(await session.refresh(), true);
  assert.equal(await session.refresh(), true);
  const renewal = requests.find((request) => request.url.endsWith('/renew'));
  expectRequest(renewal, 'renew', 'POST', true);
  assert.equal(renewal.data, undefined);
  assert.equal(await session.refresh(), true);
  const saving = session.saveProfile('avatar', 'wxfile://sample-avatar');
  assert.equal(uploads[0].header.Authorization, 'Bearer ' + token);
  assert.equal(requests.filter((request) => request.url.endsWith('/renew')).length, 1);

  reply(renewal, { access_token: 'new-token', token_type: 'bearer', expires_in: 1800 });
  await settleRenewal();
  assert.equal(storage.get(storageKey).accessToken, 'new-token');
  uploads[0].success({
    statusCode: 401,
    data: JSON.stringify({ code: 200002, message: '已过期。', data: null }),
  });
  assert.equal(await saving, false);
  assert.equal(session.user.id, profile.id);
  assert.equal(session.needsReauth, false);
  assert.equal(session.message, '登录已更新，请重试。');
  assert.equal(await session.refresh(), true);
  assert.equal(requests.at(-1).header.Authorization, 'Bearer new-token');
});

test('a late renewal after the user logs out cannot restore the previous session', async () => {
  const session = deferRenewal();
  await session.refresh();
  await session.refresh();
  const renewal = requests.find((request) => request.url.endsWith('/renew'));
  assert.equal(await session.logout(), true);
  reply(renewal, { access_token: 'late-token', token_type: 'bearer', expires_in: 1800 });
  await settleRenewal();
  assert.equal(session.user, null);
  assert.equal(session.sessionEndReason, 'logout');
  assert.equal(session.needsReauth, false);
  assert.equal(storage.has(storageKey), false);
});

test('unchanged and failed renewal keep the original expiry and are not reissued for that token', async () => {
  for (const fail of [false, true]) {
    setActivePinia(createPinia());
    const previousRespond = respond;
    const session = deferRenewal();
    const expiry = storage.get(storageKey).expiresAt;
    await session.refresh();
    await session.refresh();
    const renewal = requests.at(-2);
    expectRequest(renewal, 'renew', 'POST', true);
    if (fail) renewal.fail({ errMsg: 'request:fail timeout' });
    else reply(renewal, { access_token: token, token_type: 'bearer', expires_in: 15 });
    await settleRenewal();
    assert.equal(await session.refresh(), true);
    assert.equal(storage.get(storageKey).expiresAt, expiry);
    assert.equal(session.needsReauth, false);
    assert.equal(session.message, '');
    assert.equal(requests.filter((request) => request.url.endsWith('/renew')).at(-1), renewal);
    respond = previousRespond;
  }
});

// 注销预查只读，预约拦截或账号不一致仍可继续使用已有会话。
test('account closure checks eligibility and retains credentials when blocked', async () => {
  keepValidSession();
  const session = useWechatSession();
  assert.equal(await session.refresh(), true);
  const otherRequests = respond;
  respond = (request) => {
    if (request.url.endsWith('/account-closure')) {
      reply(request, null, 409, 200021, '你还有未结束的预约，请先处理后再注销。');
    } else {
      otherRequests(request);
    }
  };

  assert.equal(await session.closeAccount('isolated-closure-code', profile.id + 1), false);
  assert.equal(requests.length, 1);
  await assert.rejects(session.runProtectedRequest(checkWechatAccountClosure), {
    statusCode: 409,
    code: 200021,
  });
  expectRequest(requests.at(-1), 'account-closure', 'GET', true);
  assert.equal(requests.at(-1).data, undefined);
  await assert.rejects(session.closeAccount('isolated-closure-code', profile.id), {
    statusCode: 409,
    code: 200021,
  });
  assert.deepEqual(session.user, profile);
  assert.equal(storage.has(storageKey), true);
});

// 最终确认提交精确的请求体，成功后恢复流程不会继续使用已注销凭据。
test('successful account closure clears profile and prevents automatic login', async () => {
  keepValidSession();
  const session = useWechatSession();
  assert.equal(await session.refresh(), true);

  const noticeKey = 'store-cancellation-notices:' + profile.id;
  const otherNoticeKey = 'store-cancellation-notices:' + (profile.id + 1);
  storage.set(noticeKey, [{ bookingId: 7, expiresAt: Date.now() + 60_000 }]);
  storage.set(otherNoticeKey, [{ bookingId: 8, expiresAt: Date.now() + 60_000 }]);
  const closed = session.closeAccount('isolated-closure-code', profile.id);
  assert.equal(await session.closeAccount('duplicate-code', profile.id), false);
  assert.equal(await closed, true);
  expectRequest(requests.at(-1), 'account-closure', 'POST', true);
  assert.deepEqual(requests.at(-1).data, { code: 'isolated-closure-code', confirm: true });
  assert.equal(session.user, null);
  assert.equal(session.hasSession, false);
  assert.equal(session.needsReauth, false);
  assert.equal(session.sessionEndReason, 'closed');
  assert.equal(storage.has(storageKey), false);
  assert.equal(storage.has(noticeKey), false);
  assert.equal(storage.has(otherNoticeKey), true);
  assert.equal(await session.restoreOnOpen(), false);
  assert.equal(codeCalls, 0);
});
