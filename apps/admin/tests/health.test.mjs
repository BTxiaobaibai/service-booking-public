// 管理端请求测试：检查 axios 请求参数、响应校验与失败处理。
import assert from 'node:assert/strict'
import test from 'node:test'
import axios from 'axios'
import { getHealth } from '../src/api/health.js'

// 固定虚构响应供断言使用；mock拦截请求，不会连接真实后端。
const health = {
  status: 'ok',
  service: 'service-booking-api',
  version: '0.1.1',
  environment: 'test',
}

// 回归管理端健康请求：验证接口地址、超时设置及有效响应的返回结果。
test('requests the configured endpoint and returns validated data', async (t) => {
  // 模拟axios成功响应：用于检查请求参数，不连接真实后端。
  t.mock.method(axios, 'get', async (url, options) => {
    assert.equal(url, 'http://127.0.0.1:8000/health')
    assert.equal(options.timeout, 5000)
    return { status: 200, data: health }
  })
  assert.deepEqual(await getHealth('http://127.0.0.1:8000/'), health)
})

// 回归管理端网络失败：确认请求异常向上传递，不返回假的成功数据。
test('network failure is rejected rather than reported as success', async (t) => {
  // 模拟axios断网：用于检查页面可捕获的请求失败路径。
  t.mock.method(axios, 'get', async () => {
    throw new Error('offline')
  })
  await assert.rejects(getHealth('http://127.0.0.1:8000'), /offline/)
})

// 回归管理端响应校验：验证空内容、错误状态及错误环境不会被当作连接成功。
test('invalid data or status is rejected', async (t) => {
  for (const response of [
    { status: 200, data: {} },
    { status: 500, data: health },
    { status: 200, data: { ...health, environment: 'wrong' } },
  ]) {
    // 返回本轮异常响应：用于逐项检查健康请求的数据校验。
    t.mock.method(axios, 'get', async () => response)
    await assert.rejects(getHealth('http://127.0.0.1:8000'), /约定/)
  }
})
