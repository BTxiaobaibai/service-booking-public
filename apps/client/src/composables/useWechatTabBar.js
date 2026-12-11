// #ifdef MP-WEIXIN
import { onShow } from '@dcloudio/uni-app';
// #endif

// 微信自定义底栏的组件实例按页面挂载，页面返回前台后重新同步。
export function useWechatTabBar() {
  // #ifdef MP-WEIXIN
  onShow(() => {
    const page = getCurrentPages().at(-1);
    page?.getTabBar?.()?.syncSelection();
  });
  // #endif
}
