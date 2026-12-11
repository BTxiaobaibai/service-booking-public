// 预约展示：共用状态、门店时间和待处理说明。
export const bookingStatusLabels = {
  confirmed: '已预约',
  in_service: '服务中',
  completed: '已完成',
  cancelled: '已取消',
  no_show: '已爽约',
  closed_unverified: '已关闭，结果未核实',
};

export const pendingBookingLabels = {
  all: '全部待处理',
  service_outcome: '待结单',
  customer_notification: '待告知',
};

export const bookingStatusTypes = {
  confirmed: 'primary',
  in_service: 'primary',
  completed: 'success',
  cancelled: 'info',
  no_show: 'danger',
  closed_unverified: 'info',
};

// 展示后端序列化的门店本地时间，跨日期时写明结束日。
export function bookingTimeRange(row) {
  const startDate = row.start_at.slice(0, 10);
  const endDate = row.end_at.slice(0, 10);
  const startTime = row.start_at.slice(11, 16);
  const endTime = row.end_at.slice(11, 16);
  const endLabel = endDate === startDate ? endTime : endDate + ' ' + endTime;
  return startTime + ' – ' + endLabel;
}

// 普通列表按状态和结束时间提示，待处理查询以内的成员资格由服务端决定。
export function bookingPendingLabel(row, now, fromPendingList = false) {
  if (row.status === 'cancelled' && row.customer_notification_status === 'pending') {
    return pendingBookingLabels.customer_notification;
  }
  if (
    (row.status === 'confirmed' || row.status === 'in_service') &&
    (fromPendingList || Date.parse(row.end_at) <= now)
  ) {
    return pendingBookingLabels.service_outcome;
  }
  return '';
}
