// 模拟操作共用的查询、分页、图片关联和日志动作。
import { RequestError } from '../../src/api/response.js';
import { demoData, storeTime } from '../fixtures/data.js';

export function withinPage(rows, params) {
  const offset = params.offset ?? 0;
  const limit = params.limit ?? 20;
  return { items: rows.slice(offset, offset + limit), total: rows.length, offset, limit };
}

export function byId(rows, id, label) {
  const row = rows.find((item) => item.id === id);
  if (!row) throw new RequestError(label + '在当前演示数据中不存在。', 404);
  return row;
}

// 每张样例表独立递增编号，删除记录后不重新使用旧编号。
export function nextId(key) {
  const id = demoData.nextIds[key];
  demoData.nextIds[key] += 1;
  return id;
}

export function logAction(category, action, target_id, result = 'success') {
  demoData.logs.unshift({
    occurred_at: storeTime(),
    category,
    action,
    actor_user_id: demoData.account.id,
    target_id,
    result,
  });
}

export function photoFor(binding, order = 0) {
  if (!binding) return null;
  const stored = demoData.photos.find((photo) => photo.media_id === binding.media_id);
  if (!stored) throw new RequestError('这张演示图片已失效，请重新选择。', 422);
  return { ...stored, ...binding, group_sort_order: order };
}

export function matchesText(value, keyword) {
  return String(value ?? '')
    .toLowerCase()
    .includes(String(keyword).trim().toLowerCase());
}
