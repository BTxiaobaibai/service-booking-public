// 顾客预约接口：查询时段、提交预约、读取本人列表及详情、取消和改约。
import { isBookingTimeRange } from '../utils/booking.js';
import { request, RequestError } from './request.js';

const statuses = ['confirmed', 'in_service', 'completed', 'cancelled', 'no_show'];
const dateTimePattern = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/;

// 核对本人预约快照：列表和详情共用身份、状态和基本时间校验。
function isBookingRecord(data, userId) {
  return (
    Number.isSafeInteger(data?.id) &&
    data.id > 0 &&
    data.user_id === userId &&
    statuses.includes(data.status) &&
    typeof data.service_name_snapshot === 'string' &&
    dateTimePattern.test(data.start_at) &&
    dateTimePattern.test(data.end_at) &&
    Date.parse(data.end_at) > Date.parse(data.start_at)
  );
}

// 两种选时接口共用回包校验，按所查日期和项目确认时段属于当前页面。
async function readTimeSlots(path, serviceId, date, accessToken) {
  const { data } = await request(path, { data: { date }, accessToken });
  if (
    data?.service_id !== serviceId ||
    data.date !== date ||
    !Array.isArray(data.slots) ||
    !data.slots.every(
      (slot) =>
        isBookingTimeRange(slot?.start_time, slot?.end_time) && typeof slot.available === 'boolean',
    )
  ) {
    throw new RequestError('暂时无法读取可预约时间，请重试。');
  }
  return data.slots;
}

// 确认页与项目详情查询上架项目的公开可约时间。
export function getBookingTimeSlots(serviceId, date) {
  return readTimeSlots('/api/services/' + serviceId + '/time-slots', serviceId, date);
}

// 改约选时查询本人原单，由后端保留快照并在容量查询中排除原占用。
export function getRescheduleTimeSlots(bookingId, serviceId, date, accessToken) {
  return readTimeSlots('/api/bookings/' + bookingId + '/time-slots', serviceId, date, accessToken);
}

// 新建预约只发送已确认的选时与备注，服务端读取联系电话并验证是否还能约。
export async function createBooking(payload, accessToken) {
  const { data } = await request('/api/bookings', { method: 'POST', data: payload, accessToken });
  if (!Number.isSafeInteger(data?.id) || data.id < 1) {
    throw new RequestError('暂时无法确认预约结果，请重试。');
  }
  return data;
}

// 核对近期取消提醒的编号和展示字段，拒绝异常回包。
function isStoreCancellationNotice(item) {
  return (
    Number.isSafeInteger(item?.booking_id) &&
    item.booking_id > 0 &&
    typeof item.service_name_snapshot === 'string' &&
    dateTimePattern.test(item.start_at) &&
    dateTimePattern.test(item.cancelled_at)
  );
}

// 按状态读取一页本人预约，首屏可同时请求独立的门店取消提醒。
export async function listMyBookings(
  { offset, limit, statuses, view, sort, includeStoreCancellations },
  accessToken,
  userId,
) {
  const query = ['offset=' + offset, 'limit=' + limit];
  if (view) query.push('view=' + encodeURIComponent(view));
  if (sort) query.push('sort=' + encodeURIComponent(sort));
  if (includeStoreCancellations) query.push('include_store_cancellations=true');
  for (const status of statuses) query.push('status=' + encodeURIComponent(status));
  const { data } = await request('/api/bookings?' + query.join('&'), { accessToken });
  if (
    data?.offset !== offset ||
    data.limit !== limit ||
    !Number.isSafeInteger(data.total) ||
    data.total < 0 ||
    !Array.isArray(data.items) ||
    data.items.length > limit ||
    !data.items.every((item) => isBookingRecord(item, userId)) ||
    (includeStoreCancellations &&
      (!Array.isArray(data.recent_store_cancellations) ||
        !data.recent_store_cancellations.every(isStoreCancellationNotice)))
  ) {
    throw new RequestError('暂时无法读取预约列表，请重试。');
  }
  return data;
}

// 本人详情与取消、改约成功响应同形，都要核对预约编号、归属及历史时间。
function isBookingDetail(data, bookingId, userId) {
  return (
    data?.id === bookingId &&
    isBookingRecord(data, userId) &&
    Number.isSafeInteger(data.price_cent_snapshot) &&
    typeof data.cancelled_by_store === 'boolean' &&
    (data.previous_start_at == null || dateTimePattern.test(data.previous_start_at)) &&
    (data.no_show_marked_at == null || dateTimePattern.test(data.no_show_marked_at))
  );
}

// 始终从本人详情接口读取预约快照、变更时间和有效签到码。
export async function getBooking(bookingId, accessToken, userId) {
  const { data } = await request('/api/bookings/' + bookingId, { accessToken });
  if (!isBookingDetail(data, bookingId, userId)) {
    throw new RequestError('暂时无法读取预约详情，请重试。');
  }
  return data;
}

// 打开取消卡或规则发生变化时读取最新后果，异常回包不能作为确认依据。
export async function getCancellationPreview(bookingId, accessToken) {
  const { data } = await request('/api/bookings/' + bookingId + '/cancel-preview', { accessToken });
  const days = data?.restriction_days_if_cancelled;
  if (
    typeof data?.is_late_cancel !== 'boolean' ||
    !Number.isSafeInteger(data.booking_violation_count_in_window) ||
    data.booking_violation_count_in_window < 0 ||
    !Number.isSafeInteger(data.booking_violation_window_days) ||
    data.booking_violation_window_days < 1 ||
    (days !== null && (!data.is_late_cancel || !Number.isSafeInteger(days) || days < 1))
  ) {
    throw new RequestError('暂时无法核对取消规则，请重试。');
  }
  return data;
}

// 确认取消后核对本人、预约编号和终态，再回填详情。
export async function cancelBooking(bookingId, payload, accessToken, userId) {
  const { data } = await request('/api/bookings/' + bookingId + '/cancel', {
    method: 'POST',
    data: payload,
    accessToken,
  });
  if (!isBookingDetail(data, bookingId, userId) || data.status !== 'cancelled') {
    throw new RequestError('暂时无法确认取消结果，请重试。');
  }
  return data;
}

// 确认改约只提交目标时间及改约编号，成功返回用于回填当前页面的完整详情。
export async function rescheduleBooking(bookingId, payload, accessToken, userId) {
  const { data } = await request('/api/bookings/' + bookingId + '/reschedule', {
    method: 'POST',
    data: payload,
    accessToken,
  });
  if (!isBookingDetail(data, bookingId, userId)) {
    throw new RequestError('暂时无法确认改约结果，请重试。');
  }
  return data;
}
