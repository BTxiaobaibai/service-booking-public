// 预约读取回归：检查已有接口的筛选参数、分页和门店时序展示。
import assert from 'node:assert/strict';
import test from 'node:test';
import {
  checkInAdminBooking,
  completeAdminBooking,
  createBookingClosure,
  correctAdminBookingNoShow,
  getAdminBooking,
  getAdminUserBookingViolations,
  getAdminWorkbench,
  getBookingOverview,
  listActiveAdminRestrictions,
  listAdminBookings,
  markAdminBookingNoShow,
  releaseAdminRestriction,
  resetAdminUserBookingViolations,
  revokeBookingClosure,
  saveAdminBookingCancellation,
} from '../src/api/bookings.js';
import { http } from '../src/api/http.js';
import { bookingPendingLabel, bookingTimeRange } from '../src/utils/booking-display.js';

const booking = {
  id: 18,
  service_name_snapshot: '肩背舒缓',
  start_at: '2030-01-01T23:30:00+08:00',
  end_at: '2030-01-02T00:15:00+08:00',
  status: 'confirmed',
  customer_notification_status: null,
};

// 使用本地适配器返回现有响应外层，并保留 Axios 真实参数转换。
function replyWith(context, handle) {
  const previous = http.defaults.adapter;
  http.defaults.adapter = async (config) => ({
    config,
    status: 200,
    data: { code: 0, message: '查询成功。', data: handle(config) },
  });
  context.after(() => {
    http.defaults.adapter = previous;
  });
}

test('普通预约和跨日待处理仅发送各自筛选条件', async (context) => {
  const calls = [];
  replyWith(context, ({ url, params }) => {
    calls.push({ url, params });
    return { total: 31, offset: params.offset, limit: params.limit, items: [booking] };
  });
  const result = await listAdminBookings({
    date: '2030-01-01',
    status: 'confirmed',
    offset: 20,
    limit: 10,
  });
  await listAdminBookings({ date: '', pendingAction: 'service_outcome', offset: 0, limit: 10 });
  await listAdminBookings({ bookingId: 18, offset: 0, limit: 10 });
  await listAdminBookings({ keyword: '小白_', status: 'completed', offset: 10, limit: 10 });

  assert.equal(result.total, 31);
  assert.deepEqual(calls, [
    {
      url: '/api/admin/bookings',
      params: { offset: 20, limit: 10, date: '2030-01-01', status: 'confirmed' },
    },
    {
      url: '/api/admin/bookings',
      params: { offset: 0, limit: 10, pending_action: 'service_outcome' },
    },
    {
      url: '/api/admin/bookings',
      params: { offset: 0, limit: 10, booking_id: 18 },
    },
    {
      url: '/api/admin/bookings',
      params: { offset: 10, limit: 10, keyword: '小白_', status: 'completed' },
    },
  ]);
});

test('遇到错误页码或详情编号时返回可重试的提示', async (context) => {
  replyWith(context, ({ url }) =>
    url.endsWith('/18')
      ? { ...booking, id: 19 }
      : { total: 1, offset: 20, limit: 10, items: [booking] },
  );
  await assert.rejects(listAdminBookings({ offset: 0, limit: 10 }), /预约列表/);
  await assert.rejects(getAdminBooking(18), /预约详情/);
});

test('列表概况使用服务端门店日期和跨日总数，详情只保留需要的信息', async (context) => {
  replyWith(context, ({ url }) => {
    if (url.endsWith('/workbench')) return { date: '2030-01-01', pending_action_count: 0 };
    return { ...booking, note: '', status_history: [], booking_phone_snapshot: null };
  });
  assert.deepEqual(await getBookingOverview(), { date: '2030-01-01', pendingCount: 0 });
  assert.deepEqual(await getAdminBooking(18), {
    ...booking,
    user_id: null,
    booking_phone_snapshot: null,
    note: '',
    completion_note: null,
    cancellation_reason: null,
    status_history: [],
  });
});

test('时段使用门店本地时间，待告知和待结单保留实际状态', () => {
  assert.equal(bookingTimeRange(booking), '23:30 – 2030-01-02 00:15');
  const end = Date.parse(booking.end_at);
  assert.equal(bookingPendingLabel(booking, end - 1), '');
  assert.equal(bookingPendingLabel(booking, end), '待结单');
  assert.equal(bookingPendingLabel(booking, end - 1, true), '待结单');
  assert.equal(bookingPendingLabel({ ...booking, status: 'closed_unverified' }, end), '');
  assert.equal(
    bookingPendingLabel(
      { ...booking, status: 'cancelled', customer_notification_status: 'pending' },
      end,
    ),
    '待告知',
  );
});

