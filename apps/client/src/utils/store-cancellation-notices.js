// 本机取消提醒记录：按账号保存已查看的预约编号，并在有效期后清理。
const retentionMs = 7 * 24 * 60 * 60 * 1000;
const storagePrefix = 'store-cancellation-notices:';
const pendingWrites = new Map();

// 读取有效记录，合并本次运行中尚未写入成功的本地记录。
function readRecords(userId) {
  const key = storagePrefix + userId;
  const now = Date.now();
  let stored;
  try {
    stored = uni.getStorageSync(key);
  } catch {
    stored = null;
  }
  const entries = Array.isArray(stored) ? stored : [];
  const valid = (entry) =>
    Number.isSafeInteger(entry?.bookingId) &&
    entry.bookingId > 0 &&
    Number.isSafeInteger(entry.expiresAt) &&
    entry.expiresAt > now;
  const result = new Map();
  for (const entry of [...entries, ...(pendingWrites.get(userId) || [])]) {
    if (valid(entry)) result.set(entry.bookingId, entry);
  }
  if (entries.some((entry) => !valid(entry)) || pendingWrites.has(userId)) {
    writeRecords(userId, [...result.values()]);
  }
  return result;
}

// 本地暂时不可写时，仍在本次运行中记住用户已知悉的记录。
function writeRecords(userId, records) {
  try {
    if (records.length) uni.setStorageSync(storagePrefix + userId, records);
    else uni.removeStorageSync(storagePrefix + userId);
    pendingWrites.delete(userId);
  } catch {
    pendingWrites.set(userId, records);
  }
}

// 列表回到前台时读取详情或「知道了」已保存的编号。
export function readSeenStoreCancellations(userId) {
  return new Set(readRecords(userId).keys());
}

// 只保存本次新确认的编号，重复点开详情时沿用原有效期。
export function rememberStoreCancellations(userId, bookingIds) {
  const records = readRecords(userId);
  const expiresAt = Date.now() + retentionMs;
  let changed = false;
  for (const bookingId of bookingIds) {
    if (!records.has(bookingId)) {
      records.set(bookingId, { bookingId, expiresAt });
      changed = true;
    }
  }
  if (changed) writeRecords(userId, [...records.values()]);
  return new Set(records.keys());
}

// 注销成功后清理本机该账号的取消提醒记录。
export function forgetStoreCancellationNotices(userId) {
  try {
    uni.removeStorageSync(storagePrefix + userId);
  } catch {
    // 本机清理失败时清空运行态副本，注销账号编号不会转给新账号。
  }
  pendingWrites.delete(userId);
}
