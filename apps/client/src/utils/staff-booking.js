// 门店预约界面：判定运营角色、整理状态与同一开始时间的预约。
const states = {
  confirmed: '已预约',
  in_service: '服务中',
  completed: '已完成',
  cancelled: '已取消',
  no_show: '已爽约',
  closed_unverified: '已关闭',
};
const bookingStates = {
  open: '正常接单',
  paused: '暂停接单中',
  outside_business_hours: '非营业时段',
};

// 只决定界面是否展示运营入口，接口仍按当前账号校验。
export function isBookingStaff(user) {
  return user?.role === 'admin' || user?.role === 'operator';
}

// 工作台和我的页面使用同一套接单状态文案。
export function bookingStateLabel(state) {
  return bookingStates[state] || '接单状态暂不可用';
}

// 保留真实预约状态，待告知只作为门店取消后的提示。
export function staffBookingStatus(row) {
  return row.customer_notification_status === 'pending'
    ? '待告知'
    : states[row.status] || '状态未知';
}

// 服务中与仍可到店的预约靠前，其他记录保留在当天列表。
function bookingPriority(row, now) {
  if (row.status === 'in_service') return 0;
  if (row.status === 'confirmed' && Date.parse(row.end_at) > now) return 1;
  return 2;
}

// 按接口返回的门店日期与开始时间聚合，每笔仍保留独立结束时间及详情入口。
export function groupStaffBookings(rows, now = Date.now()) {
  const groups = new Map();
  for (const row of rows) {
    const key = row.start_at.slice(0, 16);
    if (!groups.has(key))
      groups.set(key, { key, date: key.slice(0, 10), time: key.slice(11), rows: [] });
    groups.get(key).rows.push(row);
  }
  const sorted = [...groups.values()];
  for (const group of sorted) {
    group.rows.sort((a, b) => bookingPriority(a, now) - bookingPriority(b, now) || a.id - b.id);
  }
  return sorted.sort(
    (a, b) =>
      bookingPriority(a.rows[0], now) - bookingPriority(b.rows[0], now) ||
      a.key.localeCompare(b.key),
  );
}
