// 门店运营接口：工作台、预约列表与逐笔处理。
import { isBookingDate } from '../utils/booking.js';
import { request, RequestError } from './request.js';

const bookingsPath = '/api/admin/bookings';
const states = [
  'confirmed',
  'in_service',
  'completed',
  'cancelled',
  'no_show',
  'closed_unverified',
];
const timePattern = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/;

// 预约列表和详情共用编号与带时区的服务时间校验。
function isStaffBooking(data) {
  return (
    Number.isSafeInteger(data?.id) &&
    data.id > 0 &&
    typeof data.service_name_snapshot === 'string' &&
    timePattern.test(data.start_at) &&
    timePattern.test(data.end_at) &&
    Date.parse(data.end_at) > Date.parse(data.start_at)
  );
}

// 使用后端门店日期和统计作为工作台当前概况。
export async function getStaffWorkbench(accessToken) {
  const { data } = await request('/api/admin/workbench', { accessToken });
  const counts = [
    'confirmed_count',
    'in_service_count',
    'completed_count',
    'cancelled_count',
    'no_show_count',
    'pending_notification_count',
    'pending_action_count',
  ];
  if (
    !isBookingDate(data?.date) ||
    !['open', 'paused', 'outside_business_hours'].includes(data.online_booking_state) ||
    counts.some((field) => !Number.isSafeInteger(data[field]) || data[field] < 0) ||
    !Array.isArray(data.booking_closures) ||
    data.booking_closures.some((row) => !isStaffClosure(row))
  ) {
    throw new RequestError('暂时无法读取工作台，请重试。');
  }
  return data;
}

// 普通列表按门店日期与状态筛选，待处理按事项跨日期查询。
export async function listStaffBookings(
  { date, status, pendingAction, offset, limit },
  accessToken,
) {
  const query = ['offset=' + offset, 'limit=' + limit];
  if (date) query.push('date=' + encodeURIComponent(date));
  if (status) query.push('status=' + encodeURIComponent(status));
  if (pendingAction) query.push('pending_action=' + encodeURIComponent(pendingAction));
  const { data } = await request(bookingsPath + '?' + query.join('&'), { accessToken });
  if (
    data?.offset !== offset ||
    data.limit !== limit ||
    !Number.isSafeInteger(data.total) ||
    data.total < 0 ||
    !Array.isArray(data.items) ||
    data.items.length > limit ||
    data.items.some((row) => !isStaffBooking(row) || !states.includes(row.status))
  ) {
    throw new RequestError('暂时无法读取门店预约，请重试。');
  }
  return data;
}

// 详情与成功写操作都核对编号和历史数组，再交给页面显示。
function readDetail(data, id) {
  if (
    !isStaffBooking(data) ||
    data.id !== id ||
    !states.includes(data.status) ||
    !Array.isArray(data.status_history)
  ) {
    throw new RequestError('暂时无法读取预约结果，请刷新详情。');
  }
  return data;
}

// 在当前运营账号权限下读取门店预约的完整详情。
export async function getStaffBooking(id, accessToken) {
  const { data } = await request(bookingsPath + '/' + id, { accessToken });
  return readDetail(data, id);
}

// 快捷签到先用六位码查询候选，空数组代表没有可签到预约。
export async function lookupStaffCheckIn(code, accessToken) {
  const { data } = await request(bookingsPath + '/check-in-candidates', {
    method: 'POST',
    data: { check_in_code: code },
    accessToken,
  });
  if (
    !Array.isArray(data) ||
    data.some(
      (row) =>
        !isStaffBooking(row) ||
        (row.booking_phone_snapshot_last_four !== null &&
          !/^[0-9]{4}$/.test(row.booking_phone_snapshot_last_four)),
    )
  ) {
    throw new RequestError('暂时无法核对签到预约，请重试。');
  }
  return data;
}

// 已定位预约后复用原签到接口。快捷入口携带刚核对的开始时间。
export async function checkInStaffBooking(id, code, accessToken, expectedStartAt) {
  const { data } = await request(bookingsPath + '/' + id + '/check-in', {
    method: 'POST',
    data: {
      check_in_code: code,
      ...(expectedStartAt ? { expected_start_at: expectedStartAt } : {}),
    },
    accessToken,
  });
  return readDetail(data, id);
}

