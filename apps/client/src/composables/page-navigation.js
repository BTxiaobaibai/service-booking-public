// 普通详情入口共享同一次页面跳转状态，防止连点把两份页面压栈。
let navigating = false;

// 发起页面跳转，平台回报成功或失败后允许下一次点击。
export function navigateToPage(url, failureMessage) {
  if (navigating) return;
  navigating = true;

  // 保留各入口原有的失败文案。
  const showFailure = () => uni.showToast({ title: failureMessage, icon: 'none', duration: 1500 });

  try {
    uni.navigateTo({
      url,
      fail: showFailure,
      complete() {
        navigating = false;
      },
    });
  } catch {
    navigating = false;
    showFailure();
  }
}
