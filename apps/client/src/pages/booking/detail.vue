<!-- 本人预约详情：读取状态和到店签到码，并在页内完成取消和改约。 -->
<script setup>
import { computed, getCurrentInstance, ref, shallowRef, watch } from 'vue';
import { onHide, onLoad, onShow, onUnload } from '@dcloudio/uni-app';
import {
  cancelBooking,
  getBooking,
  getCancellationPreview,
  getRescheduleTimeSlots,
  rescheduleBooking,
} from '../../api/bookings.js';
import { getStore } from '../../api/store.js';
import BookingCancelSheet from '../../components/business/BookingCancelSheet.vue';
import BookingTimeSheet from '../../components/business/BookingTimeSheet.vue';
import AppButton from '../../components/common/AppButton.vue';
import PageState from '../../components/common/PageState.vue';
import { usePageQuery } from '../../composables/usePageQuery.js';
import { useWechatSession } from '../../stores/wechat-session.js';
import { bookingAttempt, bookingDates, bookingRouteId } from '../../utils/booking.js';
import { formatServicePrice } from '../../utils/format.js';
import { rememberStoreCancellations } from '../../utils/store-cancellation-notices.js';

defineOptions({ name: 'BookingDetail' });

const bookingId = ref(null);
const visible = ref(false);
const page = getCurrentInstance()?.proxy;
const session = useWechatSession();
const {
  data: booking,
  isLoading,
  errorMessage,
  load,
  cancel,
} = usePageQuery(async () => ({
  data: await session.runProtectedRequest((token, userId) =>
    getBooking(bookingId.value, token, userId),
  ),
}));
const {
  data: store,
  isLoading: loadingStore,
  load: loadStore,
  cancel: cancelStore,
} = usePageQuery(getStore);
const timeSheet = ref(null);
const showTimeSheet = ref(false);
const openingTimeSheet = ref(false);
const rescheduling = ref(false);
const blockedPromptOpen = ref(false);
const rescheduleDays = shallowRef([]);
const initialDay = shallowRef(null);
const originalTime = ref('');
const rescheduleMessage = ref('');
const cancelSheet = ref(null);
const showCancelSheet = ref(false);
const cancelPreview = shallowRef(null);
const loadingCancelPreview = ref(false);
const cancelling = ref(false);
const cancellationClosed = ref(false);
const cancellationMessage = ref('');
const blockedCancellationCodes = new Set([500011, 500012, 500013]);
const changedCancellationCodes = new Set([500019, 500020]);
const blockedRescheduleCodes = new Set([500011, 500012, 500021, 500022]);
const changedSlotCodes = new Set([500001, 500002, 500003, 500004, 500005, 500006, 500025]);
let rescheduleVersion = 0;
let rescheduleAttempt = null;
let pendingBlock = null;
let cancellationVersion = 0;
let pendingCancellationBlock = null;

const titles = {
  confirmed: '预约已确认',
  in_service: '服务进行中',
  completed: '服务已完成',
  cancelled: '预约已取消',
  no_show: '预约已标记爽约',
};
const progress = computed(() =>
  ['confirmed', 'in_service', 'completed'].indexOf(booking.value?.status),
);
const digits = computed(() => {
  const code = booking.value?.check_in_code;
  return typeof code === 'string' && /^\d{6}$/.test(code) ? code.split('') : [];
});
const timeLabel = computed(() => {
  const appointment = booking.value;
  return appointment
    ? appointment.start_at.slice(0, 10) +
        ' ' +
        appointment.start_at.slice(11, 16) +
        '–' +
        appointment.end_at.slice(11, 16)
    : '';
});
const showActions = computed(
  () =>
    booking.value?.status === 'confirmed' &&
    !cancellationClosed.value &&
    Date.parse(booking.value.start_at) > Date.now(),
);
const showReschedule = computed(() => showActions.value && !booking.value.previous_start_at);

// 只解析正整数预约编号，详情必须经服务端核验归属。
onLoad((query) => {
  bookingId.value = bookingRouteId(query?.booking_id);
});

onShow(() => {
  visible.value = true;
  if (session.user) session.checkCurrentExpiry();
  else if (session.hasSession) void session.refresh();
  if (!store.value && bookingId.value) void loadStore();
});

