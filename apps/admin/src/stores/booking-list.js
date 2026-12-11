// 预约列表状态：在当前会话记住已应用的搜索、筛选条件和页码。
import { defineStore } from 'pinia';

// 建立一份独立筛选条件，普通列表首次用门店当天，待处理默认不限日期。
function initialFilters(date = '') {
  return { date, status: '', pendingAction: 'all', page: 1 };
}

export const useAdminBookingList = defineStore('admin-booking-list', {
  state: () => ({
    mode: 'all',
    searchVisible: true,
    search: null,
    pageSize: 10,
    storeDate: '',
    queries: { all: initialFilters(), pending: initialFilters() },
  }),
  actions: {
    // 第一次拿到门店当天时填入默认条件，后续刷新保留用户已选日期。
    setStoreDate(date) {
      if (!this.storeDate) this.queries.all.date = date;
      this.storeDate = date;
    },
    // 新搜索进入全部预约，清空日期和状态以及两个视图记录的页码。
    applySearch(search) {
      this.search = search;
      this.mode = 'all';
      this.queries = { all: initialFilters(), pending: initialFilters() };
    },
    // 清掉关键词时保留筛选，按新结果重新从第一页读。
    clearSearch() {
      this.search = null;
      this.resetPages();
    },
    // 重置下方筛选，不清除正在查询的关键词。
    resetFilters() {
      const date = this.mode === 'all' && !this.search ? this.storeDate : '';
      this.queries[this.mode] = initialFilters(date);
    },
    // 修改全局每页条数后，两个视图都采用新的一套页码。
    setPageSize(size) {
      this.pageSize = size;
      this.resetPages();
    },
    resetPages() {
      this.queries.all.page = 1;
      this.queries.pending.page = 1;
    },
  },
});
