// 后台页签：记录已访问的业务页面，工作台始终可用。
import { defineStore } from 'pinia';
import { ref } from 'vue';
import { bookingArchiveLocation } from '../utils/customer-archive-route.js';

export const useAdminTabs = defineStore('admin-tabs', () => {
  const workbench = { name: 'workbench', title: '工作台', location: { name: 'workbench' } };
  const tabs = ref([workbench]);

  // 每个页面类型只占一个页签，打开另一笔预约时更新详情页签的编号。
  function open(route) {
    if (!route.meta.navigation && !route.meta.parentTab && !route.meta.pageTab) return;
    const location = { name: route.name, params: route.params };
    if (['customer-list', 'customer-detail', 'booking-detail'].includes(route.name)) {
      location.query = route.query;
    }
    const tab = tabs.value.find((item) => item.name === route.name);
    if (tab) {
      tab.location = location;
    } else {
      tabs.value.push({
        name: route.name,
        title: route.meta.title,
        location,
        parentTab: route.meta.parentTab,
      });
    }
  }

  // 详情关闭后回所属列表，其他页面回左侧相邻页签。
  function close(name) {
    const index = tabs.value.findIndex((tab) => tab.name === name);
    if (index <= 0) return workbench.location;
    const [closed] = tabs.value.splice(index, 1);
    if (name === 'booking-detail') {
      const archive = bookingArchiveLocation(closed.location.query || {});
      if (archive) return archive;
    }
    if (name === 'customer-detail') {
      const customerList = tabs.value.find((tab) => tab.name === 'customer-list');
      if (customerList) return customerList.location;
    }
    return closed.parentTab ? { name: closed.parentTab } : tabs.value[index - 1].location;
  }

  // 会话结束后清空上一位用户打开的页面。
  function reset() {
    tabs.value = [workbench];
  }

  return { tabs, open, close, reset };
});