// 页面离开时中止资料和预约操作的界面更新，防止迟到响应覆盖下一次浏览。
function hideDetail() {
  visible.value = false;
  cancelStore();
}

onHide(hideDetail);
onUnload(hideDetail);

// 退到后台或换号时清除可见快照与签到码，避免旧查询覆盖当前用户。
watch(
  [visible, bookingId, () => session.user?.id],
  ([shown, id, owner]) => {
    cancel();
    rescheduleVersion++;
    rescheduleAttempt = null;
    pendingBlock = null;
    showTimeSheet.value = false;
    initialDay.value = null;
    openingTimeSheet.value = false;
    rescheduling.value = false;
    pendingCancellationBlock = null;
    finishCancellationSheet();
    cancellationClosed.value = false;
    booking.value = null;
    if (shown && id && owner) void load();
  },
  { flush: 'sync' },
);

// 成功打开本人的门店取消详情后，本机只消除这一笔提醒。
watch(booking, (record) => {
  if (
    visible.value &&
    record?.status === 'cancelled' &&
    record.cancelled_by_store &&
    record.user_id === session.user?.id
  ) {
    rememberStoreCancellations(record.user_id, [record.id]);
  }
});

// 门店资料来自公开接口，可直接查看联系或导航。
function openStore() {
  uni.navigateTo({
    url: '/pages/store/index',
    fail: () => uni.showToast({ title: '暂时无法打开门店详情', icon: 'none' }),
  });
}

// 通知来源列表更新，通道不可用时由列表返回前台后重新查询。
function notifyBookingList(event, payload) {
  try {
    const channel = page?.getOpenerEventChannel?.();
    if (typeof channel?.emit === 'function') channel.emit(event, payload);
  } catch {
    // 来源列表重新显示时已有刷新流程，通知失败不改变已提交的预约结果。
  }
}

// 改约查询始终用原单编号和本人会话，同一时刻不进入可改目标。
async function readRescheduleSlots(date) {
  const { id, service_id, start_at } = booking.value;
  const slots = await session.runProtectedRequest((token) =>
    getRescheduleTimeSlots(id, service_id, date, token),
  );
  if (!slots || date !== start_at.slice(0, 10)) return slots;
  return slots.filter((slot) => slot.start_time !== start_at.slice(11, 16));
}

// 先走后端资格检查，通过后把首日结果直接交给选时卡。
async function openReschedule() {
  if (
    !showReschedule.value ||
    openingTimeSheet.value ||
    blockedPromptOpen.value ||
    showTimeSheet.value ||
    showCancelSheet.value
  )
    return;
  const version = rescheduleVersion;
  openingTimeSheet.value = true;
  rescheduleMessage.value = '';
  try {
    if (!store.value) await loadStore();
    if (version !== rescheduleVersion) return;
    const days = bookingDates(store.value?.booking_days_ahead);
    if (!days.length) {
      uni.showToast({ title: '暂时无法读取门店开放日期，请重试。', icon: 'none' });
      return;
    }
    const date = days[0].date;
    const slots = await readRescheduleSlots(date);
    if (!slots || version !== rescheduleVersion) return;
    rescheduleDays.value = days;
    initialDay.value = { date, slots };
    originalTime.value = timeLabel.value;
    showTimeSheet.value = true;
  } catch (error) {
    if (version === rescheduleVersion && !handleRescheduleBlock(error)) {
      uni.showToast({ title: error.message || '暂时无法打开改约，请重试。', icon: 'none' });
    }
  } finally {
    if (version === rescheduleVersion) openingTimeSheet.value = false;
  }
}

// 日期切换和冲突重查使用同一查询，临期等整单拒绝交给原生提示。
async function loadRescheduleSlots(date) {
  const version = rescheduleVersion;
  rescheduleMessage.value = '';
  try {
    return (await readRescheduleSlots(date)) ?? [];
  } catch (error) {
    if (version === rescheduleVersion && showTimeSheet.value) handleRescheduleBlock(error);
    throw error;
  }
}

