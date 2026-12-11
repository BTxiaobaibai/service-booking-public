<!-- 我的页面：展示微信会话、本人的基础资料与无需登录的公开入口。 -->
<script setup>
import { computed, ref, shallowRef, watch } from 'vue';
import { onHide, onShow } from '@dcloudio/uni-app';
import { getStaffWorkbench } from '../../api/staff-bookings.js';
import BookingCheckInSheet from '../../components/business/BookingCheckInSheet.vue';
import AppButton from '../../components/common/AppButton.vue';
import ProfileAvatar from '../../components/business/ProfileAvatar.vue';
import StaffWorkbenchCard from '../../components/business/StaffWorkbenchCard.vue';
import { navigateToPage } from '../../composables/page-navigation.js';
import { useStaffCheckIn } from '../../composables/useStaffCheckIn.js';
import { useWechatTabBar } from '../../composables/useWechatTabBar.js';
import { useWechatSession } from '../../stores/wechat-session.js';
import { isBookingStaff } from '../../utils/staff-booking.js';

const session = useWechatSession();

// 只有已经核验的账号能通过顶部资料栏进入编辑页。
function openProfile() {
  if (!session.user) return;
  navigateToPage('/pages/profile/settings', '暂时无法打开个人资料');
}

useWechatTabBar();

const pageVisible = ref(false);
const staffId = computed(() => (isBookingStaff(session.user) ? session.user.id : null));
const workbench = shallowRef(null);
const checkInSheet = ref(null);
const checkIn = useStaffCheckIn(loadWorkbench);
let summaryGeneration = 0;
let nextStaffUrl = '';

// 进入「我的」时读取最新本人资料，和应用恢复并行时由会话层合并。
onShow(() => {
  // #ifdef MP-WEIXIN
  void session.refresh();
  // #endif
  pageVisible.value = true;
});

// 页面隐藏后丢弃在途显示结果，并关闭仍在本页的签到弹层。
onHide(() => {
  pageVisible.value = false;
  checkIn.close();
  nextStaffUrl = '';
});

// 运营账号和页面可见性变化时按需读取概览。
watch([staffId, pageVisible], ([id, visible], [oldId]) => {
  summaryGeneration++;
  if (id !== oldId) workbench.value = null;
  if (id && visible) void loadWorkbench();
});

// 原生自定义Tab栏独立于页面层级，签到卡退场后才重新显示。
watch(
  () => checkIn.state.open,
  (open) => {
    // #ifdef MP-WEIXIN
    getCurrentPages().at(-1)?.getTabBar?.()?.setData({ staffSheetOpen: open });
    // #endif
    // #ifndef MP-WEIXIN
    if (open) uni.hideTabBar?.({ animation: false });
    else uni.showTabBar?.({ animation: false });
    // #endif
  },
  { flush: 'sync' },
);

// 读门店概览时再次通过后端权限检查，切换账号后旧响应不再应用。
async function loadWorkbench() {
  if (!staffId.value || !pageVisible.value) return;
  const version = ++summaryGeneration;
  try {
    const data = await session.runProtectedRequest(getStaffWorkbench);
    if (version === summaryGeneration) workbench.value = data;
  } catch (error) {
    if (version !== summaryGeneration) return;
    workbench.value = null;
    if (error?.code === 200006) void session.refresh();
  }
}

// 运营导航只从已核验角色发起，限制连续点击产生重复页面。
function openStaffPage(url = '/pages/staff/workbench') {
  if (!staffId.value) return;
  navigateToPage(url, '暂时无法打开运营工作台');
}

// 先完成弹层退场，再跳到预约列表或刚签到的那一笔。
function viewStaffAppointments(detail) {
  nextStaffUrl = detail ? '/pages/staff/booking?id=' + detail.id : '/pages/staff/workbench';
  checkInSheet.value?.dismiss();
}