test('签到保留前导零，普通完成无请求体，补记携带备注', async (context) => {
  const calls = [];
  const occurred_at = '2030-01-01T23:33:00+08:00';
  replyWith(context, ({ url, data }) => {
    calls.push([url, data]);
    return {
      ...booking,
      booking_phone_snapshot: '13800000000',
      check_in_code: '048206',
      status_history: [{ event_type: 'checked_in', occurred_at, actor_user_id: 9 }],
    };
  });
  const signed = await checkInAdminBooking(18, '048206');
  await completeAdminBooking(18, '');
  await completeAdminBooking(18, '现场已完成');
  assert.deepEqual(calls, [
    ['/api/admin/bookings/18/check-in', '{"check_in_code":"048206"}'],
    ['/api/admin/bookings/18/complete', undefined],
    ['/api/admin/bookings/18/complete', '{"completion_note":"现场已完成"}'],
  ]);
  assert.equal(signed.booking_phone_snapshot, '13800000000');
  assert.deepEqual(signed.status_history, [{ event_type: 'checked_in', occurred_at }]);
  assert.equal(Object.hasOwn(signed, 'check_in_code'), false);
});

test('标记爽约不发送请求体，更正发送结果与原因并保留两条历史', async (context) => {
  const calls = [];
  const marked = { event_type: 'no_show_marked', occurred_at: booking.end_at };
  const reason = '门店核实顾客已到店。';
  replyWith(context, ({ url, data, signal }) => {
    calls.push({ url, data, signal });
    const detail = { ...booking, user_id: 42, status: 'no_show', status_history: [marked] };
    if (url.endsWith('/no-show')) return detail;
    const { corrected_status } = JSON.parse(data);
    detail.status = corrected_status;
    detail.status_history.push({
      event_type: 'no_show_corrected',
      occurred_at: booking.end_at,
      corrected_status,
      correction_reason: reason,
      actor_user_id: 9,
    });
    return detail;
  });
  const { signal } = new AbortController();
  const noShow = await markAdminBookingNoShow(18, signal);
  const corrected = await correctAdminBookingNoShow(18, 'completed', reason, signal);

  assert.deepEqual(calls, [
    { url: '/api/admin/bookings/18/no-show', data: undefined, signal },
    {
      url: '/api/admin/bookings/18/no-show-correction',
      data: JSON.stringify({ corrected_status: 'completed', reason }),
      signal,
    },
  ]);
  assert.equal(noShow.status, 'no_show');
  assert.equal(corrected.status, 'completed');
  assert.equal(corrected.user_id, 42);
  assert.deepEqual(corrected.status_history, [
    marked,
    {
      event_type: 'no_show_corrected',
      occurred_at: booking.end_at,
      corrected_status: 'completed',
      correction_reason: reason,
    },
  ]);
});

test('工作台使用服务端接单状态，创建与撤销分别保持原请求体约定', async (context) => {
  const row = {
    id: 12,
    closure_mode: 'duration',
    start_at: '2030-01-01T12:00:00+08:00',
    end_at: '2030-01-01T12:30:00+08:00',
    revoked_at: null,
  };
  const calls = [];
  replyWith(context, ({ url, method, data }) => {
    calls.push([url, method, data]);
    if (method === 'get') {
      return {
        date: '2030-01-01',
        pending_action_count: 2,
        confirmed_count: 1,
        in_service_count: 0,
        completed_count: 1,
        cancelled_count: 0,
        online_booking_state: 'outside_business_hours',
        booking_closures: [row],
      };
    }
    if (url.endsWith('/revoke')) return { ...row, revoked_at: row.start_at };
    return row;
  });
  const payload = {
    closure_mode: 'duration',
    duration_minutes: 30,
    request_id: '773e6c12-5c4f-482e-a90f-ea3748e372e1',
  };
  assert.equal((await getAdminWorkbench()).online_booking_state, 'outside_business_hours');
  assert.deepEqual(await createBookingClosure(payload), row);
  assert.equal((await revokeBookingClosure(12)).revoked_at, row.start_at);
  assert.deepEqual(calls, [
    ['/api/admin/workbench', 'get', undefined],
    ['/api/admin/closures', 'post', JSON.stringify(payload)],
    ['/api/admin/closures/12/revoke', 'post', undefined],
  ]);
});