// 已不能继续改约时提示联系门店，并在服务端状态已变化的场景重新读详情。
async function showRescheduleBlock(error) {
  if (!visible.value || blockedPromptOpen.value) return;
  const version = rescheduleVersion;
  blockedPromptOpen.value = true;
  if (error.code !== 500021) void load();
  try {
    const choice = await uni.showModal({
      title: '暂时无法改约',
      content: error.message,
      cancelText: '知道了',
      confirmText: '联系门店',
    });
    if (choice.confirm && version === rescheduleVersion && visible.value) openStore();
  } catch {
    if (version === rescheduleVersion) uni.showToast({ title: error.message, icon: 'none' });
  } finally {
    blockedPromptOpen.value = false;
  }
}

// 选时卡先退场，再展示整单改约受限的原生提示。
function handleRescheduleBlock(error) {
  if (!blockedRescheduleCodes.has(error?.code)) return false;
  if (showTimeSheet.value && timeSheet.value) {
    pendingBlock = error;
    timeSheet.value.dismiss();
  } else {
    void showRescheduleBlock(error);
  }
  return true;
}

// 关卡后释放预查结果，保留同一目标的不确定提交编号供重试。
function finishRescheduleSheet() {
  showTimeSheet.value = false;
  rescheduleVersion++;
  initialDay.value = null;
  const error = pendingBlock;
  pendingBlock = null;
  if (error) void showRescheduleBlock(error);
}

// 确认后按目标生成独立编号，成功回填详情并通知来源列表更新该笔预约。
async function submitReschedule({ date, start_time }) {
  if (!showTimeSheet.value || rescheduling.value || !visible.value || !showReschedule.value) return;
  const version = rescheduleVersion;
  const body = { date, start_time };
  rescheduleAttempt = bookingAttempt(rescheduleAttempt, body);
  rescheduleMessage.value = '';
  rescheduling.value = true;
  let result;
  try {
    result = await session.runProtectedRequest((token, userId) =>
      rescheduleBooking(
        bookingId.value,
        { ...body, request_id: rescheduleAttempt.requestId },
        token,
        userId,
      ),
    );
  } catch (error) {
    if (version !== rescheduleVersion || handleRescheduleBlock(error)) return;
    if (changedSlotCodes.has(error?.code)) void timeSheet.value?.refreshDay();
    rescheduleMessage.value = error.message || '暂时无法确认改约，请重试。';
    return;
  } finally {
    if (version === rescheduleVersion) rescheduling.value = false;
  }

  if (!result || version !== rescheduleVersion) return;
  booking.value = result;
  rescheduleAttempt = null;
  if (timeSheet.value) timeSheet.value.dismiss();
  else finishRescheduleSheet();
  uni.showToast({ title: '预约时间已更新', icon: 'success' });
  const { id, user_id, start_at, end_at } = result;
  notifyBookingList('bookingRescheduled', { id, user_id, start_at, end_at });
}

// 在同一详情页拉起取消卡，只有读到最新预览后才能确认。
function openCancellation() {
  if (
    !visible.value ||
    !showActions.value ||
    showCancelSheet.value ||
    showTimeSheet.value ||
    openingTimeSheet.value ||
    blockedPromptOpen.value
  )
    return;
  showCancelSheet.value = true;
  void loadCancellationPreview();
}

// 卡片退场或页面离开后废弃该次预览和响应，重新打开重新查询。
function finishCancellationSheet() {
  cancellationVersion++;
  showCancelSheet.value = false;
  cancelPreview.value = null;
  loadingCancelPreview.value = false;
  cancelling.value = false;
  cancellationMessage.value = '';
  const error = pendingCancellationBlock;
  pendingCancellationBlock = null;
  if (error && visible.value) {
    void load();
    uni.showToast({ title: error.message, icon: 'none' });
  }
}

// 服务端发现状态变化或已开始时关闭卡片并刷新详情。
function handleCancellationBlock(error) {
  if (!blockedCancellationCodes.has(error?.code)) return false;
  if (error.code === 500013) cancellationClosed.value = true;
  pendingCancellationBlock = error;
  if (cancelSheet.value) cancelSheet.value.dismiss();
  else finishCancellationSheet();
  return true;
}

