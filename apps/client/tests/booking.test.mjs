// 预约前端回归：核对门店日期、防重编号、接口正文和本人会话保护。
import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import { createPinia, setActivePinia } from 'pinia';
import {
  cancelBooking,
  createBooking,
  getBooking,
  getBookingTimeSlots,
  getCancellationPreview,
  getRescheduleTimeSlots,
  listMyBookings,
  rescheduleBooking,
} from '../src/api/bookings.js';
import { useWechatSession } from '../src/stores/wechat-session.js';
import {
  bookingAttempt,
  bookingDates,
  isBookingDate,
  shiftBookingDate,
} from '../src/utils/booking.js';
import { listActiveBookingRestrictions } from '../src/api/staff-bookings.js';
import { groupStaffBookings } from '../src/utils/staff-booking.js';
import {
  readSeenStoreCancellations,
  rememberStoreCancellations,
} from '../src/utils/store-cancellation-notices.js';

afterEach(() => {
  delete globalThis.uni;
  setActivePinia(undefined);
});

test('按门店日期跨月，开放 0 天时只给今天', () => {
  const now = Date.parse('2026-11-30T16:01:00Z');
  assert.deepEqual(
    bookingDates(1, now).map(({ date }) => date),
    ['2026-12-01', '2026-12-02'],
  );
  assert.equal(bookingDates(0, now).length, 1);
  assert.equal(isBookingDate('2026-11-31'), false);
});

// 工作台按实际日历日期前后跳转，跨月底、跨年和闰日保持正确。
test('工作台快捷日期按门店日期跨月和跨年', () => {
  assert.equal(shiftBookingDate('2026-12-01', -1), '2026-11-30');
  assert.equal(shiftBookingDate('2026-12-31', 1), '2027-01-01');
  assert.equal(shiftBookingDate('2028-03-01', -1), '2028-02-29');
  assert.equal(shiftBookingDate('2026-11-31', -1), '');
});

// 当前限制的分页请求沿用搜索词，只编码一次并省略空值。
test('解除限制列表向后端传递分页与搜索条件', async () => {
  const queries = [];
  globalThis.uni = {
    request(call) {
      const query = new URLSearchParams(call.url.split('?')[1]);
      queries.push(query);
      const data = { offset: Number(query.get('offset')), limit: 20, total: 0, items: [] };
      call.success({ statusCode: 200, data: { code: 0, message: '查询成功', data } });
    },
  };
  await listActiveBookingRestrictions({ offset: 0, limit: 20 }, 'token');
  await listActiveBookingRestrictions({ offset: 20, limit: 20, keyword: '小周 & 1' }, 'token');
  assert.equal(queries[0].has('keyword'), false);
  assert.equal(queries[1].get('keyword'), '小周 & 1');
  assert.equal(queries[1].get('offset'), '20');
});

// 只有「已取消」查询携带事件排序，提醒可独立返回在空的主列表旁。
test('查询已取消首屏可带排序和提醒，翻页只读取预约列表', async () => {
  const queries = [];
  globalThis.uni = {
    request(call) {
      const query = new URLSearchParams(call.url.split('?')[1]);
      queries.push(query);
      const data = { offset: Number(query.get('offset')), limit: 20, total: 0, items: [] };
      if (query.has('include_store_cancellations')) {
        data.recent_store_cancellations = [
          {
            booking_id: 9,
            service_name_snapshot: '肩背舒缓',
            start_at: '2026-12-02T15:00:00+08:00',
            cancelled_at: '2026-12-02T10:00:00+08:00',
          },
        ];
      }
      call.success({ statusCode: 200, data: { code: 0, message: '查询成功', data } });
    },
  };
  const base = { limit: 20, statuses: ['cancelled'], sort: 'cancelled_at_desc' };
  const page = await listMyBookings(
    { ...base, offset: 0, includeStoreCancellations: true },
    'token',
    3,
  );
  assert.equal(page.recent_store_cancellations[0].booking_id, 9);
  assert.equal(queries[0].get('status'), 'cancelled');
  assert.equal(queries[0].get('sort'), 'cancelled_at_desc');
  assert.equal(queries[0].get('include_store_cancellations'), 'true');
  await listMyBookings({ ...base, offset: 20 }, 'token', 3);
  assert.equal(queries[1].has('include_store_cancellations'), false);
});

