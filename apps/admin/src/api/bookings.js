// 后台预约接口：查询预约与工作台，并处理预约、暂停接单和预约限制。
import { bookingStatusLabels } from '../utils/booking-display.js';
import { http, RequestError } from '#admin-http';

const bookingsPath = '/api/admin/bookings';
const restrictionsPath = '/api/admin/restrictions';
const usersPath = '/api/admin/users';
const closuresPath = '/api/admin/closures';
export const bookingRestrictionSources = { late_cancel: '临期取消', no_show: '爽约' };
const datePattern = /^\d{4}-\d{2}-\d{2}$/;
const timePattern = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/;

// 判断列表和详情共同使用的预约编号、状态与服务时间是否可显示。
function isBooking(row) {
  return (
    Number.isSafeInteger(row?.id) &&
    row.id > 0 &&
    typeof row.service_name_snapshot === 'string' &&
    Object.hasOwn(bookingStatusLabels, row.status) &&
    typeof row.start_at === 'string' &&
    typeof row.end_at === 'string' &&
    timePattern.test(row.start_at) &&
    timePattern.test(row.end_at) &&
    Date.parse(row.end_at) > Date.parse(row.start_at)
  );
}

// 读取预约列表和工作台共用的门店日期及跨日待处理数。
async function readWorkbench(signal) {
  const { data } = await http.get('/api/admin/workbench', { signal });
  if (
    typeof data?.date !== 'string' ||
    !datePattern.test(data.date) ||
    !Number.isSafeInteger(data.pending_action_count) ||
    data.pending_action_count < 0
  ) {
    throw new RequestError('暂时无法读取门店日期和待处理数量，请重试。');
  }
  return data;
}

// 预约列表只读取其需要的门店日期和待处理数。
export async function getBookingOverview(signal) {
  const data = await readWorkbench(signal);
  return { date: data.date, pendingCount: data.pending_action_count };
}

// 校验工作台及暂停操作接口共用的记录结构。
function isClosure(row) {
  return (
    Number.isSafeInteger(row?.id) &&
    row.id > 0 &&
    ['duration', 'today', 'custom'].includes(row.closure_mode) &&
    isBookingTimestamp(row.start_at) &&
    isBookingTimestamp(row.end_at) &&
    Date.parse(row.end_at) > Date.parse(row.start_at) &&
    (row.revoked_at === null || isBookingTimestamp(row.revoked_at))
  );
}

// 工作台操作以服务端接单状态为准，不从单次写入响应推断全局状态。
export async function getAdminWorkbench(signal) {
  const data = await readWorkbench(signal);
  const counts = [
    data.confirmed_count,
    data.in_service_count,
    data.completed_count,
    data.cancelled_count,
  ];
  if (
    !['open', 'paused', 'outside_business_hours'].includes(data.online_booking_state) ||
    counts.some((count) => !Number.isSafeInteger(count) || count < 0) ||
    !Array.isArray(data.booking_closures) ||
    data.booking_closures.some((row) => !isClosure(row))
  ) {
    throw new RequestError('暂时无法读取接单状态，请重试。');
  }
  return data;
}

// 创建固定时长、今日或自定义暂停，携带同次重试使用的请求编号。
export async function createBookingClosure(payload, signal) {
  const { data } = await http.post(closuresPath, payload, { signal });
  if (!isClosure(data)) throw new RequestError('无法确认暂停结果，请刷新后查看。');
  return data;
}

// 仅撤销所选暂停，返回值用于区分已撤销和自然结束。
export async function revokeBookingClosure(id, signal) {
  const { data } = await http.post(closuresPath + '/' + id + '/revoke', undefined, { signal });
  if (!isClosure(data) || data.id !== id) {
    throw new RequestError('无法确认撤销结果，请刷新后查看。');
  }
  return data;
}

// 只传当前视图选中的条件，留空代表不限，页码换算为接口偏移。
export async function listAdminBookings(
  { date, status, pendingAction, bookingId, keyword, offset, limit },
  signal,
) {
  const params = { offset, limit };
  if (bookingId) params.booking_id = bookingId;
  if (keyword) params.keyword = keyword;
  if (date) params.date = date;
  if (status) params.status = status;
  if (pendingAction) params.pending_action = pendingAction;
  const { data } = await http.get(bookingsPath, { params, signal });
  if (
    data?.offset !== offset ||
    data.limit !== limit ||
    !Number.isSafeInteger(data.total) ||
    data.total < 0 ||
    !Array.isArray(data.items) ||
    data.items.length > limit ||
    data.items.some((row) => !isBooking(row))
  ) {
    throw new RequestError('暂时无法读取预约列表，请重试。');
  }
  return data;
}

// 详情读取与状态更新都使用同一份预约数据，历史只读取本页所需信息。
function readAdminBooking(data, id) {
  if (!isBooking(data) || data.id !== id) {
    throw new RequestError('暂时无法读取预约详情，请重试。');
  }
  const history = Array.isArray(data.status_history) ? data.status_history : [];
  return {
    id: data.id,
    user_id: Number.isSafeInteger(data.user_id) && data.user_id > 0 ? data.user_id : null,
    service_name_snapshot: data.service_name_snapshot,
    start_at: data.start_at,
    end_at: data.end_at,
    status: data.status,
    customer_notification_status: data.customer_notification_status,
    booking_phone_snapshot: data.booking_phone_snapshot || null,
    note: data.note,
    completion_note: data.completion_note || null,
    cancellation_reason: data.cancellation_reason || null,
    status_history: history
      .filter(
        (event) => typeof event?.event_type === 'string' && timePattern.test(event.occurred_at),
      )
      .map((event) => {
        // 更正记录回显实际结果和内部原因，其他事件只保留标题和时间。
        const item = { event_type: event.event_type, occurred_at: event.occurred_at };
        if (event.event_type === 'no_show_corrected') {
          item.corrected_status = event.corrected_status;
          item.correction_reason = event.correction_reason;
        }
        return item;
      }),
  };
}