// 首次取消提交原因和告知结果，补记告知时只提交结果。
export async function saveStaffCancellation(id, payload, accessToken) {
  const { data } = await request(bookingsPath + '/' + id + '/cancel', {
    method: 'POST',
    data: payload,
    accessToken,
  });
  return readDetail(data, id);
}

// 爽约由运营核实后提交，后端保留历史并决定是否记录限制。
export async function markStaffNoShow(id, accessToken) {
  const { data } = await request(bookingsPath + '/' + id + '/no-show', {
    method: 'POST',
    accessToken,
  });
  return readDetail(data, id);
}

// 更正实际结果，仍以服务端返回的预约详情为准。
export async function correctStaffNoShow(id, payload, accessToken) {
  const { data } = await request(bookingsPath + '/' + id + '/no-show-correction', {
    method: 'POST',
    data: payload,
    accessToken,
  });
  return readDetail(data, id);
}

// 当前限制只用于工作台核对。通过认证请求读取，不接入页面缓存。
export async function listActiveBookingRestrictions({ offset, limit, keyword }, accessToken) {
  const query = ['offset=' + offset, 'limit=' + limit];
  if (keyword) query.push('keyword=' + encodeURIComponent(keyword));
  const { data } = await request('/api/admin/restrictions?' + query.join('&'), { accessToken });
  if (
    data?.offset !== offset ||
    data.limit !== limit ||
    !Number.isSafeInteger(data.total) ||
    data.total < 0 ||
    !Array.isArray(data.items) ||
    data.items.length > limit ||
    data.items.some(
      (row) =>
        !Number.isSafeInteger(row?.id) ||
        row.id < 1 ||
        !Number.isSafeInteger(row.user_id) ||
        row.user_id < 1 ||
        (row.display_name !== null && typeof row.display_name !== 'string') ||
        (row.booking_phone_masked !== null &&
          !/^[0-9]{3}\*{4}[0-9]{4}$/.test(row.booking_phone_masked)) ||
        !['late_cancel', 'no_show'].includes(row.source_type) ||
        !timePattern.test(row.expires_at) ||
        !Number.isFinite(Date.parse(row.expires_at)),
    )
  ) {
    throw new RequestError('暂时无法读取预约限制，请重试。');
  }
  return data;
}

// 解除只发送所选限制的编号，受影响的账号由后端按编号定位。
export async function releaseStaffBookingRestriction(id, reason, accessToken) {
  const { data } = await request('/api/admin/restrictions/' + id + '/release', {
    method: 'POST',
    data: { reason },
    accessToken,
  });
  if (data?.id !== id || (data.released_at !== null && !timePattern.test(data.released_at))) {
    throw new RequestError('暂时无法确认解除结果，请刷新后重试。');
  }
  return data;
}

// 校验暂停编号和时间区间，避免用错误回包更新接单界面。
function isStaffClosure(row) {
  return (
    Number.isSafeInteger(row?.id) &&
    row.id > 0 &&
    timePattern.test(row.start_at) &&
    timePattern.test(row.end_at) &&
    Date.parse(row.end_at) > Date.parse(row.start_at)
  );
}

// 创建暂停与撤销共用响应检查。撤销只传目标编号。
export async function saveStaffClosure(accessToken, { id, payload }) {
  const path = id ? '/api/admin/closures/' + id + '/revoke' : '/api/admin/closures';
  const { data } = await request(path, { method: 'POST', data: payload, accessToken });
  if (!isStaffClosure(data) || (id && data.id !== id)) {
    throw new RequestError('暂时无法确认接单状态，请刷新后重试。');
  }
  return data;
}

// 正常完成省略请求体，漏签到时随当前操作提供备注。
export async function completeStaffBooking(id, note, accessToken) {
  const { data } = await request(bookingsPath + '/' + id + '/complete', {
    method: 'POST',
    data: note ? { completion_note: note } : undefined,
    accessToken,
  });
  return readDetail(data, id);
}
