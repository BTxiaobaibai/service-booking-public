// 门店配置回归：校验合法零值、字段范围，以及局部保存时原图片关联的保留。
import test from 'node:test';
import assert from 'node:assert/strict';
import { http } from '../src/api/http.js';
import { getAdminStore, saveAdminStore, uploadStorePhoto } from '../src/api/store.js';
import {
  orderedStorePhotos,
  profileDraftFrom,
  profileValidation,
  ruleDraftFrom,
  ruleValidation,
  storeProfileChanges,
  storeRuleChanges,
} from '../src/utils/store-settings.js';

const store = {
  name: '测试门店',
  open_time: '07:30:00',
  close_time: '21:30:00',
  phone: '000-00000000',
  latitude: 28.1,
  longitude: 112.1,
  booking_days_ahead: 3,
  booking_min_advance_minutes: 120,
  booking_slot_minutes: 15,
  booking_capacity: 2,
  booking_buffer_minutes: 15,
  late_cancel_threshold_minutes: 120,
  max_reschedules: 1,
  booking_violation_window_days: 30,
  booking_violation_count_threshold: 2,
  booking_restriction_days: 7,
};

function photo(id, location, order, caption = '', visible = true) {
  return {
    media_id: id,
    usage_location: location,
    group_sort_order: order,
    caption,
    is_visible: visible,
  };
}

test('规则保存只包含改动，合法的 0 保留', () => {
  const draft = ruleDraftFrom(store);
  draft.booking_days_ahead = 0;
  draft.max_reschedules = 0;
  assert.equal(ruleValidation(draft), '');
  assert.deepEqual(storeRuleChanges(draft, store), { booking_days_ahead: 0, max_reschedules: 0 });
  draft.booking_buffer_minutes = 31;
  assert.match(ruleValidation(draft), /服务后缓冲/);
  draft.booking_buffer_minutes = 0;
  draft.booking_capacity = null;
  assert.match(ruleValidation(draft), /同时预约容量/);
});

test('资料清空文本和地图时成对提交，营业时间和未改图片省略', () => {
  const draft = profileDraftFrom(store);
  draft.phone = ' ';
  draft.longitude = '';
  assert.match(profileValidation(draft), /同时填写或清空/);
  draft.latitude = '';
  assert.equal(profileValidation(draft), '');
  assert.deepEqual(storeProfileChanges(draft, [], store), {
    phone: '',
    longitude: null,
    latitude: null,
  });
  draft.open_time = '22:00';
  assert.match(profileValidation(draft), /关门时间/);
  draft.open_time = '07:05';
  assert.match(profileValidation(draft), /15 分钟/);
  const first = {
    ...profileDraftFrom(null),
    name: '测试门店',
    open_time: '07:30',
    close_time: '21:30',
  };
  assert.deepEqual(storeProfileChanges(first, [], null), {
    name: '测试门店',
    open_time: '07:30',
    close_time: '21:30',
  });
});

test('图组排序提交全部保留的关联，包括其他分组和隐藏状态', () => {
  const first = photo(1, 'exterior', 0);
  const second = photo(2, 'exterior', 1);
  const certificate = photo(3, 'certificate', 0, '证照', false);
  const saved = { ...store, images: [certificate, second, first] };
  assert.deepEqual(orderedStorePhotos(saved.images), [first, second, certificate]);
  const draft = profileDraftFrom(saved);
  assert.deepEqual(storeProfileChanges(draft, [first, second, certificate], saved), {});
  const { images } = storeProfileChanges(draft, [second, first, certificate], saved);
  assert.deepEqual(
    images.map((item) => item.media_id),
    [2, 1, 3],
  );
  assert.deepEqual(images[2], {
    media_id: 3,
    usage_location: 'certificate',
    caption: '证照',
    is_visible: false,
  });
  assert.deepEqual(storeProfileChanges(draft, [], saved), { images: [] });
});

// 使用拦截器实际处理响应，核对两个表单和上传沿用已有协议。
test('门店接口从统一响应读取配置，并按分组发送上传用途', async (context) => {
  const previous = http.defaults.adapter;
  const uploads = [];
  http.defaults.adapter = async (config) => {
    let result = { name: '示例门店' };
    if (config.method === 'put') {
      assert.equal(config.url, '/api/admin/store');
      assert.deepEqual(JSON.parse(config.data), { booking_days_ahead: 0 });
      result = { ...result, booking_days_ahead: 0 };
    }
    if (config.method === 'post') {
      assert.equal(config.url, '/api/admin/media');
      assert.equal(config.data.get('image').name, 'sample.png');
      uploads.push(config.data.get('upload_purpose'));
      result = { media_id: 10 };
    }
    return { config, status: 200, data: { code: 0, message: '成功。', data: result } };
  };
  context.after(() => {
    http.defaults.adapter = previous;
  });
  assert.deepEqual(await getAdminStore(), { name: '示例门店' });
  assert.equal((await saveAdminStore({ booking_days_ahead: 0 })).booking_days_ahead, 0);
  const file = new File(['示例'], 'sample.png', { type: 'image/png' });
  assert.equal((await uploadStorePhoto(file, 'logo')).media_id, 10);
  await uploadStorePhoto(file, 'poster');
  assert.deepEqual(uploads, ['store_logo', 'store_gallery']);
});
