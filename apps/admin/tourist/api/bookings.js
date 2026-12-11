// 预约、顾客限制及接单状态由当前样例实时计算，写入追加对应日志。
import { RequestError } from '../../src/api/response.js';
import { demoCheckInCode, demoData, day, minute, storeTime } from '../fixtures/data.js';
import { byId, logAction, matchesText, nextId, withinPage } from './data-utils.js';

function pendingAction(row, now) {
  if (row.status === 'cancelled' && row.customer_notification_status === 'pending') {
    return 'customer_notification';
  }
  if (['confirmed', 'in_service'].includes(row.status) && Date.parse(row.end_at) <= now) {
    return 'service_outcome';
  }
  return '';
}

export function listBookings(params) {
  const now = Date.now();
  const filterPending = params.pending_action;
  const rows = demoData.bookings.filter((row) => {
    if (params.date && row.start_at.slice(0, 10) !== params.date) return false;
    if (params.status && row.status !== params.status) return false;
    if (params.booking_id && row.id !== params.booking_id) return false;
    if (filterPending) {
      const pending = pendingAction(row, now);
      if (filterPending === 'all' ? !pending : pending !== filterPending) return false;
    }
    if (!params.keyword) return true;
    const user = demoData.users.find((item) => item.id === row.user_id);
    return [row.id, row.service_name_snapshot, row.booking_phone_snapshot, user?.display_name].some(
      (value) => matchesText(value, params.keyword),
    );
  });
  return withinPage(
    rows.sort((a, b) => a.start_at.localeCompare(b.start_at) || a.id - b.id),
    params,
  );
}

export function getBooking(id) {
  return byId(demoData.bookings, id, '预约');
}

function activeRestriction(row, now) {
  return !row.released_at && Date.parse(row.expires_at) > now;
}

function recordViolation(userId, source, now) {
  const count = violationCount(userId, now);
  if (
    count < demoData.store.booking_violation_count_threshold ||
    demoData.restrictions.some((row) => row.user_id === userId && activeRestriction(row, now))
  )
    return;
  demoData.restrictions.push({
    id: nextId('restrictions'),
    user_id: userId,
    source_type: source,
    starts_at: storeTime(now),
    expires_at: storeTime(now + demoData.store.booking_restriction_days * day),
    released_at: null,
    release_reason: null,
  });
}

function violationCount(userId, now) {
  const since = Math.max(
    now - demoData.store.booking_violation_window_days * day,
    demoData.violationResets[userId] ?? 0,
  );
  return demoData.bookings.filter((row) => {
    if (row.user_id !== userId) return false;
    if (row.status === 'no_show') {
      return (
        Date.parse(
          row.status_history.findLast((item) => item.event_type === 'no_show_marked')?.occurred_at,
        ) >= since
      );
    }
    return row.cancellation_kind === 'late' && Date.parse(row.end_at) >= since;
  }).length;
}

function reportBooking(row, event_type, action, now, details = {}) {
  row.status_history.push({ event_type, occurred_at: storeTime(now), ...details });
  logAction('booking', action, row.user_id);
  return row;
}

export function changeBooking(id, action, body) {
  const row = getBooking(id);
  const now = Date.now();
  const started = Date.parse(row.start_at) <= now;
  const ended = Date.parse(row.end_at) <= now;
  const rejectState = () => {
    throw new RequestError('这笔演示预约当前无法执行该操作，请核对预约状态。', 409, 500012);
  };
  if (action === 'check-in') {
    if (row.status !== 'confirmed' || ended) rejectState();
    if (body.check_in_code !== demoCheckInCode) {
      throw new RequestError('签到码不正确。演示签到码为 048206。', 422, 500017);
    }
    row.status = 'in_service';
    return reportBooking(row, 'checked_in', 'booking_checked_in', now);
  }
  if (action === 'complete') {
    const completionNote = body.completion_note?.trim();
    if (
      !started ||
      (row.status !== 'in_service' && !(row.status === 'confirmed' && completionNote))
    ) {
      rejectState();
    }
    row.status = 'completed';
    row.completion_note = completionNote || null;
    return reportBooking(row, 'completed', 'booking_completed', now);
  }
  if (action === 'cancel') {
    if (
      row.status === 'cancelled' &&
      row.customer_notification_status === 'pending' &&
      body.customer_notification_status === 'notified' &&
      !body.cancellation_reason
    ) {
      row.customer_notification_status = 'notified';
      return reportBooking(row, 'customer_notified', 'booking_customer_notified', now);
    }
    if (row.status !== 'confirmed' || started) rejectState();
    row.status = 'cancelled';
    row.cancellation_kind = 'store';
    row.cancellation_reason = body.cancellation_reason;
    row.customer_notification_status = body.customer_notification_status;
    return reportBooking(row, 'store_cancelled', 'booking_store_cancelled', now);
  }
  if (action === 'no-show') {
    if (row.status !== 'confirmed' || !ended) rejectState();
    row.status = 'no_show';
    reportBooking(row, 'no_show_marked', 'booking_no_show_marked', now);
    recordViolation(row.user_id, 'no_show', now);
    return row;
  }
  if (row.status !== 'no_show' || !['completed', 'cancelled'].includes(body.corrected_status))
    rejectState();
  row.status = body.corrected_status;
  if (violationCount(row.user_id, now) < demoData.store.booking_violation_count_threshold) {
    for (const restriction of demoData.restrictions) {
      if (
        restriction.user_id === row.user_id &&
        restriction.source_type === 'no_show' &&
        activeRestriction(restriction, now)
      ) {
        restriction.released_at = storeTime(now);
        restriction.release_reason = body.reason;
      }
    }
  }
  return reportBooking(row, 'no_show_corrected', 'booking_no_show_corrected', now, {
    corrected_status: body.corrected_status,
    correction_reason: body.reason,
  });
}

