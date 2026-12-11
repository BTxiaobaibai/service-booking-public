// 后台分页读取：统一处理新请求覆盖旧请求、失败重试和卸载清理。
import { onBeforeUnmount, ref, shallowRef } from 'vue';

// 每个列表单独保管当前查询，切换目标时立即清除上一份数据。
export function useAdminPage() {
  const rows = shallowRef([]);
  const total = ref(0);
  const loading = ref(false);
  const error = ref('');
  let current;

  // 只有最新的查询能更新列表，旧查询和页面离开都取消传输。
  async function load(fetchPage) {
    current?.abort();
    const controller = new AbortController();
    current = controller;
    rows.value = [];
    error.value = '';
    loading.value = true;
    try {
      const data = await fetchPage(controller.signal);
      if (controller.signal.aborted) return;
      rows.value = data.items;
      total.value = data.total;
    } catch (failure) {
      if (controller.signal.aborted) return;
      total.value = 0;
      error.value = failure.message || '暂时无法加载，请重试。';
    } finally {
      if (current === controller) {
        loading.value = false;
        current = undefined;
      }
    }
  }

  onBeforeUnmount(() => current?.abort());
  return { rows, total, loading, error, load };
}
