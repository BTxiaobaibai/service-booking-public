<!-- 运营预约详情：核对预约快照，处理取消、告知、签到、完成和爽约。 -->
<script setup>
import { computed, ref, shallowRef, watch } from 'vue';
import { onHide, onLoad, onShow } from '@dcloudio/uni-app';
import {
  completeStaffBooking,
  correctStaffNoShow,
  getStaffBooking,
  markStaffNoShow,
  saveStaffCancellation,
} from '../../api/staff-bookings.js';
import BookingCheckInSheet from '../../components/business/BookingCheckInSheet.vue';
import StaffBookingCancelSheet from '../../components/business/StaffBookingCancelSheet.vue';
import StaffBookingCorrectionSheet from '../../components/business/StaffBookingCorrectionSheet.vue';
import AppBottomSheet from '../../components/common/AppBottomSheet.vue';
import AppButton from '../../components/common/AppButton.vue';
import PageState from '../../components/common/PageState.vue';
import { useStaffCheckIn } from '../../composables/useStaffCheckIn.js';
import { useWechatSession } from '../../stores/wechat-session.js';
import { bookingRouteId, formatBookingListTime } from '../../utils/booking.js';
import { isBookingStaff, staffBookingStatus } from '../../utils/staff-booking.js';

defineOptions({ name: 'StaffBookingDetail' });

const historyLabels = {
  submitted: '预约已确认',
  store_cancelled: '门店取消预约',
  customer_notified: '已通知顾客',
  checked_in: '已签到',
  completed: '服务已完成',
  customer_cancelled: '顾客取消预约',
  rescheduled: '顾客已改约',
  no_show_marked: '已标记爽约',
  no_show_corrected: '爽约已更正',
};
const session = useWechatSession();
const staffId = computed(() => (isBookingStaff(session.user) ? session.user.id : null));
const visible = ref(false);
const bookingId = ref(null);
const detail = shallowRef(null);
const loading = ref(false);
const error = ref('');
const now = ref(Date.now());
const checkInSheet = ref(null);
const completionSheet = ref(null);
const completionOpen = ref(false);
const note = ref('');
const saving = ref(false);
const completionError = ref('');
const keyboardHeight = ref(0);
const cancellationSheet = ref(null);
const cancellationOpen = ref(false);
const cancellationError = ref('');
const notificationPromptOpen = ref(false);
const noShowPromptOpen = ref(false);
const correctionSheet = ref(null);
const correctionOpen = ref(false);
const correctionError = ref('');
const actionError = ref('');
const canCancel = computed(
  () => detail.value?.status === 'confirmed' && now.value < Date.parse(detail.value.start_at),
);
const canMarkNotified = computed(
  () =>
    detail.value?.status === 'cancelled' && detail.value.customer_notification_status === 'pending',
);
const callingCustomer = ref(false);
const contactPhone = computed(() => {
  const value = detail.value?.booking_phone_snapshot;
  return /^[0-9]{11}$/.test(value || '') ? value : '';
});
const notificationLabel = computed(() => {
  if (detail.value?.customer_notification_status === 'notified') return '已通知';
  return canMarkNotified.value ? '待告知' : '';
});
const needsNote = computed(() => detail.value?.status === 'confirmed');
const canCheckIn = computed(() => needsNote.value && now.value < Date.parse(detail.value.end_at));
const canMarkNoShow = computed(
  () => needsNote.value && now.value >= Date.parse(detail.value.end_at),
);
const canCorrectNoShow = computed(
  () => detail.value?.status === 'no_show' && Number.isSafeInteger(detail.value.user_id),
);
const canComplete = computed(
  () =>
    ['in_service', 'confirmed'].includes(detail.value?.status) &&
    now.value >= Date.parse(detail.value.start_at),
);
const time = computed(() =>
  detail.value ? formatBookingListTime(detail.value.start_at, detail.value.end_at) : null,
);
let generation = 0;
let timeTimer;

// 详情签到成功回填当前预约，然后沿用公共退场动画。
function onSigned(updated) {
  detail.value = updated;
  checkInSheet.value?.dismiss();
}
const checkIn = useStaffCheckIn(onSigned);

onLoad((options) => {
  bookingId.value = bookingRouteId(options?.id);
});
onShow(() => {
  visible.value = true;
  now.value = Date.now();
  timeTimer = globalThis.setInterval(() => {
    now.value = Date.now();
  }, 15_000);
  void session.refresh();
  if (staffId.value) void loadBooking();
});