// 首次打开、查询失败或提交后果变严时重新读取，本次只更新提示。
async function loadCancellationPreview(reconfirm = false) {
  if (!showCancelSheet.value || loadingCancelPreview.value || cancelSheet.value?.closing) return;
  const version = cancellationVersion;
  loadingCancelPreview.value = true;
  cancelPreview.value = null;
  cancellationMessage.value = '';
  try {
    const result = await session.runProtectedRequest((token) =>
      getCancellationPreview(bookingId.value, token),
    );
    if (version !== cancellationVersion || cancelSheet.value?.closing) return;
    cancelPreview.value = result;
    if (!result) cancellationMessage.value = '暂时无法核对取消规则，请重试。';
    else if (reconfirm) cancellationMessage.value = '取消影响已更新，请查看后再次确认。';
  } catch (error) {
    if (version !== cancellationVersion || cancelSheet.value?.closing) return;
    if (!handleCancellationBlock(error)) {
      cancellationMessage.value = error.message || '暂时无法核对取消规则，请重试。';
    }
  } finally {
    if (version === cancellationVersion) loadingCancelPreview.value = false;
  }
}

// 顾客确认后只提交一次，成功回填完整详情并通知原列表更新该笔状态。
async function submitCancellation(body) {
  if (
    !showCancelSheet.value ||
    !cancelPreview.value ||
    !visible.value ||
    cancelling.value ||
    cancelSheet.value?.closing
  )
    return;
  const version = cancellationVersion;
  cancelling.value = true;
  cancellationMessage.value = '';
  let result;
  try {
    result = await session.runProtectedRequest((token, userId) =>
      cancelBooking(bookingId.value, body, token, userId),
    );
  } catch (error) {
    if (version !== cancellationVersion || handleCancellationBlock(error)) return;
    if (changedCancellationCodes.has(error?.code)) {
      await loadCancellationPreview(true);
    } else {
      cancellationMessage.value = error.message || '暂时无法确认取消结果，请重试。';
    }
    return;
  } finally {
    if (version === cancellationVersion) cancelling.value = false;
  }

  if (version !== cancellationVersion) return;
  if (!result) {
    cancellationMessage.value = '暂时无法确认取消结果，请重试。';
    return;
  }
  booking.value = result;
  if (cancelSheet.value) cancelSheet.value.dismiss();
  else finishCancellationSheet();
  uni.showToast({ title: '预约已取消', icon: 'success', duration: 1500 });
  const { id, user_id } = result;
  notifyBookingList('bookingCancelled', { id, user_id });
}
</script>

