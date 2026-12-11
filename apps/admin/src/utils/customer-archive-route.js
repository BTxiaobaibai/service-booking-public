// 顾客档案路由：在使用通用预约详情时保留原顾客和列表位置。
export const archiveResults = ['completed', 'normal_cancel', 'late_cancel', 'no_show'];

// 对手输地址和浏览器返回统一取合法的正整数。
export function positiveRouteNumber(value, fallback = 0) {
  if (typeof value !== 'string' || !/^\d+$/.test(value)) return fallback;
  const number = Number(value);
  return number > 0 && number <= 2147483647 ? number : fallback;
}

// 只保留档案列表的查询词及页码。
export function archiveListQuery(query) {
  const list = {};
  if (typeof query.keyword === 'string' && query.keyword.trim()) {
    list.keyword = query.keyword.trim().slice(0, 50);
  }
  if (positiveRouteNumber(query.listPage) > 1) list.listPage = query.listPage;
  return list;
}

// 从预约详情地址恢复顾客档案；固定用内部命名路由，不接受外部跳转地址。
export function bookingArchiveLocation(query) {
  const userId = positiveRouteNumber(query.customerId);
  if (!userId) return null;
  const archive = archiveListQuery(query);
  if (archiveResults.includes(query.result)) archive.result = query.result;
  if (positiveRouteNumber(query.historyPage) > 1) archive.historyPage = query.historyPage;
  return { name: 'customer-detail', params: { userId }, query: archive };
}
