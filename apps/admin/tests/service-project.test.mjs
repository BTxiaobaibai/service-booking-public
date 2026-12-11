// 项目管理回归：验证金额和图片修改的协议，保护未改图组与下架默认值。
import assert from 'node:assert/strict';
import test from 'node:test';
import { http } from '../src/api/http.js';
import { listAdminServices, saveAdminService, uploadServicePhoto } from '../src/api/services.js';
import {
  priceInCents,
  serviceChanges,
  serviceDraft,
  serviceDraftError,
  servicePhotos,
} from '../src/utils/service-project.js';

const base = {
  name: '肩背舒缓',
  category_id: 3,
  business_type: 'wellness',
  price_cent: 9800,
  duration_minutes: 45,
  sort_order: 0,
  description: '',
  cover: { media_id: 4 },
  poster: { media_id: 8 },
  detail_images: [
    { media_id: 7, caption: '护理准备', is_visible: false, group_sort_order: 1 },
    { media_id: 5, caption: '服务环境', is_visible: true, group_sort_order: 0 },
  ],
};

test('金额以整数分提交，检查零、小数和边界', () => {
  assert.equal(priceInCents('99.90'), 9990);
  assert.equal(priceInCents('0'), 0);
  assert.equal(priceInCents('21474836.47'), 2147483647);
  for (const number of ['', '-1', '99.999', '21474836.48'])
    assert.equal(priceInCents(number), null);
  const draft = { ...serviceDraft(base), price: '99.90' };
  assert.deepEqual(serviceChanges(draft, servicePhotos(base), base), { price_cent: 9990 });
  assert.match(serviceDraftError(draft, [{ id: 3, business_type: 'life_service' }]), /业务类型/);
  draft.duration_minutes = 16;
  assert.match(serviceDraftError(draft, [{ id: 3, business_type: 'wellness' }]), /15 分钟递增/);
});

test('项目只提交变动的图组，重排保留说明和可见状态', () => {
  const draft = serviceDraft(base);
  const photos = servicePhotos(base);
  assert.deepEqual(
    photos.detail.map((item) => item.media_id),
    [5, 7],
  );
  assert.deepEqual(serviceChanges(draft, photos, base), {});
  photos.detail.reverse();
  assert.deepEqual(serviceChanges(draft, photos, base), {
    detail_images: [
      { media_id: 7, caption: '护理准备', is_visible: false },
      { media_id: 5, caption: '服务环境', is_visible: true },
    ],
  });
  photos.detail = [];
  photos.poster = [];
  assert.deepEqual(serviceChanges(draft, photos, base), {
    detail_images: [],
    poster_media_id: null,
  });
});

test('生活服务新增无预约时长，默认下架并以 100 排序', () => {
  const draft = {
    ...serviceDraft(null),
    business_type: 'life_service',
    name: '草本用品',
    category_id: 3,
    price: '0',
  };
  const saved = serviceChanges(draft, servicePhotos(null), null);
  assert.equal(saved.duration_minutes, null);
  assert.equal(saved.published, false);
  assert.equal(saved.price_cent, 0);
  assert.equal(saved.sort_order, 100);
  assert.equal(serviceDraft(base).sort_order, 0);
});

test('服务列表按服务端分页，上下架单字段保存，按图组发送上传用途', async (context) => {
  const previous = http.defaults.adapter;
  const calls = [];
  http.defaults.adapter = async (config) => {
    if (config.method === 'get') calls.push([config.url, config.params]);
    if (config.method === 'put') calls.push([config.url, JSON.parse(config.data)]);
    if (config.method === 'post') calls.push([config.url, config.data.get('upload_purpose')]);
    return { config, status: 200, data: { code: 0, message: '成功。', data: { id: 1 } } };
  };
  context.after(() => {
    http.defaults.adapter = previous;
  });
  await listAdminServices({ businessType: 'wellness', categoryId: 3, offset: 10, limit: 10 });
  await saveAdminService(1, { published: false });
  const file = new File(['测试'], 'sample.png', { type: 'image/png' });
  await uploadServicePhoto(file, 'cover');
  await uploadServicePhoto(file, 'poster');
  assert.deepEqual(calls, [
    ['/api/admin/services', { offset: 10, limit: 10, business_type: 'wellness', category_id: 3 }],
    ['/api/admin/services/1', { published: false }],
    ['/api/admin/media', 'service_cover'],
    ['/api/admin/media', 'service_detail'],
  ]);
});