// 校验有效限制列表的一行，防止页面回显异常号码或使用错误的限制编号。
function isActiveRestriction(row) {
  return (
    Number.isSafeInteger(row?.id) &&
    row.id > 0 &&
    Number.isSafeInteger(row.user_id) &&
    row.user_id > 0 &&
    (row.display_name === null || typeof row.display_name === 'string') &&
    (row.booking_phone_masked === null ||
      /^[0-9]{3}\*{4}[0-9]{4}$/.test(row.booking_phone_masked)) &&
    Object.hasOwn(bookingRestrictionSources, row.source_type) &&
    isBookingTimestamp(row.expires_at)
  );
}

// 暂停与限制共用接口序列化的带时区时间。
function isBookingTimestamp(value) {
  return typeof value === 'string' && timePattern.test(value) && Number.isFinite(Date.parse(value));
}

// 使用既有参数查询当前有效的限制，空关键词时省略搜索条件。
export async function listActiveAdminRestrictions({ offset, limit, keyword }, signal) {
  const params = { offset, limit };
  if (keyword) params.keyword = keyword;
  const { data } = await http.get(restrictionsPath, { params, signal });
  if (
    data?.offset !== offset ||
    data.limit !== limit ||
    !Number.isSafeInteger(data.total) ||
    data.total < 0 ||
    !Array.isArray(data.items) ||
    data.items.length > limit ||
    data.items.some((row) => !isActiveRestriction(row))
  ) {
    throw new RequestError('暂时无法读取预约限制，请重试。');
  }
  return data;
}

// 按限制记录编号解除，并区分实际解除与已经到期的响应。
export async function releaseAdminRestriction(id, reason, signal) {
  const { data } = await http.post(
    restrictionsPath + '/' + id + '/release',
    { reason },
    { signal },
  );
  if (
    data?.id !== id ||
    !isBookingTimestamp(data.expires_at) ||
    (data.released_at !== null && !isBookingTimestamp(data.released_at))
  ) {
    throw new RequestError('暂时无法确认解除结果，请刷新后重试。');
  }
  return { releasedAt: data.released_at, expiresAt: data.expires_at };
}

// 管理员从账号列表读取目标顾客的当前统计和有效限制。
export async function getAdminUserBookingViolations(userId, signal) {
  const { data } = await http.get(usersPath + '/' + userId + '/restrictions', { signal });
  if (
    !Number.isSafeInteger(data?.booking_violation_count_in_window) ||
    data.booking_violation_count_in_window < 0 ||
    !Array.isArray(data.items) ||
    data.items.length > 1 ||
    data.items.some(
      (row) =>
        row?.user_id !== userId ||
        !Object.hasOwn(bookingRestrictionSources, row.source_type) ||
        !isBookingTimestamp(row.expires_at),
    )
  ) {
    throw new RequestError('暂时无法读取预约违规和限制，请重试。');
  }
  return data;
}

// 管理员按顾客编号重置计次，接口内部同时处理当前有效限制。
export async function resetAdminUserBookingViolations(userId, reason, signal) {
  const { data } = await http.post(
    usersPath + '/' + userId + '/booking-violations/reset',
    { reason },
    { signal },
  );
  return data;
}

// 在预约详情按本单编号读取资料和操作记录。
export async function getAdminBooking(id, signal) {
  const { data } = await http.get(bookingsPath + '/' + id, { signal });
  return readAdminBooking(data, id);
}

// 在预约详情输入顾客出示的六位签到码，保留前导零。
export async function checkInAdminBooking(id, code, signal) {
  const { data } = await http.post(
    bookingsPath + '/' + id + '/check-in',
    {
      check_in_code: code,
    },
    { signal },
  );
  return readAdminBooking(data, id);
}

// 已签到直接完成，漏签到补记时须提交门店内部备注。
export async function completeAdminBooking(id, completionNote, signal) {
  const body = completionNote ? { completion_note: completionNote } : undefined;
  const { data } = await http.post(bookingsPath + '/' + id + '/complete', body, { signal });
  return readAdminBooking(data, id);
}

// 顾客未到店且时段已结束时，提交无请求体的爽约标记。
export async function markAdminBookingNoShow(id, signal) {
  const { data } = await http.post(bookingsPath + '/' + id + '/no-show', undefined, { signal });
  return readAdminBooking(data, id);
}

// 核实误标后，提交实际结果和门店内部原因。
export async function correctAdminBookingNoShow(id, correctedStatus, reason, signal) {
  const { data } = await http.post(
    bookingsPath + '/' + id + '/no-show-correction',
    { corrected_status: correctedStatus, reason },
    { signal },
  );
  return readAdminBooking(data, id);
}

// 首次门店取消和补记已通知共用接口，补记的请求体省略原因。
export async function saveAdminBookingCancellation(id, payload, signal) {
  const { data } = await http.post(bookingsPath + '/' + id + '/cancel', payload, { signal });
  return readAdminBooking(data, id);
}