onHide(() => {
  visible.value = false;
  globalThis.clearInterval(timeTimer);
  generation++;
  loading.value = false;
  saving.value = false;
  noShowPromptOpen.value = false;
  closeCorrection();
  closeCompletion();
  checkIn.close();
  // 拨号可能让小程序进入后台。当前页恢复时重读预约，取消草稿随当前页面保留。
});

// 清空上个运营账号的详情和输入，防止换号后展示旧资料。
watch(staffId, (id) => {
  generation++;
  detail.value = null;
  loading.value = false;
  saving.value = false;
  noShowPromptOpen.value = false;
  error.value = '';
  actionError.value = '';
  closeCorrection();
  closeCompletion();
  closeCancellation();
  checkIn.close();
  if (visible.value && id) void loadBooking();
});

// 读取当前门店预约，确认仍在同一页面与账号后再更新。
async function loadBooking() {
  if (!visible.value || !staffId.value || !bookingId.value || loading.value) return;
  const version = ++generation;
  loading.value = true;
  error.value = '';
  try {
    const result = await session.runProtectedRequest((token) =>
      getStaffBooking(bookingId.value, token),
    );
    if (version !== generation || !result) return;
    const previousStartAt = detail.value?.start_at;
    detail.value = result;
    if (correctionOpen.value && !canCorrectNoShow.value) correctionSheet.value?.dismiss();
    if (cancellationOpen.value && (!canCancel.value || previousStartAt !== result.start_at)) {
      cancellationSheet.value?.dismiss();
      if (canCancel.value) actionError.value = '预约时间已变更，请核对后重新打开取消表单。';
    }
  } catch (failure) {
    if (version !== generation) return;
    error.value = failure?.message || '暂时无法读取预约详情。';
    if (failure?.code === 200006 || failure?.code === 500011) {
      detail.value = null;
      closeCorrection();
      closeCancellation();
      checkIn.close();
      if (failure.code === 200006) void session.refresh();
    }
  } finally {
    if (version === generation) loading.value = false;
  }
}

// 仅使用本笔预约保存的号码，等系统拨号调用结束再允许重试。
async function callCustomer() {
  const phoneNumber = contactPhone.value;
  if (!visible.value || !staffId.value || !phoneNumber || saving.value || callingCustomer.value)
    return;

  const owner = staffId.value;
  callingCustomer.value = true;
  try {
    await uni.makePhoneCall({ phoneNumber });
  } catch (failure) {
    const cancelled = /cancel/i.test(failure?.errMsg || failure?.message || '');
    if (visible.value && owner === staffId.value && !cancelled) {
      uni.showToast({ title: '暂时无法拨号，请手动拨打', icon: 'none', duration: 1500 });
    }
  } finally {
    callingCustomer.value = false;
  }
}

// 确认仍可取消后打开表单，服务已开始时立即更新可用操作。
function openCancellation() {
  now.value = Date.now();
  if (!canCancel.value || loading.value || saving.value || cancellationOpen.value) return;
  actionError.value = '';
  cancellationError.value = '';
  cancellationOpen.value = true;
}

// 退出取消卡时清理表单所属页面的失败提示。
function closeCancellation() {
  cancellationOpen.value = false;
  cancellationError.value = '';
}

// 补记之前用原生弹框确认，离页或换会话时忽略旧弹框的结果。
async function confirmNotification() {
  if (!canMarkNotified.value || loading.value || saving.value || notificationPromptOpen.value)
    return;
  const version = generation;
  actionError.value = '';
  notificationPromptOpen.value = true;
  try {
    const choice = await uni.showModal({
      title: '标记为已通知？',
      content: '请确认顾客已经知道本次预约已取消。',
      cancelText: '返回',
      confirmText: '确认',
    });
    if (choice.confirm && version === generation && canMarkNotified.value) {
      await saveCancellation({ customer_notification_status: 'notified' });
    }
  } catch {
    if (version === generation) actionError.value = '暂时无法打开确认框，请重试。';
  } finally {
    notificationPromptOpen.value = false;
  }
}

