<!-- 小程序根组件：载入品牌主题与全局布局，业务页面由pages.json管理。 -->
<script>
import { startStartupTiming } from './utils/startup-timing.js';
// #ifdef MP-WEIXIN
import { ref, watch } from 'vue';
import { useWechatSession } from './stores/wechat-session.js';
// #endif

export default {
  // #ifdef MP-WEIXIN
  setup() {
    const session = useWechatSession();
    const foreground = ref(false);
    let promptOpen = false;

    // 所有页面共用一个失效提示；用户确认后在当前页重新核验本人。
    async function showReauthPrompt() {
      if (
        !foreground.value ||
        promptOpen ||
        session.accountConfirmOpen ||
        !session.needsReauth ||
        session.busy
      )
        return;
      promptOpen = true;
      session.dismissReauth();
      try {
        const result = await uni.showModal({
          title: '登录已失效',
          content: '请重新登录，继续使用预约和个人服务。',
          confirmText: '重新登录',
          cancelText: '稍后',
        });
        if (result.confirm && foreground.value && !(await session.continueSignIn())) {
          session.dismissReauth();
          if (foreground.value) {
            uni.showToast({ title: session.message || '微信登录未完成，请重试。', icon: 'none' });
          }
        }
      } catch {
        // 系统弹框不可用时，仍可从当前资料页或「我的」主动登录。
      } finally {
        promptOpen = false;
      }
    }

    watch(
      [foreground, () => session.needsReauth, () => session.busy, () => session.accountConfirmOpen],
      showReauthPrompt,
    );

    // 应用回前台时在后台尝试恢复会话，已有快捷登录弹框优先等待用户处理。
    function setReauthForeground(visible) {
      foreground.value = visible;
      if (visible && !promptOpen) void session.restoreOnOpen();
    }

    return { setReauthForeground };
  },
  onShow() {
    this.setReauthForeground(true);
  },
  onHide() {
    this.setReauthForeground(false);
  },
  // #endif
  onLaunch() {
    if (import.meta.env?.DEV && typeof wx !== 'undefined') startStartupTiming(wx);
  },
};
</script>

<style>
@import './styles/theme.css';
@import './styles/common.css';
</style>