<template>
  <view class="page-shell page-shell--flush booking-detail">
    <PageState
      :loading="isLoading || Boolean(bookingId && !session.user && session.busy)"
      :error-message="session.user ? errorMessage : ''"
      :empty="!booking"
      :empty-message="
        !bookingId
          ? '预约地址无效'
          : !session.user
            ? '请登录后查看本人预约'
            : '暂时无法查看这笔预约'
      "
      @retry="load"
    >
      <view v-if="booking" class="booking-detail__body">
        <view class="content-section booking-detail__head">
          <text class="booking-detail__heading">
            {{ booking.cancelled_by_store ? '门店已取消' : titles[booking.status] }}
          </text>
          <view v-if="progress !== -1" class="booking-detail__progress" aria-label="预约进度">
            <view class="booking-detail__step booking-detail__step--past">
              <view class="booking-detail__dot" />
              <text>已预约</text>
            </view>
            <view
              class="booking-detail__step"
              :class="{ 'booking-detail__step--past': progress === 1 }"
            >
              <view class="booking-detail__dot" />
              <text>{{ progress === 1 ? '已签到（服务中）' : '到店签到' }}</text>
            </view>
            <view
              class="booking-detail__step"
              :class="{ 'booking-detail__step--past': progress === 2 }"
            >
              <view class="booking-detail__dot" />
              <text>已完成</text>
            </view>
          </view>
          <text v-if="booking.cancellation_reason" class="booking-detail__help">
            {{ booking.cancellation_reason }}
          </text>
          <text v-if="booking.is_late_cancel" class="booking-detail__help">
            {{ booking.triggered_booking_restriction ? '临期取消 · 已触发预约限制' : '临期取消' }}
          </text>
        </view>

        <view class="booking-detail__key">
          <view class="booking-detail__time">
            <text class="booking-detail__time-label">预约时间</text>
            <text class="booking-detail__time-value">{{ timeLabel }}</text>
          </view>
          <button class="booking-detail__store" @tap.stop="openStore">
            <view class="booking-detail__store-copy">
              <text>{{ store?.name || '门店详情' }}</text>
              <text v-if="store?.address" class="booking-detail__address">{{ store.address }}</text>
            </view>
            <text class="booking-detail__chevron" aria-hidden="true">›</text>
          </button>
        </view>

        <view v-if="digits.length" class="booking-detail__code">
          <text class="booking-detail__title">到店签到码</text>
          <view class="booking-detail__digits" :aria-label="'签到码 ' + digits.join('')">
            <text v-for="(digit, index) in digits" :key="index" class="booking-detail__digit">
              {{ digit }}
            </text>
          </view>
          <text class="booking-detail__help">到店时向门店出示。</text>
        </view>

        <view class="content-section">
          <text class="booking-detail__title">预约信息</text>
          <view class="booking-detail__row"
            ><text>服务项目</text><text>{{ booking.service_name_snapshot }}</text></view
          >
          <view class="booking-detail__row"
            ><text>联系电话</text
            ><text>{{ booking.booking_phone_snapshot_masked || '—' }}</text></view
          >
          <view class="booking-detail__row"
            ><text>服务价格</text
            ><text>{{ formatServicePrice(booking.price_cent_snapshot) }} · 到店支付</text></view
          >
          <view v-if="booking.note" class="booking-detail__row"
            ><text>到店备注</text><text>{{ booking.note }}</text></view
          >
          <view v-if="booking.previous_start_at" class="booking-detail__row">
            <text>改约记录</text>
            <text>
              {{ booking.previous_start_at.slice(0, 16).replace('T', ' ') }} →
              {{ booking.start_at.slice(0, 16).replace('T', ' ') }}
            </text>
          </view>
          <text
            v-if="booking.status === 'confirmed' && booking.previous_start_at"
            class="booking-detail__reschedule-note"
          >
            线上改约次数已用完，如需调整请联系门店。
          </text>
          <view
            v-if="booking.status === 'no_show' && booking.no_show_marked_at"
            class="booking-detail__row"
          >
            <text>标记时间</text>
            <text>{{ booking.no_show_marked_at.slice(0, 16).replace('T', ' ') }}</text>
          </view>
          <view class="booking-detail__row"
            ><text>预约编号</text><text>{{ booking.id }}</text></view
          >
        </view>
        <view v-if="showActions" class="booking-detail__actions">
          <button
            v-if="showReschedule"
            class="booking-detail__action booking-detail__action--contact"
            :disabled="openingTimeSheet || loadingStore || blockedPromptOpen || showCancelSheet"
            @tap="openReschedule"
          >
            {{ openingTimeSheet ? '正在查询' : '改约' }}
          </button>
          <button
            class="booking-detail__action booking-detail__action--cancel"
            :disabled="openingTimeSheet || showTimeSheet || blockedPromptOpen || showCancelSheet"
            @tap="openCancellation"
          >
            取消预约
          </button>
        </view>
        <view
          v-else-if="booking.status === 'confirmed' || booking.status === 'no_show'"
          class="booking-detail__actions"
        >
          <button class="booking-detail__action booking-detail__action--contact" @tap="openStore">
            联系门店
          </button>
        </view>
      </view>
    </PageState>

    <view v-if="bookingId && !session.user && !session.busy" class="content-section">
      <text v-if="session.message" class="booking-detail__help">{{ session.message }}</text>
      <AppButton v-if="session.sessionEndReason !== 'unavailable'" @tap="session.continueSignIn()">
        微信一键登录
      </AppButton>
    </view>
    <BookingTimeSheet
      v-if="showTimeSheet"
      ref="timeSheet"
      :days="rescheduleDays"
      :load-slots="loadRescheduleSlots"
      :initial-day="initialDay"
      :original-time="originalTime"
      :message="rescheduleMessage"
      :submitting="rescheduling"
      @close="finishRescheduleSheet"
      @select="submitReschedule"
    />
    <BookingCancelSheet
      v-if="showCancelSheet && booking"
      ref="cancelSheet"
      :service-name="booking.service_name_snapshot"
      :time-label="timeLabel"
      :preview="cancelPreview"
      :loading="loadingCancelPreview"
      :submitting="cancelling"
      :message="cancellationMessage"
      @close="finishCancellationSheet"
      @retry="loadCancellationPreview()"
      @confirm="submitCancellation"
    />
  </view>