// 首次取消与补记告知共用写请求。保留网络失败的草稿，状态冲突则刷新预约。
async function saveCancellation(payload) {
  const firstCancellation = Boolean(payload.cancellation_reason);
  if (
    !visible.value ||
    loading.value ||
    saving.value ||
    (firstCancellation ? !cancellationOpen.value : !canMarkNotified.value)
  )
    return;
  now.value = Date.now();
  if (firstCancellation && !canCancel.value) {
    cancellationError.value = '这笔预约已到开始时间，无法在线取消。';
    return;
  }
  const version = generation;
  saving.value = true;
  cancellationError.value = '';
  actionError.value = '';
  uni.hideKeyboard?.();
  try {
    const result = await session.runProtectedRequest((token) =>
      saveStaffCancellation(bookingId.value, payload, token),
    );
    if (version !== generation || !result) return;
    detail.value = result;
    if (firstCancellation) cancellationSheet.value?.dismiss();
    uni.showToast({ title: firstCancellation ? '预约已取消' : '已记录通知结果', icon: 'success' });
  } catch (failure) {
    if (version !== generation) return;
    const message = failure?.message || '暂时无法保存，请重试。';
    if (failure?.code === 200006 || failure?.code === 500011) {
      detail.value = null;
      error.value = message;
      closeCancellation();
      checkIn.close();
      if (failure.code === 200006) void session.refresh();
    } else if (failure?.code === 500012 || failure?.code === 500013) {
      actionError.value = message;
      cancellationSheet.value?.dismiss();
      now.value = Date.now();
      // 先释放提交锁，再由读取请求接管版本号。
      saving.value = false;
      void loadBooking();
    } else if (firstCancellation) {
      cancellationError.value = message;
    } else {
      actionError.value = message;
    }
  } finally {
    if (version === generation) saving.value = false;
  }
}

// 确认确实未到店才登记爽约；状态冲突时刷新详情供运营重新核对。
async function confirmNoShow() {
  now.value = Date.now();
  if (!canMarkNoShow.value || loading.value || saving.value || noShowPromptOpen.value) return;
  const version = generation;
  noShowPromptOpen.value = true;
  actionError.value = '';
  try {
    const choice = await uni.showModal({
      title: '确认标记爽约？',
      content: '请先确认顾客未到店。标记后，本次计入预约违规。',
      cancelText: '返回',
      confirmText: '标记爽约',
      confirmColor: '#9e352d',
    });
    if (!choice.confirm || version !== generation || saving.value || !canMarkNoShow.value) return;
    saving.value = true;
    const result = await session.runProtectedRequest((token) =>
      markStaffNoShow(bookingId.value, token),
    );
    if (!result || version !== generation) return;
    detail.value = result;
    uni.showToast({ title: '已记录爽约', icon: 'success' });
  } catch (failure) {
    if (version !== generation) return;
    actionError.value = failure?.message || '暂时无法标记爽约，请重试。';
    if ([200006, 500011, 500012, 500023].includes(failure?.code)) {
      saving.value = false;
      noShowPromptOpen.value = false;
      now.value = Date.now();
      void loadBooking();
    }
  } finally {
    if (version === generation) {
      saving.value = false;
      noShowPromptOpen.value = false;
    }
  }
}

// 仅对仍可更正的爽约预约打开表单。
function openCorrection() {
  if (!canCorrectNoShow.value || loading.value || saving.value) return;
  actionError.value = '';
  correctionError.value = '';
  correctionOpen.value = true;
}

// 清除本单的更正表单和提示。
function closeCorrection() {
  correctionOpen.value = false;
  correctionError.value = '';
}

// 再确认实际结果。请求失败保留草稿，状态冲突则回到最新详情。
async function confirmCorrection(payload) {
  if (
    !visible.value ||
    !correctionOpen.value ||
    !canCorrectNoShow.value ||
    saving.value ||
    loading.value
  )
    return;
  const version = generation;
  saving.value = true;
  correctionError.value = '';
  try {
    // 先请求收起键盘，再打开原生确认框，草稿已由表单回传。
    uni.hideKeyboard?.();
    const target = payload.corrected_status === 'completed' ? '已完成' : '已取消';
    const choice = await uni.showModal({
      title: '确认更正爽约？',
      content: '这笔预约将改为' + target + '，原爽约将退出违规计次。',
      cancelText: '返回',
      confirmText: '确认更正',
    });
    if (!choice.confirm || version !== generation) return;
    const result = await session.runProtectedRequest((token) =>
      correctStaffNoShow(bookingId.value, payload, token),
    );
    if (!result || version !== generation) return;
    detail.value = result;
    correctionSheet.value?.dismiss();
    uni.showToast({ title: '爽约已更正', icon: 'success' });
  } catch (failure) {
    if (version !== generation) return;
    const message = failure?.message || '暂时无法更正，请重试。';
    if ([200006, 500011, 500012].includes(failure?.code)) {
      actionError.value = message;
      correctionSheet.value?.dismiss();
      saving.value = false;
      void loadBooking();
    } else {
      correctionError.value = message;
    }
  } finally {
    if (version === generation) saving.value = false;
  }
}