export function listRestrictions(params) {
  const now = Date.now();
  const rows = demoData.restrictions
    .filter((row) => activeRestriction(row, now))
    .map((row) => {
      const user = byId(demoData.users, row.user_id, '顾客');
      return {
        ...row,
        display_name: user.display_name,
        booking_phone_masked: user.booking_phone_masked,
      };
    });
  return withinPage(
    rows.filter(
      (row) =>
        !params.keyword ||
        [row.user_id, row.display_name].some((value) => matchesText(value, params.keyword)),
    ),
    params,
  );
}

export function releaseRestriction(id, reason) {
  const row = byId(demoData.restrictions, id, '预约限制');
  if (activeRestriction(row, Date.now())) {
    row.released_at = storeTime();
    row.release_reason = reason;
    logAction('booking', 'booking_restriction_released', row.user_id);
  }
  return row;
}

export function getViolations(userId) {
  byId(demoData.users, userId, '顾客');
  const now = Date.now();
  const items = demoData.restrictions.filter(
    (row) => row.user_id === userId && activeRestriction(row, now),
  );
  return {
    booking_violation_count_in_window: violationCount(userId, now),
    items: items.slice(0, 1),
  };
}

export function resetViolations(userId, reason) {
  byId(demoData.users, userId, '顾客');
  const now = Date.now();
  demoData.violationResets[userId] = now;
  for (const row of demoData.restrictions) {
    if (row.user_id === userId && activeRestriction(row, now)) {
      row.released_at = storeTime(now);
      row.release_reason = reason;
    }
  }
  logAction('booking', 'booking_violations_reset', userId);
  return getViolations(userId);
}

export function bookingHistory(userId, params) {
  byId(demoData.users, userId, '顾客');
  const rows = demoData.bookings.filter((row) => {
    if (row.user_id !== userId) return false;
    if (!params.result) return true;
    if (params.result === 'normal_cancel') return row.cancellation_kind === 'normal';
    if (params.result === 'late_cancel') return row.cancellation_kind === 'late';
    return row.status === params.result;
  });
  return withinPage(
    rows.sort((a, b) => b.start_at.localeCompare(a.start_at)),
    params,
  );
}

export function restrictionHistory(userId, params) {
  byId(demoData.users, userId, '顾客');
  const rows = demoData.restrictions.filter((row) => row.user_id === userId);
  return withinPage(
    rows.sort((a, b) => b.starts_at.localeCompare(a.starts_at)),
    params,
  );
}

export function onlineBookingState(now = Date.now()) {
  const active = demoData.closures.some(
    (row) => !row.revoked_at && Date.parse(row.start_at) <= now && Date.parse(row.end_at) > now,
  );
  if (active) return 'paused';
  const time = storeTime(now).slice(11, 16);
  const { open_time, close_time } = demoData.store;
  return time >= open_time.slice(0, 5) && time < close_time.slice(0, 5)
    ? 'open'
    : 'outside_business_hours';
}

export function readWorkbench() {
  const now = Date.now();
  const date = storeTime(now).slice(0, 10);
  const today = demoData.bookings.filter((row) => row.start_at.slice(0, 10) === date);
  return {
    date,
    online_booking_state: onlineBookingState(now),
    pending_action_count: demoData.bookings.filter((row) => pendingAction(row, now)).length,
    confirmed_count: today.filter((row) => row.status === 'confirmed').length,
    in_service_count: today.filter((row) => row.status === 'in_service').length,
    completed_count: today.filter((row) => row.status === 'completed').length,
    cancelled_count: today.filter((row) => row.status === 'cancelled').length,
    no_show_count: today.filter((row) => row.status === 'no_show').length,
    closed_unverified_count: today.filter((row) => row.status === 'closed_unverified').length,
    booking_closures: demoData.closures.filter(
      (row) => !row.revoked_at && Date.parse(row.end_at) > now,
    ),
  };
}

export function createClosure(body) {
  const now = Date.now();
  const existing = demoData.closures.find(
    (row) => body.request_id && row.request_id === body.request_id,
  );
  if (existing) return existing;
  const start_at = body.start_at || storeTime(now);
  let end_at = body.end_at;
  if (body.closure_mode === 'duration') end_at = storeTime(now + body.duration_minutes * minute);
  if (body.closure_mode === 'today') end_at = storeTime(now).slice(0, 10) + 'T23:59:59+08:00';
  if (!Number.isFinite(Date.parse(start_at)) || !(Date.parse(end_at) > Date.parse(start_at))) {
    throw new RequestError('请选择有效的暂停接单时间。', 422);
  }
  const row = {
    id: nextId('closures'),
    closure_mode: body.closure_mode,
    request_id: body.request_id,
    start_at,
    end_at,
    revoked_at: null,
  };
  demoData.closures.push(row);
  logAction('booking', 'booking_closure_created', row.id);
  return row;
}

export function revokeClosure(id) {
  const row = byId(demoData.closures, id, '暂停记录');
  if (!row.revoked_at && Date.parse(row.end_at) > Date.now()) {
    row.revoked_at = storeTime();
    logAction('booking', 'booking_closure_revoked', id);
  }
  return row;
}
