// 项目列表状态：保留已应用的筛选和页码，切换账号时清空。
import { defineStore } from 'pinia';

export const useServiceList = defineStore('service-list', {
  state: () => ({ businessType: '', categoryId: null, page: 1, pageSize: 10 }),
  actions: {
    applyFilters(businessType, categoryId) {
      this.businessType = businessType;
      this.categoryId = categoryId || null;
      this.page = 1;
    },
  },
});