// 已签到只需要确认，漏签到时才展示补记原因。
function openCompletion() {
  if (!canComplete.value || saving.value || completionOpen.value) return;
  note.value = '';
  completionError.value = '';
  keyboardHeight.value = 0;
  completionOpen.value = true;
}

// 关闭完成卡时一并清掉旧备注、提示和键盘间距。
function closeCompletion() {
  completionOpen.value = false;
  note.value = '';
  completionError.value = '';
  keyboardHeight.value = 0;
}

// 完成备注输入时，仅按有效键盘高度调整底部卡。
function syncKeyboard(event) {
  const height = event.detail?.height;
  if (Number.isFinite(height) && height >= 0 && !completionSheet.value?.closing) {
    keyboardHeight.value = height;
  }
}

// 提交完成时由后端重新判定开始时间、状态与备注条件。
async function finishBooking() {
  if (!canComplete.value || saving.value) return;
  const reason = needsNote.value ? note.value.trim() : '';
  if (needsNote.value && !reason) {
    completionError.value = '请填写漏签到的完成备注。';
    return;
  }
  const version = generation;
  saving.value = true;
  completionError.value = '';
  uni.hideKeyboard?.();
  try {
    const result = await session.runProtectedRequest((token) =>
      completeStaffBooking(bookingId.value, reason, token),
    );
    if (version !== generation || !result) return;
    detail.value = result;
    completionSheet.value?.dismiss();
    uni.showToast({ title: '服务已完成', icon: 'success', duration: 1500 });
  } catch (failure) {
    if (version !== generation) return;
    completionError.value = failure?.message || '暂时无法完成预约，请重试。';
    if (failure?.code === 200006) void session.refresh();
  } finally {
    if (version === generation) saving.value = false;
  }
}

// 历史按门店时区展示，保留预约顺序与动作发生时间。
function historyTime(value) {
  return value?.slice(0, 16).replace('T', ' ') || '';
}
</script>