</template>

<style scoped>
.booking-detail {
  background: var(--brand-catalog-bg);
  color: #171d1e;
}
.booking-detail__head {
  padding-top: 36rpx;
  padding-bottom: 26rpx;
  background: var(--brand-soft);
}
.booking-detail__heading,
.booking-detail__title {
  display: block;
  font-weight: 650;
}
.booking-detail__heading {
  font-size: var(--font-size-page-title);
}
.booking-detail__title {
  font-size: var(--font-size-emphasis);
}
.booking-detail__progress {
  position: relative;
  display: flex;
  justify-content: space-between;
  margin-top: 28rpx;
}
.booking-detail__progress::before {
  position: absolute;
  top: 9rpx;
  right: 16.67%;
  left: 16.67%;
  height: 2rpx;
  background: #bfcfca;
  content: '';
}
.booking-detail__step {
  position: relative;
  display: flex;
  width: 33.33%;
  min-width: 0;
  flex-direction: column;
  align-items: center;
  gap: 8rpx;
  color: #384446;
  font-size: var(--font-size-caption);
  text-align: center;
}
.booking-detail__dot {
  width: 20rpx;
  height: 20rpx;
  border: 2rpx solid #8ca49e;
  border-radius: 50%;
  background: var(--brand-soft);
}
.booking-detail__step--past {
  color: #171d1e;
  font-weight: 650;
}
.booking-detail__step--past .booking-detail__dot {
  border-color: var(--brand-primary);
  background: var(--brand-primary);
}
.booking-detail__key {
  padding: 22rpx var(--page-gutter) 12rpx;
}
.booking-detail__time,
.booking-detail__store-copy {
  display: grid;
  min-width: 0;
  gap: 2rpx;
}
.booking-detail__time-label,
.booking-detail__address {
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
}
.booking-detail__time-value {
  font-size: var(--font-size-emphasis);
  font-weight: 650;
}
.booking-detail__address {
  overflow-wrap: anywhere;
}
.booking-detail__chevron {
  align-self: center;
  color: var(--brand-primary);
  font-size: var(--font-size-section-title);
}
.booking-detail__code {
  margin: 6rpx var(--page-gutter) 22rpx;
  padding: 24rpx;
  border: 1px solid var(--brand-line);
  border-radius: var(--radius-card);
  background: #fff;
}
.booking-detail__digits {
  display: flex;
  justify-content: center;
  gap: 10rpx;
  margin: 18rpx 0;
}
.booking-detail__digit {
  display: flex;
  width: 65rpx;
  height: 74rpx;
  align-items: center;
  justify-content: center;
  border-radius: 14rpx;
  background: var(--brand-soft);
  color: #171d1e;
  font-size: var(--font-size-page-title);
  font-weight: 700;
}
.booking-detail__help {
  display: block;
  margin: 6rpx 0 12rpx;
  color: #445357;
  font-size: var(--font-size-body);
}
.booking-detail__actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 16rpx;
  padding: 0 var(--page-gutter) 24rpx;
}
.booking-detail__action {
  display: flex;
  min-height: 64rpx;
  align-items: center;
  justify-content: center;
  margin: 0;
  padding: 10rpx 24rpx;
  border: 1px solid var(--brand-line);
  border-radius: 40rpx;
  background: transparent;
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
  line-height: 1.5;
}
.booking-detail__action--contact {
  border-color: var(--brand-button-outline);
  color: var(--brand-primary);
}
.booking-detail__action--cancel {
  color: #a03630;
}
.booking-detail__reschedule-note {
  display: block;
  padding-bottom: 14rpx;
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
}
.booking-detail__row {
  display: grid;
  grid-template-columns: 148rpx minmax(0, 1fr);
  gap: 12rpx;
  padding: 20rpx 0;
  overflow-wrap: anywhere;
}
.booking-detail__row + .booking-detail__row {
  border-top: 1px solid var(--brand-line);
}
.booking-detail__store {
  display: grid;
  width: 100%;
  min-height: 44px;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 16rpx;
  align-items: center;
  margin: 4rpx 0 0;
  padding: 8rpx 0;
  background: transparent;
  color: var(--brand-primary);
  font-size: var(--font-size-body);
  line-height: 1.5;
  text-align: left;
}
</style>
