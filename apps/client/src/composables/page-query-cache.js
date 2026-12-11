// 页面查询缓存：按查询键保存公开结果和当前请求，仅在应用内存中复用。
const cache = new Map();
const freshForMs = 60_000;

// 返回有效数据或同键请求。过期或强制更新期间保留上次成功的数据。
export function readPageQuery(key, loader, { force, getExpiresAt, retainOnRefreshError }) {
  let entry = cache.get(key);
  if (entry?.pending || (!force && entry?.freshUntil > Date.now())) return entry;

  entry ??= { data: null, freshUntil: 0, pending: null, refreshError: null };
  cache.set(key, entry);
  entry.pending = fetchPageQuery(entry, loader, { getExpiresAt, retainOnRefreshError }).finally(
    () => {
      entry.pending = null;
    },
  );
  return entry;
}

// 以完整请求成功时间起算有效期，同时受业务数据自身到期时间限制。
async function fetchPageQuery(entry, loader, { getExpiresAt, retainOnRefreshError }) {
  try {
    const { data } = await loader();
    entry.freshUntil = Math.min(Date.now() + freshForMs, getExpiresAt?.(data) ?? Infinity);
    entry.data = data;
    entry.refreshError = null;
    return data;
  } catch (error) {
    // 保留下来的内容可供展示，但后续读取仍须重新验证。
    if (!retainOnRefreshError) entry.data = null;
    entry.freshUntil = 0;
    entry.refreshError =
      entry.data === null
        ? null
        : error instanceof Error
          ? error
          : new Error('加载失败，请稍后重试。');
    throw error;
  }
}

// 完成的请求只属于发起时的条目。删除后即使旧请求到达也不能被再次复用。
export function isCurrentPageQuery(key, entry) {
  return cache.get(key) === entry;
}

// 资源确认变更时丢弃对应条目以及它正在进行的请求结果。
export function invalidatePageQuery(key) {
  cache.delete(key);
}
