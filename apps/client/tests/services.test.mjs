// 项目接口回归：模拟公开响应，验证一次读取目录、分类排序和异常处理。
import assert from 'node:assert/strict';
import test, { afterEach } from 'node:test';
import { RequestError } from '../src/api/request.js';
import { getService, getServiceCatalog, getServices } from '../src/api/services.js';

// 清理测试中的平台替身，避免把一条用例的请求行为带到下一条。
afterEach(() => {
  delete globalThis.uni;
});

// 生成测试展示资料，按参数覆盖分类、业务类型及排序等字段。
function service(id, categoryId, fields = {}) {
  return {
    id,
    name: '虚构项目 ' + id,
    business_type: 'wellness',
    category_id: categoryId,
    category_name: '分类 ' + categoryId,
    price_cent: 9900,
    duration_minutes: 45,
    published: true,
    cover: null,
    detail_images: [],
    ...fields,
  };
}

// 模拟一次公开接口成功，复用实际响应外层。
function respond(options, data) {
  options.success({ statusCode: 200, data: { code: 0, message: '查询成功。', data } });
}

// 超过旧分页大小的目录也只请求一次，分类按排序值与ID排序，组内保留后端来序。
test('service catalog loads one complete list and uses the category display order', async () => {
  const firstInGroup = service(24, 4, { sort_order: 1, category_sort_order: 10 });
  const secondInGroup = service(22, 4, { sort_order: 2, category_sort_order: 10 });
  const sameOrder = service(23, 2, { sort_order: 1, category_sort_order: 10 });
  const higherPriority = Array.from({ length: 20 }, (_, index) =>
    service(index + 30, 5, { sort_order: 3, category_sort_order: 0 }),
  );
  const items = [sameOrder, firstInGroup, secondInGroup, ...higherPriority];
  const allRequests = [];
  globalThis.uni = {
    // 记录所有平台请求，确认没有分类请求或追加页。
    request(options) {
      allRequests.push(options);
    },
  };

  const catalog = getServiceCatalog('wellness');
  assert.equal(allRequests.length, 1);
  assert.match(allRequests[0].url, /\/api\/services\?business_type=wellness$/);
  respond(allRequests[0], { total: items.length, offset: 0, limit: null, items });

  assert.deepEqual(await catalog, {
    code: 0,
    message: '查询成功。',
    data: {
      groups: [
        { id: 5, name: '分类 5', items: higherPriority },
        { id: 2, name: '分类 2', items: [sameOrder] },
        { id: 4, name: '分类 4', items: [firstInGroup, secondInGroup] },
      ],
    },
  });
  assert.equal(allRequests.length, 1);
});

// 首页仍以明确的limit取前两项，只设offset时仍返回筛选结果的剩余项目。
test('public list preserves explicit limits and supports an offset without a limit', async () => {
  const firstTwo = { total: 3, offset: 0, limit: 2, items: [service(1, 2), service(2, 2)] };
  const remaining = { total: 3, offset: 2, limit: null, items: [service(3, 2)] };
  globalThis.uni = {
    // 对照两种调用的URL和响应分页字段，保证省略与明确限制各自生效。
    request(options) {
      if (options.url.endsWith('business_type=wellness&offset=0&limit=2')) {
        respond(options, firstTwo);
      } else {
        assert.match(options.url, /business_type=wellness&offset=2&category_id=2$/);
        respond(options, remaining);
      }
    },
  };
  assert.deepEqual((await getServices({ businessType: 'wellness', limit: 2 })).data, firstTwo);
  assert.deepEqual(
    (await getServices({ businessType: 'wellness', categoryId: 2, offset: 2 })).data,
    remaining,
  );
});

// 非法参数由前端阻止，不发出平台请求。
test('invalid service query inputs do not reach the platform', async () => {
  let calls = 0;
  globalThis.uni = { request: () => (calls += 1) };
  await assert.rejects(getService('1'), RequestError);
  await assert.rejects(getServices({ businessType: 'unknown' }), RequestError);
  for (const conditions of [
    { offset: -1 },
    { offset: 1000001 },
    { limit: 0 },
    { limit: 101 },
    { limit: null },
    { categoryId: 0 },
  ]) {
    await assert.rejects(getServices({ businessType: 'wellness', ...conditions }), RequestError);
  }
  assert.equal(calls, 0);
});

// 空目录正常显示；记录不完整、排序字段非法或项目串到错页签时返回统一失败。
test('catalog permits empty data and rejects malformed or incomplete results', async () => {
  const empty = { total: 0, offset: 0, limit: null, items: [] };
  const item = service(1, 1, { category_sort_order: 100 });
  const complete = { ...empty, total: 1, items: [item] };

  globalThis.uni = { request: (options) => respond(options, empty) };
  assert.deepEqual((await getServiceCatalog('life_service')).data, { groups: [] });

  for (const data of [
    { ...complete, total: 2 },
    { ...complete, limit: 20 },
    { ...complete, total: 2, items: [item, item] },
    { ...complete, items: [service(1, 1)] },
    { ...complete, items: [{ ...item, category_sort_order: -1 }] },
    { ...complete, items: [{ ...item, business_type: 'life_service', duration_minutes: null }] },
  ]) {
    globalThis.uni = { request: (options) => respond(options, data) };
    await assert.rejects(getServiceCatalog('wellness'), /项目列表暂时无法显示/);
  }
});

// 详情校验不替换后端已有下架语义，页面可读取具体 HTTP 状态和业务编号。
test('public service detail preserves unavailable-project errors', async () => {
  globalThis.uni = {
    // 模拟项目从列表下架后，详情返回原业务错误。
    request(options) {
      assert.match(options.url, /\/api\/services\/12$/);
      options.success({
        statusCode: 404,
        data: { code: 400001, message: '项目不存在或暂不可用，请重新选择。', data: null },
      });
    },
  };
  await assert.rejects(
    getService(12),
    (error) => error instanceof RequestError && error.statusCode === 404 && error.code === 400001,
  );
});