<template>
  <view class="page-shell staff-detail">
    <PageState
      v-if="!staffId || !detail"
      :loading="Boolean(loading || session.busy)"
      :error-message="error"
      :empty="true"
      :empty-message="bookingId ? '请使用具有运营权限的微信账号。' : '未找到对应的预约。'"
      @retry="loadBooking"
    />
    <template v-else>
      <view class="staff-detail__hero">
        <view class="staff-detail__overview">
          <text class="staff-detail__status">
            {{ canMarkNotified ? '已取消' : staffBookingStatus(detail) }}
          </text>
          <text class="staff-detail__number">预约编号 {{ detail.id }}</text>
        </view>
        <text class="staff-detail__name">{{ detail.service_name_snapshot }}</text>
        <view class="staff-detail__time">
          <text>{{ time.date }} {{ time.range }}</text>
          <text>{{ time.duration }} 分钟</text>
        </view>
      </view>

      <view class="staff-detail__facts">
        <view class="staff-detail__fact">
          <text>联系电话</text>
          <view class="staff-detail__phone">
            <view class="staff-detail__contact">
              <text>{{ contactPhone || '无联系电话' }}</text>
              <text
                v-if="notificationLabel"
                class="staff-detail__notice"
                :class="{ 'staff-detail__notice--pending': canMarkNotified }"
              >
                {{ notificationLabel }}
              </text>
            </view>
            <button
              v-if="contactPhone"
              class="staff-detail__link"
              :disabled="callingCustomer"
              @tap="callCustomer"
            >
              拨打
            </button>
          </view>
        </view>
        <view v-if="detail.note" class="staff-detail__fact">
          <text>到店备注</text><text>{{ detail.note }}</text>
        </view>
        <view v-if="detail.cancellation_reason" class="staff-detail__fact">
          <text>取消原因</text><text>{{ detail.cancellation_reason }}</text>
        </view>
        <view v-if="detail.completion_note" class="staff-detail__fact">
          <text>完成备注</text><text>{{ detail.completion_note }}</text>
        </view>
      </view>
      <view class="staff-detail__history">
        <text class="staff-detail__section-title">状态记录</text>
        <view
          v-for="(event, index) in detail.status_history"
          :key="event.event_type + '-' + index"
          class="staff-detail__event"
        >
          <view>
            <text>{{ historyLabels[event.event_type] || '状态已更新' }}</text>
            <view
              v-if="
                event.event_type === 'rescheduled' && event.previous_start_at && event.new_start_at
              "
              class="staff-detail__change"
            >
              <text>原 {{ historyTime(event.previous_start_at) }}</text>
              <text>改至 {{ historyTime(event.new_start_at) }}</text>
            </view>
          </view>
          <text class="staff-detail__event-time">{{ historyTime(event.occurred_at) }}</text>
        </view>
      </view>

      <text v-if="actionError" class="staff-detail__action-error" role="alert">{{
        actionError
      }}</text>
      <view
        v-if="
          canCheckIn ||
          canComplete ||
          canCancel ||
          canMarkNotified ||
          canMarkNoShow ||
          canCorrectNoShow
        "
        class="staff-detail__fixed"
      >
        <button
          v-if="canCancel"
          class="staff-detail__secondary staff-detail__secondary--cancel"
          :disabled="loading || saving"
          @tap="openCancellation"
        >
          取消预约
        </button>
        <button
          v-if="canCheckIn && canComplete"
          class="staff-detail__secondary"
          @tap="openCompletion"
        >
          完成服务
        </button>
        <button
          v-if="canMarkNoShow"
          class="staff-detail__secondary staff-detail__secondary--cancel"
          :disabled="loading || saving || noShowPromptOpen"
          @tap="confirmNoShow"
        >
          标记爽约
        </button>
        <AppButton v-if="canCheckIn" @tap="checkIn.open(detail)">输入签到码</AppButton>
        <AppButton
          v-else-if="canComplete"
          :disabled="loading || saving || noShowPromptOpen"
          @tap="openCompletion"
          >完成服务</AppButton
        >
        <AppButton
          v-else-if="canMarkNotified"
          :loading="saving"
          :disabled="loading || notificationPromptOpen"
          @tap="confirmNotification"
        >
          标记已通知
        </AppButton>
        <AppButton v-else-if="canCorrectNoShow" :disabled="loading || saving" @tap="openCorrection">
          更正爽约
        </AppButton>
      </view>
    </template>

    <StaffBookingCorrectionSheet
      v-if="correctionOpen"
      ref="correctionSheet"
      :busy="saving || loading"
      :error="correctionError"
      @close="closeCorrection"
      @edit="correctionError = ''"
      @confirm="confirmCorrection"
    />
    <StaffBookingCancelSheet
      v-if="cancellationOpen && detail"
      ref="cancellationSheet"
      :service-name="detail.service_name_snapshot"
      :time-label="time.date + ' ' + time.range"
      :phone="contactPhone"
      :busy="saving || loading"
      :error="cancellationError"
      @call="callCustomer"
      @close="closeCancellation"
      @confirm="saveCancellation"
    />

    <BookingCheckInSheet
      v-if="checkIn.state.open"
      ref="checkInSheet"
      :booking="checkIn.state.booking"
      :error="checkIn.state.error"
      :busy="checkIn.state.busy"
      @close="checkIn.close"
      @edit="checkIn.clearCandidates"
      @confirm="checkIn.confirm"
    />

    <AppBottomSheet
      v-if="completionOpen"
      ref="completionSheet"
      title="完成服务"
      close-label="×"
      :busy="saving"
      :bottom-inset="keyboardHeight"
      @close="closeCompletion"
    >
      <view class="staff-detail__completion">
        <text>{{
          needsNote ? '预约未签到，请补记实际完成情况。' : '确认这笔预约的服务已经结束。'
        }}</text>
        <textarea
          v-if="needsNote"
          v-model="note"
          class="staff-detail__note"
          maxlength="500"
          placeholder="填写完成备注"
          :adjust-position="false"
          :disabled="saving"
          @keyboardheightchange="syncKeyboard"
          @blur="keyboardHeight = 0"
        />
        <text v-if="completionError" class="staff-detail__error" role="alert">{{
          completionError
        }}</text>
        <AppButton :loading="saving" @tap="finishBooking">确认完成</AppButton>
      </view>
    </AppBottomSheet>
  </view>
</template>