test('有效限制按关键词分页，解除按限制编号提交并识别自然到期', async (context) => {
  const row = {
    id: 18,
    user_id: 42,
    display_name: '小林',
    booking_phone_masked: '138****0000',
    source_type: 'no_show',
    expires_at: booking.end_at,
  };
  const calls = [];
  replyWith(context, ({ url, params, data }) => {
    calls.push({ url, params, data });
    if (params) {
      return {
        ...params,
        total: 21,
        items: [
          {
            ...row,
            booking_phone_masked:
              params.keyword === '异常' ? '13800000000' : row.booking_phone_masked,
          },
        ],
      };
    }
    const releasedAt = JSON.parse(data).reason === '已核实依据。' ? booking.start_at : null;
    return { ...row, released_at: releasedAt };
  });

  const result = await listActiveAdminRestrictions({ keyword: '小林', offset: 20, limit: 20 });
  await listActiveAdminRestrictions({ keyword: '', offset: 0, limit: 20 });
  await assert.rejects(
    listActiveAdminRestrictions({ keyword: '异常', offset: 0, limit: 20 }),
    /无法读取预约限制/,
  );
  const released = await releaseAdminRestriction(row.id, '已核实依据。');
  const expired = await releaseAdminRestriction(row.id, '记录已到期。');

  assert.deepEqual(result.items, [row]);
  assert.deepEqual(calls[0], {
    url: '/api/admin/restrictions',
    params: { offset: 20, limit: 20, keyword: '小林' },
    data: undefined,
  });
  assert.deepEqual(calls[1].params, { offset: 0, limit: 20 });
  assert.equal(calls[3].url, '/api/admin/restrictions/18/release');
  assert.deepEqual(JSON.parse(calls[3].data), { reason: '已核实依据。' });
  assert.deepEqual(released, { releasedAt: booking.start_at, expiresAt: booking.end_at });
  assert.deepEqual(expired, { releasedAt: null, expiresAt: booking.end_at });
});

test('顾客违规查询与重置按账号编号，空限制仍返回计次', async (context) => {
  const reason = '已核实特殊情况';
  const calls = [];
  replyWith(context, ({ url, method, data }) => {
    calls.push([url, method, data]);
    if (method === 'post') {
      return { booking_violation_reset_at: booking.start_at, released_restriction_id: null };
    }
    return { booking_violation_count_in_window: 1, items: [] };
  });

  assert.deepEqual(await getAdminUserBookingViolations(42), {
    booking_violation_count_in_window: 1,
    items: [],
  });
  assert.equal((await resetAdminUserBookingViolations(42, reason)).released_restriction_id, null);
  assert.deepEqual(calls, [
    ['/api/admin/users/42/restrictions', 'get', undefined],
    ['/api/admin/users/42/booking-violations/reset', 'post', JSON.stringify({ reason })],
  ]);
});

test('门店取消与补记告知共用路由，补记请求省略原取消原因', async (context) => {
  const calls = [];
  const reason = '门店临时无法安排接待。';
  replyWith(context, ({ url, data }) => {
    const payload = JSON.parse(data);
    calls.push([url, payload]);
    const status = payload.customer_notification_status;
    const event = status === 'pending' ? 'store_cancelled' : 'customer_notified';
    return {
      ...booking,
      status: 'cancelled',
      customer_notification_status: status,
      cancellation_reason: reason,
      status_history: [{ event_type: event, occurred_at: booking.start_at }],
    };
  });
  const cancelled = await saveAdminBookingCancellation(18, {
    cancellation_reason: reason,
    customer_notification_status: 'pending',
  });
  const notified = await saveAdminBookingCancellation(18, {
    customer_notification_status: 'notified',
  });
  assert.deepEqual(calls, [
    [
      '/api/admin/bookings/18/cancel',
      { cancellation_reason: reason, customer_notification_status: 'pending' },
    ],
    ['/api/admin/bookings/18/cancel', { customer_notification_status: 'notified' }],
  ]);
  assert.equal(cancelled.status, 'cancelled');
  assert.equal(cancelled.customer_notification_status, 'pending');
  assert.equal(notified.customer_notification_status, 'notified');
  assert.equal(notified.cancellation_reason, reason);
  assert.equal(notified.status_history[0].event_type, 'customer_notified');
});