// 已知道的编号按账号持久化，新记录与另一账号独立，过期项会清理。
test('取消提醒记录可以重读、区分账号和清理到期项', () => {
  const storage = new Map();
  globalThis.uni = {
    getStorageSync: (key) => storage.get(key),
    setStorageSync: (key, value) => storage.set(key, value),
    removeStorageSync: (key) => storage.delete(key),
  };
  rememberStoreCancellations(11, [9, 12]);
  assert.deepEqual([...readSeenStoreCancellations(11)], [9, 12]);
  assert.equal(readSeenStoreCancellations(11).has(13), false);
  assert.deepEqual([...readSeenStoreCancellations(12)], []);
  storage.get('store-cancellation-notices:11')[0].expiresAt = Date.now() - 1;
  assert.deepEqual([...readSeenStoreCancellations(11)], [12]);
  assert.equal(storage.get('store-cancellation-notices:11').length, 1);
});

// 同日同开始时间共享标题，保留各自结束时间且不会跨日合并。
test('运营列表按日期和开始时间归组并保留独立预约', () => {
  const now = Date.parse('2026-12-01T10:20:00+08:00');
  const row = (id, date, start, end, status) => ({
    id,
    start_at: date + 'T' + start + ':00+08:00',
    end_at: date + 'T' + end + ':00+08:00',
    status,
  });
  const groups = groupStaffBookings(
    [
      row(2, '2026-12-01', '10:30', '11:30', 'confirmed'),
      row(4, '2026-12-02', '10:30', '11:15', 'confirmed'),
      row(1, '2026-12-01', '10:30', '11:15', 'in_service'),
      row(3, '2026-12-01', '10:45', '11:30', 'confirmed'),
    ],
    now,
  );
  assert.deepEqual(
    groups.map((group) => group.rows.map((item) => item.id)),
    [[1, 2], [3], [4]],
  );
  assert.deepEqual(
    groups[0].rows.map((item) => item.end_at.slice(11, 16)),
    ['11:15', '11:30'],
  );
});

test('相同提交使用同一个 UUID，更换选时或备注才轮换', () => {
  const body = { service_id: 2, date: '2026-12-01', start_time: '10:30', note: null };
  const attempt = bookingAttempt(null, body);
  assert.match(
    attempt.requestId,
    /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/,
  );
  assert.equal(bookingAttempt(attempt, { ...body }), attempt);
  assert.notEqual(bookingAttempt(attempt, { ...body, note: '靠窗' }).requestId, attempt.requestId);
});

// 改约沿用本人凭据，确认请求只提交已有契约中的三个字段。
test('改约查看本人时段，成功结果核对预约和归属', async () => {
  const calls = [];
  const date = '2026-12-01';
  const slots = [{ start_time: '10:30', end_time: '11:15', available: true }];
  const updated = {
    id: 9,
    user_id: 3,
    status: 'confirmed',
    service_name_snapshot: '测试项目',
    price_cent_snapshot: 9900,
    cancelled_by_store: false,
    start_at: date + 'T10:30:00+08:00',
    end_at: date + 'T11:15:00+08:00',
    previous_start_at: date + 'T09:00:00+08:00',
  };
  globalThis.uni = {
    request(call) {
      calls.push(call);
      const data = call.url.endsWith('/time-slots') ? { service_id: 2, date, slots } : updated;
      call.success({ statusCode: 200, data: { code: 0, message: '成功', data } });
    },
  };
  const payload = {
    date,
    start_time: '10:30',
    request_id: bookingAttempt(null, { date }).requestId,
  };
  assert.deepEqual(await getRescheduleTimeSlots(9, 2, date, 'token'), slots);
  assert.deepEqual(await rescheduleBooking(9, payload, 'token', 3), updated);
  assert.match(calls[0].url, /\/api\/bookings\/9\/time-slots$/);
  assert.deepEqual(calls[0].data, { date });
  assert.match(calls[1].url, /\/api\/bookings\/9\/reschedule$/);
  assert.equal(calls[1].method, 'POST');
  assert.equal(calls[1].header.Authorization, 'Bearer token');
  assert.deepEqual(calls[1].data, payload);
  await assert.rejects(() => getRescheduleTimeSlots(9, 8, date, 'token'), /预约时间/);
  await assert.rejects(() => rescheduleBooking(9, payload, 'token', 4), /改约结果/);
});

