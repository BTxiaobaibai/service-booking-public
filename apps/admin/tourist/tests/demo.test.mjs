// 用真实 Axios 调用游客适配器，验证各页面共用的数据、重置和请求隔离。
import assert from 'node:assert/strict';
import { test, beforeEach } from 'node:test';
import { demoCheckInCode, demoPassword, resetDemoData } from '../fixtures/data.js';
import { http } from '../api/http.js';

const api = '/api/admin/';
const params = { offset: 0, limit: 20 };

beforeEach(resetDemoData);

test('分类与项目可新增、更新、查询、上架和删除，重置后使用初始样例', async () => {
  const categories = api + 'services/categories';
  const services = api + 'services';
  const created = await http.post(categories, {
    name: '演示新分类',
    business_type: 'wellness',
    sort_order: 15,
  });
  const categoryId = created.data.id;
  assert.equal((await http.get(categories)).data.items[1].id, categoryId);
  const newProject = await http.post(services, {
    name: '演示新项目',
    description: '项目说明',
    business_type: 'wellness',
    category_id: categoryId,
    duration_minutes: 30,
    price_cent: 8900,
    published: false,
  });
  const detail = services + '/' + newProject.data.id;
  await http.put(categories + '/' + categoryId, { name: '新分类已改名' });
  assert.equal((await http.get(detail)).data.category_name, '新分类已改名');
  await http.put(detail, { published: true });
  assert.equal(
    (await http.get(services, { params: { ...params, category_id: categoryId } })).data.items[0]
      .published,
    true,
  );
  await assert.rejects(http.delete(categories + '/' + categoryId), { statusCode: 409 });
  await http.put(detail, { published: false });
  await http.delete(detail);
  await http.delete(categories + '/' + categoryId);
  const result = await http.get(services);
  result.data.items[0].name = '临时表单输入';
  assert.equal((await http.get(services)).data.items[0].name, '肩背舒缓');
  await http.post(categories, { name: '刷新后消失', business_type: 'wellness' });
  resetDemoData();
  assert.equal((await http.get(categories)).data.items.length, 3);
});

test('签到和取消会影响预约、待处理、顾客档案和日志', async () => {
  const bookings = api + 'bookings';
  const row = bookings + '/101';
  await assert.rejects(http.post(row + '/check-in', { check_in_code: '123456' }), { code: 500017 });
  assert.equal(
    (await http.post(row + '/check-in', { check_in_code: demoCheckInCode })).data.status,
    'in_service',
  );
  assert.equal((await http.post(row + '/complete')).data.status, 'completed');
  await http.post(bookings + '/102/cancel', {
    cancellation_reason: '演示取消',
    customer_notification_status: 'pending',
  });
  const pending = () =>
    http.get(bookings, { params: { ...params, pending_action: 'customer_notification' } });
  assert((await pending()).data.items.some((item) => item.id === 102));
  await http.post(bookings + '/102/cancel', { customer_notification_status: 'notified' });
  assert(!(await pending()).data.items.some((item) => item.id === 102));
  const history = await http.get(api + 'users/201/booking-history', { params });
  assert(history.data.items.some((item) => item.id === 101 && item.status === 'completed'));
  const logs = await http.get(api + 'audit-logs', { params: { ...params, category: 'booking' } });
  assert(logs.data.items.some((event) => event.action === 'booking_completed'));
});

test('爽约更正、补记完成和解除限制会更新同一份样例数据', async () => {
  const bookings = api + 'bookings/';
  const restrictions = api + 'restrictions';
  const reset = api + 'users/203/booking-violations/reset';
  assert.equal((await http.post(bookings + '103/no-show')).data.status, 'no_show');
  assert.equal(
    (
      await http.post(bookings + '103/no-show-correction', {
        corrected_status: 'completed',
        reason: '当日已服务',
      })
    ).data.status,
    'completed',
  );
  assert.equal(
    (await http.post(bookings + '106/complete', { completion_note: '演示补记' })).data
      .completion_note,
    '演示补记',
  );
  const released = await http.post(restrictions + '/501/release', { reason: '演示解除' });
  assert(released.data.released_at);
  assert.equal((await http.get(restrictions, { params })).data.total, 0);
  assert.equal(
    (await http.post(reset, { reason: '演示重置' })).data.booking_violation_count_in_window,
    0,
  );
  const history = await http.get(api + 'users/203/restriction-history', { params });
  assert(history.data.items[0].released_at);
});

test('重叠暂停逐条撤销，仍有效时工作台显示暂停', async () => {
  const closures = api + 'closures';
  const workbench = () => http.get(api + 'workbench');
  const pause = { closure_mode: 'duration', duration_minutes: 15, request_id: 'first' };
  const one = (await http.post(closures, pause)).data.id;
  assert.equal((await http.post(closures, pause)).data.id, one);
  const two = (await http.post(closures, { ...pause, request_id: 'second' })).data.id;
  await http.post(closures + '/' + one + '/revoke');
  assert.equal((await workbench()).data.online_booking_state, 'paused');
  await http.post(closures + '/' + two + '/revoke');
  assert.equal((await workbench()).data.booking_closures.length, 0);
});

test('门店和头像只用本地图，账号操作可回读并更新日志', async () => {
  const media = new FormData();
  media.append('image', new Blob(['demo'], { type: 'image/png' }), 'fixture.png');
  const photo = (await http.post(api + 'media', media)).data;
  assert.match(photo.display_image.url, /^blob:/);
  await http.put(api + 'store', {
    images: [{ media_id: photo.media_id, usage_location: 'logo' }],
    booking_capacity: 3,
  });
  const store = (await http.get(api + 'store')).data;
  assert.equal(store.booking_capacity, 3);
  assert.equal(store.images[0].display_image.url, photo.display_image.url);
  assert.equal((await http.post(api + 'profile/avatar', media)).data.id, 9000);
  assert.equal(
    (await http.put(api + 'profile', { display_name: '测试游客名称' })).data.display_name,
    '测试游客名称',
  );
  const user = (
    await http.post(api + 'users', {
      username: 'tourist_test_operator',
      password: 'example-operator-password',
    })
  ).data;
  const path = api + 'users/' + user.id;
  await http.put(path + '/access', { role: 'customer', is_active: false });
  await http.post(path + '/reset-password', {
    admin_password: demoPassword,
    temporary_password: 'example-new-password',
  });
  const updated = (await http.get(api + 'users', { params: { ...params, user_id: user.id } })).data
    .items[0];
  assert.equal(updated.role, 'customer');
  assert.equal(updated.is_active, false);
  assert.equal(updated.must_change_password, true);
  await http.post(api + 'auth/change-password', {
    old_password: demoPassword,
    new_password: 'demo-password-changed',
  });
  await assert.rejects(http.post(path + '/reset-password', { admin_password: demoPassword }), {
    code: 200005,
  });
  const logs = (await http.get(api + 'audit-logs', { params: { ...params, category: 'account' } }))
    .data.items;
  assert(logs.some((item) => item.action === 'reset_password'));
});

test('游客实例强制使用本地适配器，未知路径和绝对地址都拒绝', async () => {
  const config = {
    adapter: () => assert.fail('不可调用外部适配器'),
    headers: { Authorization: 'test-only' },
  };
  const response = await http.get(api + 'workbench', config);
  assert.match(response.data.date, /^\d{4}-\d{2}-\d{2}$/);
  await assert.rejects(http.get(api + 'unknown', config), { statusCode: 501 });
  await assert.rejects(http.get('https://demo.invalid/api/admin/workbench', config), {
    statusCode: 501,
  });
});
