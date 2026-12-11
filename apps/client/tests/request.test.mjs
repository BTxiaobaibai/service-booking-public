// 业务请求回归：校验成功、字段错误、网络失败和请求内容，不访问真实后端。
import assert from 'node:assert/strict';
import test, { afterEach } from 'node:test';
import { request, RequestError } from '../src/api/request.js';
import { getStore } from '../src/api/store.js';

// 每个用例移除平台替身，避免后续请求复用上一例的行为。
afterEach(() => {
  delete globalThis.uni;
});

// 成功响应保留完整业务体，传参中的合法0、false、null和数组保持原值。
test('request preserves the business envelope and explicit input values', async () => {
  const envelope = { code: 0, message: '保存成功。', data: { id: 1 } };
  const input = { number: 0, visible: false, cover: null, images: [] };
  globalThis.uni = {
    // 模拟一次成功请求，检查共用传输参数及请求体未被改写。
    request(options) {
      assert.ok(options.url.endsWith('/api/store'));
      assert.equal(options.method, 'PUT');
      assert.equal(options.timeout, 10000);
      assert.deepEqual(options.data, input);
      assert.equal(options.header.Accept, 'application/json');
      assert.equal(options.header.Authorization, undefined);
      options.success({ statusCode: 200, data: envelope });
    },
  };
  assert.equal(await request('/api/store', { method: 'PUT', data: input }), envelope);
});

// 后端401和422即使进入success回调，页面仍收到保留编号及字段位置的请求错误。
test('HTTP and business errors preserve code, message and field errors', async () => {
  const fieldError = { code: 100101, loc: ['body', 'name'], message: '请填写门店名称。' };
  for (const statusCode of [401, 422]) {
    const body = {
      code: statusCode === 401 ? 200001 : 100001,
      message: '请检查填写内容。',
      data: statusCode === 422 ? { errors: [fieldError] } : null,
    };
    globalThis.uni = {
      request: (options) => options.success({ statusCode, data: body }),
    };
    await assert.rejects(request('/api/store'), (error) => {
      assert.ok(error instanceof RequestError);
      assert.equal(error.statusCode, statusCode);
      assert.equal(error.code, body.code);
      assert.equal(error.message, body.message);
      assert.deepEqual(error.errors, statusCode === 422 ? [fieldError] : []);
      return true;
    });
  }
});

// 查码受限时保留后端告诉页面的剩余等待秒数，不依赖响应头大小写。
test('request exposes a numeric Retry-After for throttled requests', async () => {
  globalThis.uni = {
    request: (options) =>
      options.success({
        statusCode: 429,
        header: { 'Retry-After': '17' },
        data: { code: 500018, message: '签到码尝试次数过多，请稍后重试。', data: null },
      }),
  };
  await assert.rejects(request('/api/admin/bookings/check-in-candidates'), (error) => {
    assert.equal(error.code, 500018);
    assert.equal(error.retryAfter, 17);
    return true;
  });
});

// 非JSON响应、缺失外层字段以及HTTP失败都不能被当作业务成功。
test('unexpected data and failed HTTP status cannot become successful requests', async () => {
  for (const response of [
    { statusCode: 200, data: '<html>internal stack</html>' },
    { statusCode: 200, data: { code: 0, data: [] } },
    { statusCode: 200, data: { code: '0', message: '成功', data: [] } },
    { statusCode: 500, data: { code: 0, message: '服务异常', data: null } },
  ]) {
    globalThis.uni = { request: (options) => options.success(response) };
    await assert.rejects(request('/api/store'), (error) => {
      assert.ok(error instanceof RequestError);
      assert.notEqual(error.code, 0);
      return true;
    });
  }
});

// 断网错误只提供安全中文提示，平台原始错误内容不传给页面。
test('network and synchronous failures receive safe messages and null codes', async () => {
  globalThis.uni = { request: (options) => options.fail({ errMsg: 'internal-secret' }) };
  await assert.rejects(request('/api/store'), (error) => {
    assert.equal(error.code, null);
    assert.equal(error.statusCode, null);
    assert.deepEqual(error.errors, []);
    assert.match(error.message, /连接失败/);
    assert.ok(!error.message.includes('internal-secret'));
    return true;
  });
  globalThis.uni = {
    // 模拟平台在调用阶段失败，不触发success或fail回调。
    request() {
      throw new Error('internal-secret');
    },
  };
  await assert.rejects(request('/api/store'), /暂时无法发出/);
});

test('request timeouts show a distinct message without exposing the original error', async () => {
  for (const detail of ['request:fail timeout', 'Read timed out: example-secret', 'ETIMEDOUT']) {
    globalThis.uni = { request: (options) => options.fail({ errMsg: detail }) };
    await assert.rejects(request('/api/store'), (error) => {
      assert.equal(error.message, '连接超时，请稍后重试。');
      assert.equal(error.statusCode, null);
      assert.equal(error.code, null);
      return true;
    });
  }
});

// 请求地址必须使用项目API路径，调用者不能传入任意第三方URL。
test('unmanaged URLs are rejected before using the platform API', async () => {
  globalThis.uni = { request: () => assert.fail('请求不应发出') };
  await assert.rejects(request('https://outside.example/api/store'), RequestError);
  await assert.rejects(
    request('https://outside.example/api/store', { accessToken: 'test-token' }),
    RequestError,
  );
});

test('explicit access tokens are attached only after validating the input', async () => {
  const mockData = { code: 0, message: '查询成功。', data: null };
  let calls = 0;
  globalThis.uni = {
    request(options) {
      calls += 1;
      assert.equal(options.header.Authorization, 'Bearer test-token');
      options.success({ statusCode: 200, data: mockData });
    },
  };
  assert.equal(await request('/api/wechat/auth/me', { accessToken: 'test-token' }), mockData);
  for (const accessToken of [null, '', ' ', 'a b', 'a\r\nb', 123]) {
    await assert.rejects(request('/api/wechat/auth/me', { accessToken }), RequestError);
  }
  assert.equal(calls, 1);
});

// 门店接口验证关键资料，错误数据不能让首页在渲染时崩溃。
test('store API checks required fields and supports initially empty image groups', async () => {
  const valid = {
    id: 1,
    name: '虚构验收门店',
    open_time: '07:30:00',
    close_time: '21:30:00',
    online_booking_state: 'open',
    images: [],
  };
  globalThis.uni = {
    request: (options) =>
      options.success({ statusCode: 200, data: { code: 0, message: '查询成功。', data: valid } }),
  };
  assert.deepEqual((await getStore()).data, valid);
  for (const data of [null, { ...valid, images: null }, { ...valid, name: '' }]) {
    globalThis.uni = {
      request: (options) =>
        options.success({ statusCode: 200, data: { code: 0, message: '查询成功。', data } }),
    };
    await assert.rejects(getStore(), /门店资料暂时无法显示/);
  }
});