// 取消预览只读，提交沿用已确认的后果，并拒绝把其它预约或非取消状态当作成功。
test('取消接收实时预览并按本人及终态校验提交结果', async () => {
  const calls = [];
  const preview = {
    is_late_cancel: true,
    late_cancel_threshold_minutes: 120,
    booking_violation_count_in_window: 1,
    booking_violation_window_days: 30,
    restriction_days_if_cancelled: 7,
  };
  const detail = {
    id: 9,
    user_id: 3,
    status: 'cancelled',
    service_name_snapshot: '测试项目',
    price_cent_snapshot: 9900,
    cancelled_by_store: false,
    start_at: '2030-01-01T10:30:00+08:00',
    end_at: '2030-01-01T11:15:00+08:00',
    check_in_code: null,
  };
  globalThis.uni = {
    request(call) {
      calls.push(call);
      const data = call.url.endsWith('/cancel-preview') ? preview : detail;
      call.success({ statusCode: 200, data: { code: 0, message: '成功', data } });
    },
  };
  const body = {
    cancellation_reason: 'other',
    cancellation_note: '当天不能到店',
    accept_late_cancel: true,
    accepted_restriction_days: 7,
  };
  assert.deepEqual(await getCancellationPreview(9, 'token'), preview);
  assert.match(calls[0].url, /\/api\/bookings\/9\/cancel-preview$/);
  assert.equal(calls[0].method, 'GET');
  assert.deepEqual(await cancelBooking(9, body, 'token', 3), detail);
  assert.match(calls[1].url, /\/api\/bookings\/9\/cancel$/);
  assert.equal(calls[1].method, 'POST');
  assert.equal(calls[1].header.Authorization, 'Bearer token');
  assert.deepEqual(calls[1].data, body);
  await assert.rejects(() => cancelBooking(10, body, 'token', 3), /取消结果/);
  await assert.rejects(() => cancelBooking(9, body, 'token', 4), /取消结果/);
  detail.status = 'confirmed';
  await assert.rejects(() => cancelBooking(9, body, 'token', 3), /取消结果/);
  preview.is_late_cancel = false;
  await assert.rejects(() => getCancellationPreview(9, 'token'), /取消规则/);
  preview.restriction_days_if_cancelled = null;
  assert.deepEqual(await getCancellationPreview(9, 'token'), preview);
});

test('公开选时只传指定日期，提交不携带电话，详情拒绝其他账号的响应', async () => {
  const calls = [];
  globalThis.uni = {
    request(call) {
      calls.push(call);
      const result = call.url.endsWith('/time-slots')
        ? {
            service_id: 2,
            date: '2026-12-01',
            slots: [{ start_time: '10:30', end_time: '11:15', available: true }],
          }
        : {
            id: 9,
            user_id: 3,
            service_name_snapshot: '测试项目',
            price_cent_snapshot: 9900,
            cancelled_by_store: false,
            status: 'confirmed',
            start_at: '2026-12-01T10:30:00+08:00',
            end_at: '2026-12-01T11:15:00+08:00',
          };
      call.success({ statusCode: 200, data: { code: 0, message: '成功', data: result } });
    },
  };
  const body = {
    service_id: 2,
    date: '2026-12-01',
    start_time: '10:30',
    note: null,
    request_id: 'test-request',
  };
  assert.equal((await getBookingTimeSlots(2, body.date)).length, 1);
  assert.equal(calls[0].data.date, body.date);
  assert.equal(calls[0].header.Authorization, undefined);
  assert.equal((await createBooking(body, 'test-token')).id, 9);
  assert.deepEqual(calls[1].data, body);
  assert.equal(calls[1].header.Authorization, 'Bearer test-token');
  await assert.rejects(() => getBooking(9, 'test-token', 42));
  assert.equal((await getBooking(9, 'test-token', 3)).id, 9);
});

test('本人预约请求收到失效错误时要求重新登录，游客不发请求', async () => {
  setActivePinia(createPinia());
  globalThis.uni = {
    getStorageSync: () => ({ accessToken: 'test-token', expiresAt: Date.now() + 60_000 }),
    setStorageSync() {},
    removeStorageSync() {},
    request({ url, success }) {
      if (url.endsWith('/me')) {
        success({
          statusCode: 200,
          data: {
            code: 0,
            message: '成功',
            data: {
              id: 3,
              display_name: null,
              role: 'customer',
              is_active: true,
              booking_phone_masked: null,
              booking_restricted_until: null,
              avatar: null,
            },
          },
        });
      } else {
        success({ statusCode: 401, data: { code: 200003, message: '登录失效', data: null } });
      }
    },
  };
  const session = useWechatSession();
  assert.equal(await session.runProtectedRequest(() => assert.fail('游客发了受保护请求')), null);
  assert.equal(await session.refresh(), true);
  assert.equal(
    await session.runProtectedRequest((token, owner) => getBooking(9, token, owner)),
    null,
  );
  assert.equal(session.user, null);
  assert.equal(session.needsReauth, true);
});