// 关闭后恢复底部导航，保留后续按钮选择的跳转目标。
function closeStaffCheckIn() {
  const url = nextStaffUrl;
  nextStaffUrl = '';
  checkIn.close();
  if (url) openStaffPage(url);
}

// #ifdef MP-WEIXIN
// 退出确认期间让应用级登录提示等待，确认后调用账号级退出接口。
async function confirmLogout() {
  if (session.busy || session.accountConfirmOpen) return;
  session.accountConfirmOpen = true;
  try {
    const result = await uni.showModal({
      title: '退出登录？',
      content: '退出后，此账号在所有设备上的登录会失效。',
      confirmText: '退出',
    });
    if (result.confirm && pageVisible.value) {
      session.dismissReauth();
      await session.logout();
    }
  } catch {
    // 平台未完成确认时保留当前会话。
  } finally {
    session.accountConfirmOpen = false;
  }
}
// #endif
</script>

<template>
  <view class="page-shell profile">
    <view class="profile__account">
      <button
        class="profile__identity"
        :class="{ 'profile__identity--guest': !session.user }"
        :disabled="!session.user"
        :hover-class="session.user ? 'profile__menu-item--hover' : 'none'"
        @tap.stop="openProfile"
      >
        <view class="profile__avatar">
          <ProfileAvatar :avatar="session.user?.avatar" />
        </view>
        <view class="profile__copy">
          <template v-if="session.user">
            <text class="profile__name">{{ session.user.display_name || '微信用户' }}</text>
            <text class="profile__description">
              预约联系电话
              {{ session.user.booking_phone_masked || '未设置' }}
            </text>
          </template>
          <template v-else>
            <text class="profile__name">{{
              session.hasSession || session.busy === 'login' ? '核验登录状态' : '尚未登录'
            }}</text>
            <text class="profile__description">登录后可以管理个人资料。</text>
          </template>
        </view>
        <text v-if="session.user" class="profile__chevron" aria-hidden="true">›</text>
      </button>

      <!-- #ifdef MP-WEIXIN -->
      <text v-if="session.message" class="profile__message" role="status">
        {{ session.message }}
      </text>
      <view v-if="!session.user || session.message" class="profile__action">
        <AppButton
          :loading="session.busy === 'check' || session.busy === 'login'"
          :disabled="Boolean(session.busy)"
          @tap="session.continueSignIn()"
        >
          {{ session.hasSession ? '重新读取本人资料' : '微信一键登录' }}
        </AppButton>
      </view>
      <!-- #endif -->

      <!-- #ifndef MP-WEIXIN -->
      <text class="profile__message">请在微信小程序中登录</text>
      <!-- #endif -->
    </view>

    <StaffWorkbenchCard
      v-if="staffId"
      class="profile__workbench"
      :workbench="workbench"
      @enter="openStaffPage()"
      @check-in="checkIn.open()"
      @today="openStaffPage()"
      @service="openStaffPage('/pages/staff/workbench?filter=service')"
      @pending="openStaffPage('/pages/staff/workbench?filter=pending')"
    />

    <view class="profile__menu" aria-label="我的服务">
      <text class="profile__section-title">我的服务</text>
      <navigator
        class="profile__menu-item"
        url="/pages/profile/appointments"
        hover-class="profile__menu-item--hover"
        :hover-start-time="20"
        :hover-stay-time="70"
      >
        <view class="profile__menu-label">
          <view class="profile__calendar" aria-hidden="true" />
          <text>我的预约</text>
        </view>
        <text class="profile__chevron" aria-hidden="true">›</text>
      </navigator>
    </view>

    <view class="profile__menu" aria-label="公开入口">
      <navigator
        class="profile__menu-item"
        url="/pages/store/index"
        hover-class="profile__menu-item--hover"
        :hover-start-time="20"
        :hover-stay-time="70"
      >
        <text>门店详情</text><text class="profile__chevron" aria-hidden="true">›</text>
      </navigator>
      <navigator
        class="profile__menu-item"
        url="/pages/profile/privacy"
        hover-class="profile__menu-item--hover"
        :hover-start-time="20"
        :hover-stay-time="70"
      >
        <text>账号与隐私</text><text class="profile__chevron" aria-hidden="true">›</text>
      </navigator>
    </view>

    <!-- #ifdef MP-WEIXIN -->
    <view v-if="session.user" class="profile__logout">
      <button
        class="profile__logout-button"
        :disabled="Boolean(session.busy)"
        hover-class="profile__menu-item--hover"
        @tap="confirmLogout"
      >
        {{ session.busy === 'logout' ? '正在退出…' : '退出登录' }}
      </button>
    </view>
    <!-- #endif -->
    <BookingCheckInSheet
      v-if="checkIn.state.open"
      ref="checkInSheet"
      :candidates="checkIn.state.candidates"
      :result="checkIn.state.result"
      :busy="checkIn.state.busy"
      :error="checkIn.state.error"
      :retry-after="checkIn.state.retryAfter"
      @close="closeStaffCheckIn"
      @edit="checkIn.clearCandidates"
      @lookup="checkIn.lookup"
      @confirm="checkIn.confirm"
      @appointments="viewStaffAppointments"
      @restart="checkIn.restart"
    />
  </view>
