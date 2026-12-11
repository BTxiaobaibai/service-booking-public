import assert from 'node:assert/strict';
import test, { afterEach } from 'node:test';
import { RequestError } from '../src/api/request.js';
import {
  getWechatLoginCode,
  getWechatMe,
  loginWechat,
  logoutWechat,
} from '../src/api/wechat-auth.js';

const session = { access_token: 'test-token', token_type: 'bearer', expires_in: 1800 };
const me = { id: 7, role: 'customer', is_active: true, booking_phone_masked: null };

afterEach(() => {
  delete globalThis.uni;
});

test('a fresh WeChat code is requested for each attempt', async () => {
  let calls = 0;
  globalThis.uni = {
    login(options) {
      calls += 1;
      assert.equal(options.provider, 'weixin');
      options.success({ code: `test-code-${calls}` });
    },
  };
  assert.equal(await getWechatLoginCode(), 'test-code-1');
  assert.equal(await getWechatLoginCode(), 'test-code-2');
});

test('unsupported platforms and failed native logins receive safe messages', async () => {
  await assert.rejects(getWechatLoginCode(), /微信小程序中登录/);

  for (const login of [
    (options) => options.fail({ errMsg: 'platform-debug-only' }),
    (options) => options.success({ code: '', errMsg: 'platform-debug-only' }),
    () => {
      throw new Error('platform-debug-only');
    },
  ]) {
    globalThis.uni = { login };
    await assert.rejects(getWechatLoginCode(), {
      name: 'RequestError',
      message: '暂时无法登录微信，请重试。',
    });
  }
});

test('the login exchange posts only the code and validates the session envelope', async () => {
  function replyWith(data) {
    const envelope = { code: 0, message: '登录成功。', data };
    globalThis.uni = {
      request(options) {
        assert.ok(options.url.endsWith('/api/wechat/auth/login'));
        assert.equal(options.method, 'POST');
        assert.deepEqual(options.data, { code: 'test-code' });
        assert.equal(options.header.Authorization, undefined);
        options.success({ statusCode: 200, data: envelope });
      },
    };
    return envelope;
  }

  const envelope = replyWith(session);
  assert.equal(await loginWechat('test-code'), envelope);
  await assert.rejects(loginWechat(' '), /取得微信登录凭据/);
  for (const data of [
    null,
    { ...session, access_token: 'bad token' },
    { ...session, token_type: 'basic' },
    { ...session, expires_in: 0 },
    { ...session, expires_in: '1800' },
  ]) {
    replyWith(data);
    await assert.rejects(loginWechat('test-code'), /登录结果暂时无法使用/);
  }
});

test('me and logout use the supplied token and preserve verified replies', async () => {
  const meResult = { code: 0, message: '查询成功。', data: me };
  const logoutResult = { code: 0, message: '已退出。', data: null };
  let calls = 0;
  globalThis.uni = {
    request(options) {
      calls += 1;
      assert.equal(options.header.Authorization, 'Bearer test-token');
      assert.equal(options.data, undefined);
      if (options.url.endsWith('/api/wechat/auth/me')) {
        assert.equal(options.method, 'GET');
        options.success({ statusCode: 200, data: meResult });
        return;
      }
      assert.ok(options.url.endsWith('/api/wechat/auth/logout'));
      assert.equal(options.method, 'POST');
      options.success({ statusCode: 200, data: logoutResult });
    },
  };

  assert.equal(await getWechatMe(session.access_token), meResult);
  assert.equal(await logoutWechat(session.access_token), logoutResult);
  await assert.rejects(getWechatMe(), RequestError);
  await assert.rejects(logoutWechat(), RequestError);
  assert.equal(calls, 2);
});

test('malformed profile and logout bodies are rejected', async () => {
  function replyWith(data) {
    globalThis.uni = {
      request: (options) =>
        options.success({ statusCode: 200, data: { code: 0, message: '操作成功。', data } }),
    };
  }

  for (const data of [
    null,
    { ...me, id: '7' },
    { ...me, role: 'unknown' },
    { ...me, is_active: 1 },
  ]) {
    replyWith(data);
    await assert.rejects(getWechatMe(session.access_token), /账号资料暂时无法显示/);
  }
  replyWith({});
  await assert.rejects(logoutWechat(session.access_token), /退出结果暂时无法确认/);
});
