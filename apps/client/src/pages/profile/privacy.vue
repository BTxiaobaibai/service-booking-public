<!-- 账号与隐私入口：提供个人资料、协议、隐私政策和账号注销导航。 -->
<script setup>
// #ifdef MP-WEIXIN
import { onShow } from '@dcloudio/uni-app';
import { useWechatSession } from '../../stores/wechat-session.js';
import { openWechatPrivacyContract } from '../../utils/wechat-privacy.js';

const session = useWechatSession();

// 菜单只打开微信后台的正文，平台调用失败时给出轻提示。
async function viewPrivacyPolicy() {
  if (!(await openWechatPrivacyContract())) {
    uni.showToast({ title: '暂时无法打开隐私政策，请重试', icon: 'none' });
  }
}

// 从外部进入账号与隐私时补读已保存会话，游客仍可查看公开说明。
onShow(() => {
  if (!session.user) void session.refresh();
});
// #endif

defineOptions({ name: 'ProfilePrivacy' });
</script>

<template>
  <view class="page-shell privacy">
    <view class="privacy__menu">
      <!-- #ifdef MP-WEIXIN -->
      <navigator
        v-if="session.user"
        class="privacy__row"
        url="/pages/profile/settings"
        hover-class="privacy__row--hover"
        :hover-start-time="20"
        :hover-stay-time="70"
      >
        <text>个人资料</text><text class="privacy__chevron" aria-hidden="true">›</text>
      </navigator>
      <!-- #endif -->
      <navigator
        class="privacy__row"
        url="/pages/legal/index?kind=agreement"
        hover-class="privacy__row--hover"
        :hover-start-time="20"
        :hover-stay-time="70"
      >
        <text>用户协议</text><text class="privacy__chevron" aria-hidden="true">›</text>
      </navigator>
      <!-- #ifdef MP-WEIXIN -->
      <view
        class="privacy__row"
        hover-class="privacy__row--hover"
        :hover-start-time="20"
        :hover-stay-time="70"
        role="button"
        @tap="viewPrivacyPolicy"
      >
        <text>隐私政策</text><text class="privacy__chevron" aria-hidden="true">›</text>
      </view>
      <!-- #endif -->
      <!-- #ifndef MP-WEIXIN -->
      <navigator
        class="privacy__row"
        url="/pages/legal/index?kind=privacy"
        hover-class="privacy__row--hover"
        :hover-start-time="20"
        :hover-stay-time="70"
      >
        <text>隐私政策</text><text class="privacy__chevron" aria-hidden="true">›</text>
      </navigator>
      <!-- #endif -->
    </view>

    <navigator
      class="privacy__row privacy__row--danger"
      url="/pages/profile/account-closure"
      hover-class="privacy__row--hover"
      :hover-start-time="20"
      :hover-stay-time="70"
    >
      <text>注销账号</text><text class="privacy__chevron" aria-hidden="true">›</text>
    </navigator>
  </view>
</template>

<style scoped>
.privacy {
  min-height: calc(100vh - var(--window-top, 0px));
  background: var(--brand-catalog-bg);
}

.privacy__menu {
  overflow: hidden;
  border-radius: var(--radius-card);
  background: #fffefa;
}

.privacy__row {
  display: flex;
  min-height: 46px;
  align-items: center;
  justify-content: space-between;
  gap: 20rpx;
  padding: 16rpx 28rpx;
  color: #171d1e;
}

.privacy__row + .privacy__row {
  border-top: 1px solid var(--brand-line);
}

.privacy__row--danger {
  margin-top: 24rpx;
  overflow: hidden;
  border-radius: var(--radius-card);
  background: #fffefa;
  color: #a03630;
}

.privacy__row--hover {
  background: var(--brand-soft);
}

.privacy__chevron {
  color: var(--brand-muted);
  font-size: var(--font-size-section-title);
  line-height: 1;
}
</style>
