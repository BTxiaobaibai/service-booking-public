// 页面查询逻辑：复用加载、错误与旧响应保护，由页面明确选择是否启用缓存。
import { computed, onScopeDispose, ref, shallowRef } from 'vue';
import { isCurrentPageQuery, readPageQuery } from './page-query-cache.js';

// loader 返回已校验的业务体。按键复用时可限制有效期，也可明确保留刷新失败前的公开数据。
export function usePageQuery(
  loader,
  { cacheKey, getExpiresAt, retainOnRefreshError = false } = {},
) {
  const data = shallowRef(null);
  const isLoading = ref(false);
  const error = shallowRef(null);
  const errorMessage = computed(() => error.value?.message || '');
  let queryVersion = 0;
  let activeLoad = null;

  // 数据只写回当前轮次。同键更新保留快照，切换键时展示新键自己的快照。
  async function runQuery(force) {
    const key = cacheKey?.();
    if (key === undefined && isLoading.value) return;

    const entry =
      key === undefined
        ? null
        : readPageQuery(key, loader, { force, getExpiresAt, retainOnRefreshError });
    const pending = entry?.pending;
    if (pending && pending === activeLoad?.pending) return activeLoad.completion;

    const version = ++queryVersion;
    activeLoad = null;
    error.value = entry?.refreshError ?? null;
    data.value = entry?.data ?? null;
    isLoading.value = !entry || Boolean(pending);
    if (!isLoading.value) return;

    const completion = finishQuery(version, key, entry, pending);
    if (entry) activeLoad = { pending, completion };
    return completion;
  }

  // 等待正在执行的请求，忽略已离开页面或被显式失效的结果。
  async function finishQuery(version, key, entry, pending) {
    try {
      const result = entry ? await pending : (await loader()).data;
      if (version === queryVersion) {
        data.value = !entry || isCurrentPageQuery(key, entry) ? result : null;
        error.value = null;
      }
    } catch (failure) {
      if (version === queryVersion) {
        if (!entry || isCurrentPageQuery(key, entry)) {
          data.value = entry?.data ?? null;
          error.value = failure instanceof Error ? failure : new Error('加载失败，请稍后重试。');
        } else {
          data.value = null;
          error.value = null;
        }
      }
    } finally {
      if (version === queryVersion) {
        isLoading.value = false;
        activeLoad = null;
      }
    }
  }

  // 页面显示或条件变化时加载，缓存有效时直接使用。
  function load() {
    return runQuery(false);
  }

  // 下拉或重试跳过有效期，同一键仍合并已经在执行的请求。
  function reload() {
    return runQuery(true);
  }

  // 页面隐藏或销毁时失效本轮视图更新，允许共用的请求继续填充内存缓存。
  function cancel() {
    queryVersion += 1;
    isLoading.value = false;
    activeLoad = null;
  }

  onScopeDispose(cancel);
  return { data, isLoading, error, errorMessage, load, reload, cancel };
}
