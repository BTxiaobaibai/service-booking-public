// 微信自定义底栏由平台挂载，入口与图标对应 pages.json 的三个 Tab。
const items = [
  { page: '/pages/index/index', label: '首页', icon: 'home' },
  { page: '/pages/services/index', label: '服务项目', icon: 'services' },
  { page: '/pages/profile/index', label: '我的', icon: 'profile' },
];

Component({
  data: { items, selectedIndex: -1, staffSheetOpen: false },
  lifetimes: {
    attached() {
      this.syncSelection();
    },
  },
  methods: {
    // 使用实际路由，以便首页「查看全部」和从详情返回也能选中正确入口。
    syncSelection() {
      const pages = getCurrentPages();
      const page = pages[pages.length - 1];
      if (!page) return;
      const selectedIndex = items.findIndex((item) => item.page === '/' + page.route);
      if (selectedIndex !== this.data.selectedIndex) this.setData({ selectedIndex });
    },
    switchTab(event) {
      const { index } = event.currentTarget.dataset;
      const item = items[index];
      if (!item || Number(index) === this.data.selectedIndex) return;
      wx.switchTab({
        url: item.page,
        fail: () => wx.showToast({ title: '暂时无法切换页面', icon: 'none' }),
      });
    },
  },
});