</template>

<style scoped>
.profile {
  padding-bottom: calc(24rpx + var(--wechat-tab-bar-inset, 0px));
}

.profile__account {
  padding: 22rpx 12rpx 8rpx;
}

.profile__identity {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 24rpx;
  margin: 0;
  padding: 0;
  background: transparent;
  text-align: left;
  line-height: inherit;
}

.profile__identity--guest {
  background: transparent;
}

.profile__avatar {
  width: 116rpx;
  height: 116rpx;
  flex-shrink: 0;
}

.profile__copy {
  min-width: 0;
  flex: 1;
}

.profile__name,
.profile__description,
.profile__message {
  display: block;
  overflow-wrap: anywhere;
}

.profile__name {
  color: var(--brand-deep);
  font-size: var(--font-size-section-title);
  font-weight: 600;
}

.profile__description,
.profile__message {
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
}

.profile__description {
  margin-top: 4rpx;
}

.profile__message,
.profile__action,
.profile__logout {
  margin-top: 24rpx;
}

.profile__workbench {
  margin-top: 20rpx;
}

.profile__menu {
  margin-top: 28rpx;
  overflow: hidden;
  border: 1px solid var(--brand-line);
  border-radius: var(--radius-card);
  background: #fff;
}

.profile__section-title {
  display: block;
  padding: 24rpx 28rpx 0;
  color: var(--brand-deep);
  font-size: var(--font-size-body);
  font-weight: 600;
}

.profile__menu-item {
  position: relative;
  display: flex;
  min-height: 44px;
  align-items: center;
  justify-content: space-between;
  gap: 20rpx;
  padding: 16rpx 28rpx;
  color: var(--brand-text);
  font-size: var(--font-size-body);
}

.profile__menu-item + .profile__menu-item::before {
  position: absolute;
  top: 0;
  right: 28rpx;
  left: 28rpx;
  border-top: 1px solid var(--brand-line);
  content: '';
}

.profile__menu-label {
  display: flex;
  align-items: center;
  gap: 18rpx;
}

.profile__calendar {
  width: 32rpx;
  height: 32rpx;
  border: 1.5px solid var(--brand-primary);
  border-top-width: 6rpx;
  border-radius: 6rpx;
}

.profile__logout-button {
  display: flex;
  min-height: 44px;
  align-items: center;
  justify-content: center;
  padding: 8rpx 20rpx;
  background: transparent;
  color: var(--brand-muted);
  font-size: var(--font-size-body);
}

.profile__logout-button::after {
  border: 0;
}

.profile__menu-item--hover {
  background: var(--brand-soft);
}

.profile__chevron {
  color: var(--brand-muted);
  font-size: 34rpx;
  line-height: 1;
}
</style>
