// 后台原地重新登录：验证锁定、本人核验和换号隔离。
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createPinia } from 'pinia';
import { configureRequestSession, http } from '../src/api/http.js';
import { SESSION_KEY, useAdminSession } from '../src/stores/session.js';

const profile = {
  id: 42,
  username: 'test_admin',
  role: 'admin',
  is_active: true,
  must_change_password: false,
};

function setup(context, account = profile) {
  const saved = new Map();
  const session = useAdminSession(createPinia());
  const previousAdapter = http.defaults.adapter;
  const calls = [];
  const destinations = [];
  let lastLogin = 0;
  let rejectedLogin = false;
  let businessError = 200002;
  let nextAccount = profile;

  globalThis.sessionStorage = {
    getItem: (key) => saved.get(key) ?? null,
    setItem: (key, value) => saved.set(key, value),
    removeItem: (key) => saved.delete(key),
  };
  configureRequestSession({
    getAccessToken: session.getAccessToken,
    isTokenExpired: session.isTokenExpired,
    isWorkspaceLocked: () => session.workspaceLocked,
    onAuthorizationError(error, token) {
      const destination = session.handleAuthorizationError(error, token, true);
      if (destination) destinations.push(destination);
      return destination;
    },
  });

  function reject(config, code) {
    const error = new Error('测试失败响应');
    error.config = config;
    error.response = { status: 401, data: { code, message: '请求被拒绝。' }, config };
    throw error;
  }

  http.defaults.adapter = async (config) => {
    calls.push({ path: config.url, token: config.headers.get('Authorization') });
    let data;
    if (config.url === '/api/admin/auth/login') {
      if (rejectedLogin) reject(config, 200005);
      lastLogin++;
      data = {
        access_token: 'test-token-' + lastLogin,
        token_type: 'bearer',
        expires_in: 60,
        must_change_password: false,
      };
    } else if (config.url === '/api/admin/auth/me') {
      data = { code: 0, message: '成功', data: lastLogin === 1 ? account : nextAccount };
    } else {
      reject(config, businessError);
    }
    return { config, status: 200, data };
  };
  context.after(() => {
    http.defaults.adapter = previousAdapter;
    configureRequestSession(undefined);
    delete globalThis.sessionStorage;
  });
  return {
    session,
    calls,
    destinations,
    saved,
    setNextAccount: (value) => (nextAccount = value),
    rejectLogin: () => (rejectedLogin = true),
    revokeBusiness: () => (businessError = 200003),
  };
}

const signIn = (session) => session.signIn('test_admin', 'test-password-1234');

test('并发过期只锁定一次，同账号核验后返回原工作区，写入请求不重发', async (context) => {
  const { session, calls, destinations, saved } = setup(context);
  assert.equal(await signIn(session), true);

  const responses = await Promise.allSettled([
    http.put('/api/admin/store', { name: '测试门店' }),
    http.get('/api/admin/store'),
  ]);
  assert(responses.every((response) => response.status === 'rejected'));
  assert.deepEqual(destinations, ['reauth']);
  assert.equal(session.account.id, 42);
  assert.equal(session.getAccessToken(), null);
  assert.equal(saved.has(SESSION_KEY), false);
  assert.equal(session.workspaceLocked, true);

  await assert.rejects(() => http.put('/api/admin/store', {}), /重新|登录/);
  assert.equal(calls.filter((call) => call.path === '/api/admin/store').length, 2);

  assert.equal(await signIn(session), true);
  assert.equal(session.workspaceLocked, false);
  assert.equal(session.workspaceRedirect, '');
  assert.deepEqual(calls.at(-1), { path: '/api/admin/auth/me', token: 'Bearer test-token-2' });
  assert.equal(JSON.parse(saved.get(SESSION_KEY)).accessToken, 'test-token-2');
  assert.equal(calls.filter((call) => call.path === '/api/admin/store').length, 2);
});

test('登录失败保留锁定，主动放弃后清理原工作区', async (context) => {
  const { session, rejectLogin } = setup(context);
  await signIn(session);
  await assert.rejects(() => http.get('/api/admin/store'));
  rejectLogin();
  await assert.rejects(() => signIn(session));
  assert.equal(session.reauthRequired, true);
  assert.equal(session.account.id, 42);
  session.leaveLockedWorkspace();
  assert.equal(session.account, null);
  assert.equal(session.workspaceRedirect, 'login');
});

test('账号、角色或改密状态变化时离开旧工作区', async (context) => {
  const scenarios = [
    [{ ...profile, id: 43, username: 'other_user' }, 'workbench'],
    [{ ...profile, role: 'operator' }, 'workbench'],
    [{ ...profile, must_change_password: true }, 'change-password'],
  ];
  const { session, setNextAccount } = setup(context);
  for (const [account, destination] of scenarios) {
    setNextAccount(profile);
    await signIn(session);
    await assert.rejects(() => http.get('/api/admin/store'));
    setNextAccount(account);
    await signIn(session);
    assert.equal(session.reauthRequired, false);
    assert.equal(session.workspaceLocked, true);
    assert.equal(session.workspaceRedirect, destination);
    session.workspaceRedirect = '';
  }
});

test('服务端明确撤销令牌时按原规则清理会话', async (context) => {
  const { session, destinations, revokeBusiness, saved } = setup(context);
  await signIn(session);
  revokeBusiness();
  await assert.rejects(() => http.get('/api/admin/store'));
  assert.deepEqual(destinations, ['login']);
  assert.equal(session.account, null);
  assert.equal(saved.has(SESSION_KEY), false);
  assert.equal(session.workspaceLocked, false);
});

test('已经本地到期时，首次点击保存不发送业务请求', async (context) => {
  const { session, calls } = setup(context);
  const start = Date.now();
  context.mock.method(Date, 'now', () => start);
  await signIn(session);
  context.mock.method(Date, 'now', () => start + 60_000);
  await assert.rejects(() => http.put('/api/admin/store', {}), /登录/);
  assert.equal(calls.length, 2);
  assert.equal(session.reauthRequired, true);
});
