// 用户端请求测试：检查 uni.request 参数、响应校验与失败处理。
import assert from 'node:assert/strict';
import test, { afterEach } from 'node:test';
import { getHealth } from '../src/api/health.js';

// 只供测试的虚构响应；下面的uni替身直接触发回调，不会真实联网。
const health = {
  status: 'ok',
  service: 'service-booking-api',
  version: '0.1.1',
  environment: 'test',
};

// 清理平台替身：用于每个用户端请求测试结束后，防止uni模拟对象影响下一例。
afterEach(() => {
  delete globalThis.uni;
});

// 回归用户端健康请求：验证接口地址、GET及超时参数，并检查有效数据返回。
test('uni.request uses configured endpoint, method and timeout', async () => {
  globalThis.uni = {
    // 模拟平台成功请求：用于检查传参，并主动触发健康接口的成功回调。
    request(options) {
      assert.equal(options.url, 'http://127.0.0.1:8001/health');
      assert.equal(options.method, 'GET');
      assert.equal(options.timeout, 5000);
      options.success({ statusCode: 200, data: health });
    },
  };
  assert.deepEqual(await getHealth('http://127.0.0.1:8001/'), health);
});

// 回归用户端网络失败：确认平台fail回调会让健康查询失败，供页面显示错误。
test('network failure is rejected rather than reported as success', async () => {
  // 模拟uni.request失败回调：用于断网路径回归，不执行真实请求。
  globalThis.uni = { request: (options) => options.fail() };
  await assert.rejects(getHealth('http://127.0.0.1:8001'), /无法连接/);
});

// 回归用户端响应校验：HTTP回调成功但状态或数据异常时，仍须拒绝健康查询。
test('invalid data or status is rejected', async () => {
  for (const response of [
    { statusCode: 200, data: {} },
    { statusCode: 500, data: health },
    { statusCode: 200, data: { ...health, environment: 'wrong' } },
  ]) {
    // 返回本轮异常响应：用于检查平台成功回调中的状态码及字段校验。
    globalThis.uni = { request: (options) => options.success(response) };
    await assert.rejects(getHealth('http://127.0.0.1:8001'), /约定/);
  }
});