<style scoped>
.staff-detail {
  padding-bottom: calc(132rpx + env(safe-area-inset-bottom, 0px));
  background: #faf8f2;
}
.staff-detail__hero {
  padding: 32rpx;
  border-bottom: 1px solid var(--brand-line);
  background: #edf3ee;
  color: #4e6665;
  font-size: var(--font-size-body);
}
.staff-detail__overview,
.staff-detail__time {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8rpx 20rpx;
}
.staff-detail__overview {
  justify-content: space-between;
}
.staff-detail__number {
  font-size: var(--font-size-caption);
}
.staff-detail__name,
.staff-detail__section-title {
  display: block;
  color: #172829;
  font-weight: 700;
}
.staff-detail__name {
  margin: 12rpx 0;
  font-size: var(--font-size-page-title);
  overflow-wrap: anywhere;
}
.staff-detail__status {
  display: inline-block;
  padding: 4rpx 12rpx;
  border-radius: 8rpx;
  background: #dcebe3;
  color: #285d4a;
  font-size: var(--font-size-caption);
}
.staff-detail__facts,
.staff-detail__history {
  padding: 0 28rpx;
}
.staff-detail__fact {
  display: grid;
  min-height: 48px;
  grid-template-columns: minmax(60px, 1fr) 3fr;
  align-items: center;
  gap: 16rpx;
  padding: 10rpx 0;
  border-bottom: 1px solid #dbe6df;
  font-size: var(--font-size-body);
  overflow-wrap: anywhere;
}
.staff-detail__fact > text:first-child {
  color: #506563;
}
.staff-detail__phone,
.staff-detail__contact {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12rpx;
}
.staff-detail__contact {
  flex-wrap: wrap;
  justify-content: flex-start;
}
.staff-detail__notice {
  padding: 3rpx 10rpx;
  border-radius: 8rpx;
  background: #dcebe3;
  color: #285d4a;
  font-size: var(--font-size-caption);
}
.staff-detail__notice--pending {
  background: #fbefdb;
  color: #74491e;
}
.staff-detail__link,
.staff-detail__secondary {
  min-height: 44px;
  margin: 0;
  font-size: var(--font-size-body);
}
.staff-detail__link {
  padding: 0 10rpx;
  background: transparent;
  color: #14505d;
}
.staff-detail__link::after,
.staff-detail__secondary::after {
  border: 0;
}
.staff-detail__section-title {
  margin: 30rpx 0 12rpx;
  font-size: var(--font-size-section-title);
}
.staff-detail__event {
  display: flex;
  justify-content: space-between;
  gap: 14rpx;
  padding: 12rpx 0 12rpx 16rpx;
  border-left: 2px solid #cbdcd3;
  font-size: var(--font-size-caption);
}
.staff-detail__event-time {
  flex-shrink: 0;
  color: #506563;
}
.staff-detail__change {
  display: flex;
  flex-direction: column;
  gap: 4rpx;
  margin-top: 6rpx;
  color: #506563;
}
.staff-detail__fixed {
  position: fixed;
  z-index: 8;
  right: 0;
  bottom: 0;
  left: 0;
  display: flex;
  justify-content: flex-end;
  gap: 14rpx;
  padding: 16rpx 26rpx max(16rpx, env(safe-area-inset-bottom, 0px));
  border-top: 1px solid #dbe6df;
  background: #fff;
}
.staff-detail__fixed :deep(.app-button) {
  min-width: 0;
  min-height: 44px;
}
.staff-detail__secondary {
  display: grid;
  place-items: center;
  padding: 0 20rpx;
  border: 1px solid var(--brand-button-outline);
  border-radius: var(--radius-button);
  background: #fff;
  color: #14505d;
}
.staff-detail__secondary--cancel {
  border-color: #d9aaa4;
  color: #9e352d;
}
.staff-detail__action-error {
  display: block;
  padding: 12rpx 28rpx;
  color: #8b352e;
  font-size: var(--font-size-body);
}
.staff-detail__completion {
  display: grid;
  gap: 16rpx;
  padding: 0 28rpx max(20rpx, env(safe-area-inset-bottom, 0px));
  color: #394e4e;
  font-size: var(--font-size-body);
}
.staff-detail__note {
  box-sizing: border-box;
  width: 100%;
  height: 150rpx;
  padding: 14rpx;
  border: 1px solid #cbd9d5;
  border-radius: 12rpx;
  background: #fff;
}
.staff-detail__error {
  color: #8b352e;
}
</style>
