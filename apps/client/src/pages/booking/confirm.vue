<!-- 预约确认页：核对所选项目和时间，按需补填账号电话，再提交本次预约。 -->
<script setup>
import { computed, ref, watch } from 'vue';
import { onHide, onLoad, onShow } from '@dcloudio/uni-app';
import { createBooking, getBookingTimeSlots } from '../../api/bookings.js';
import { getService } from '../../api/services.js';
import { getStore } from '../../api/store.js';
import BookingTimeSheet from '../../components/business/BookingTimeSheet.vue';
import AppButton from '../../components/common/AppButton.vue';
import PageState from '../../components/common/PageState.vue';
import ProfileTextDialog from '../../components/common/ProfileTextDialog.vue';
import { usePageQuery } from '../../composables/usePageQuery.js';
import { useWechatSession } from '../../stores/wechat-session.js';
import {
  bookingAttempt,
  bookingDates,
  bookingPhoneError,
  bookingRouteId,
  isBookingDate,
  isBookingTimeRange,
} from '../../utils/booking.js';
import { formatServicePrice } from '../../utils/format.js';

defineOptions({ name: 'BookingConfirm' });

const session = useWechatSession();
const serviceId = ref(null);
const selection = ref(null);
const note = ref('');
const showTimes = ref(false);
const showPhone = ref(false);
const phoneDraft = ref('');
const phoneError = ref('');
const phoneHint = ref('');
const feedback = ref('');
const submitting = ref(false);
const openingCreated = ref(false);
const createdId = ref(null);
let attempt = null;
let draftOwner = null;
let accountPrompt = false;

// 项目与门店并行读取，确认页从现有公开接口取得价格、名称及预约开放天数。
const { data, isLoading, errorMessage, load, cancel } = usePageQuery(async () => {
  const [service, store] = await Promise.all([getService(serviceId.value), getStore()]);
  return { data: { service: service.data, store: store.data } };
});

const days = computed(() =>
  showTimes.value ? bookingDates(data.value?.store.booking_days_ahead) : [],
);
const phone = computed(() => session.user?.booking_phone_masked || '');
const lockForm = computed(() => submitting.value || Boolean(createdId.value));
const blockedSlots = new Set([500001, 500002, 500003, 500004, 500005, 500006, 500025]);

// 校验从项目详情传来的公开选时信息。备注和电话号码留在当前页面内存。
onLoad((query) => {
  const id = bookingRouteId(query?.service_id);
  if (!id || !isBookingDate(query?.date) || !isBookingTimeRange(query.start_time, query.end_time))
    return;
  serviceId.value = id;
  selection.value = { date: query.date, start_time: query.start_time, end_time: query.end_time };
});

// 返回个人资料后会话内的脱敏电话自动回显，原选时和备注继续保留。
onShow(() => {
  if (serviceId.value && !data.value) void load();
  if (session.user) session.checkCurrentExpiry();
  else if (session.hasSession) void session.refresh();
});
onHide(cancel);

// 同一账号重登保留草稿；主动退出或换号清掉上一账号留下的私人内容与提交编号。
watch(
  [() => session.user?.id, () => session.sessionEndReason],
  ([owner, reason]) => {
    if (draftOwner !== null && owner !== draftOwner && !(owner == null && reason === 'expired')) {
      note.value = '';
      phoneDraft.value = '';
      showPhone.value = false;
      feedback.value = '';
      attempt = null;
      createdId.value = null;
    }
    if (owner != null || reason !== 'expired') draftOwner = owner ?? null;
  },
  { immediate: true },
);

// 再次选时沿用当前项目，取消不修改原时间。
function loadSlots(date) {
  return getBookingTimeSlots(serviceId.value, date);
}

// 选时卡确认后只修改草稿时间，备注及账号资料仍保留。
function applyTime(value) {
  selection.value = value;
  showTimes.value = false;
  feedback.value = '';
}

// 首次使用需要用户主动登录，过期时复用全局失效提示。
async function ensureAccount() {
  if (session.checkCurrentExpiry()) return false;
  if (session.user) return true;
  if (
    accountPrompt ||
    session.busy ||
    session.needsReauth ||
    session.sessionEndReason === 'unavailable'
  )
    return false;
  accountPrompt = true;
  try {
    const choice = await uni.showModal({
      title: '微信登录',
      content: '登录后可保存联系电话及提交预约。',
      confirmText: '去登录',
    });
    if (choice.confirm && !session.user) {
      const signedIn = await session.continueSignIn();
      if (!signedIn) feedback.value = session.message || '暂时无法登录，请重试。';
    }
    return Boolean(session.user);
  } catch {
    feedback.value = '暂时无法打开登录提示，请重试。';
    return false;
  } finally {
    accountPrompt = false;
  }
}

// 缺少电话时打开共用弹框，保存确认后仍需顾客再次提交。
async function openPhone(fromSubmit = false) {
  if (showPhone.value) return;
  if (!session.user && (!(await ensureAccount()) || phone.value)) return;
  phoneDraft.value = '';
  phoneError.value = '';
  phoneHint.value = fromSubmit ? '请先填写预约联系电话' : '';
  showPhone.value = true;
}

// 已有号码从独立个人资料页修改，当前预约草稿随页面保留。
function openProfile() {
  if (lockForm.value || !session.user) return;
  uni.navigateTo({
    url: '/pages/profile/settings',
    fail: () => uni.showToast({ title: '暂时无法打开个人资料', icon: 'none' }),
  });
}

// 弹框取消只关当前编辑，原预约草稿不动。
function closePhone() {
  if (session.busy === 'save') return;
  showPhone.value = false;
  phoneDraft.value = '';
  phoneError.value = '';
}

// 原生输入和失焦事件均可回传最后的草稿文字。
function updatePhone(event) {
  const value = event.detail?.value;
  if (session.busy === 'save' || typeof value !== 'string' || value === phoneDraft.value) return;
  phoneDraft.value = value;
  phoneError.value = '';
}

// 复用本人资料保存；登录失效期间保留当前弹框草稿，同账号登录后可继续。
async function savePhone() {
  if (session.busy || !session.user) return;
  const value = phoneDraft.value.trim();
  phoneError.value = bookingPhoneError(value);
  if (phoneError.value) return;
  const saved = await session.saveProfile('booking_phone', value);
  if (saved) {
    closePhone();
    feedback.value = '';
    uni.showToast({ title: '联系电话已保存', icon: 'success', duration: 1500 });
  } else if (session.user && showPhone.value) {
    phoneError.value = session.message || '暂时无法保存，请重试。';
  }
}

// 已创建的预约只重试跳转。首个成功提示等跳转回报后再显示，避免切页时被关闭。
async function openCreated(showSuccess = false) {
  const id = createdId.value;
  if (!id || openingCreated.value) return;
  openingCreated.value = true;
  feedback.value = '';
  try {
    await uni.redirectTo({ url: '/pages/booking/detail?booking_id=' + id });
  } catch {
    if (createdId.value === id) feedback.value = '预约已提交，暂时无法打开详情，请重试。';
  } finally {
    openingCreated.value = false;
  }
  if (showSuccess && createdId.value === id) {
    uni.showToast({ title: '预约成功', icon: 'success', duration: 1500 });
  }
}

// 预约受限时用原生弹框展示截止时间，查看门店后仍回到当前草稿。
async function showBookingRestriction(message) {
  const content = message || '当前账号暂时无法线上预约。';
  const owner = session.user?.id;
  try {
    const choice = await uni.showModal({
      title: '暂时无法线上预约',
      content,
      cancelText: '知道了',
      confirmText: '联系门店',
    });
    if (choice.confirm && owner === session.user?.id) {
      uni.navigateTo({
        url: '/pages/store/index',
        fail: () => uni.showToast({ title: '暂时无法打开门店详情', icon: 'none' }),
      });
    }
  } catch {
    feedback.value = content;
  }
}

// 提交只提供项目、门店当地时间、备注和防重编号，由后端读取账号电话号码。
async function submitBooking() {
  if (submitting.value || openingCreated.value || !selection.value || !data.value) return;
  if (createdId.value) {
    await openCreated();
    return;
  }
  if (showPhone.value || showTimes.value || data.value.service.business_type !== 'wellness') return;
  submitting.value = true;
  feedback.value = '';
  let booking;
  try {
    if (!(await ensureAccount())) return;
    if (!phone.value) {
      await openPhone(true);
      return;
    }
    const { date, start_time } = selection.value;
    const body = { service_id: serviceId.value, date, start_time, note: note.value.trim() || null };
    attempt = bookingAttempt(attempt, body);
    booking = await session.runProtectedRequest((token) =>
      createBooking({ ...body, request_id: attempt.requestId }, token),
    );
  } catch (error) {
    if (error.code === 500010) await openPhone(true);
    else if (error.code === 500024) await showBookingRestriction(error.message);
    else {
      feedback.value = error.message || '暂时无法提交预约，请重试。';
      if (blockedSlots.has(error.code)) showTimes.value = true;
    }
    return;
  } finally {
    submitting.value = false;
  }

  if (!booking) return;
  createdId.value = booking.id;
  await openCreated(true);
}
</script>

<template>
  <view class="page-shell page-shell--flush booking-confirm">
    <PageState
      :loading="isLoading"
      :error-message="errorMessage"
      :empty="!data || data.service.business_type !== 'wellness'"
      :empty-message="serviceId ? '该项目暂不可预约' : '请返回项目详情重新选择时间'"
      @retry="load"
    >
      <view v-if="data && selection" class="booking-confirm__body">
        <view class="content-section booking-confirm__summary">
          <text class="booking-confirm__heading">{{ data.service.name }}</text>
          <text
            >{{ formatServicePrice(data.service.price_cent) }} ·
            {{ data.service.duration_minutes }} 分钟</text
          >
        </view>
        <view class="content-section booking-confirm__rows">
          <view class="booking-confirm__row">
            <text class="booking-confirm__label">预约时间</text>
            <view class="booking-confirm__value booking-confirm__value--with-action">
              <text>{{ selection.date }} {{ selection.start_time }}–{{ selection.end_time }}</text>
              <button
                class="booking-confirm__link"
                :disabled="lockForm"
                @tap.stop="showTimes = true"
              >
                改时间
              </button>
            </view>
          </view>
          <view class="booking-confirm__row">
            <text class="booking-confirm__label">联系电话</text>
            <view v-if="phone" class="booking-confirm__value booking-confirm__value--with-action">
              <text>{{ phone }}</text>
              <button class="booking-confirm__link" :disabled="lockForm" @tap.stop="openProfile">
                个人资料 ›
              </button>
            </view>
            <button
              v-else
              class="booking-confirm__link"
              :disabled="lockForm || Boolean(session.busy)"
              @tap.stop="openPhone()"
            >
              未设置 · 添加
            </button>
          </view>
          <view class="booking-confirm__row">
            <text class="booking-confirm__label">门店地址</text>
            <text class="booking-confirm__value">{{ data.store.address || data.store.name }}</text>
          </view>
        </view>
        <view class="content-section">
          <text class="booking-confirm__heading"
            >到店备注 <text class="booking-confirm__hint">选填</text></text
          >
          <textarea
            v-model="note"
            class="booking-confirm__note"
            :maxlength="500"
            :disabled="lockForm"
            placeholder="有需要提前告知门店的事项，可以写在这里"
          />
        </view>
        <view class="booking-confirm__footer">
          <text v-if="feedback" class="booking-confirm__error" role="alert">{{ feedback }}</text>
          <text
            v-else-if="!session.user && session.message"
            class="booking-confirm__error"
            role="alert"
          >
            {{ session.message }}
          </text>
          <text class="booking-confirm__hint">到店线下付款</text>
          <AppButton
            :loading="submitting || openingCreated"
            :disabled="Boolean(session.busy)"
            @tap="submitBooking"
            >{{ createdId ? '查看预约详情' : '提交预约' }}</AppButton
          >
        </view>
      </view>
    </PageState>
    <BookingTimeSheet
      v-if="showTimes"
      :days="days"
      :load-slots="loadSlots"
      :selection="selection"
      :message="feedback"
      @close="showTimes = false"
      @select="applyTime"
    />
    <ProfileTextDialog
      v-if="showPhone && session.user"
      label="预约联系电话"
      placeholder="输入 11 位手机号"
      type="tel"
      :draft="phoneDraft"
      :error="phoneError"
      :hint="phoneHint"
      :busy="Boolean(session.busy)"
      @close="closePhone"
      @change="updatePhone"
      @confirm="savePhone"
    />
  </view>
</template>

<style scoped>
.booking-confirm {
  color: #171d1e;
}
.booking-confirm__body {
  background: var(--brand-catalog-bg);
}
.booking-confirm__summary {
  padding-top: 40rpx;
  padding-bottom: 36rpx;
  background: var(--brand-soft);
}
.booking-confirm__heading {
  display: block;
  margin-bottom: 8rpx;
  font-size: var(--font-size-emphasis);
  font-weight: 650;
}
.booking-confirm__rows {
  padding-top: 0;
  padding-bottom: 0;
}
.booking-confirm__row {
  display: flex;
  min-height: 92rpx;
  align-items: center;
  justify-content: space-between;
  gap: 24rpx;
  padding: 14rpx 0;
}
.booking-confirm__row + .booking-confirm__row {
  border-top: 1px solid var(--brand-line);
}
.booking-confirm__label {
  flex: 0 0 auto;
}
.booking-confirm__value {
  min-width: 0;
  overflow-wrap: anywhere;
  text-align: right;
}
/* 行内文字和操作按钮共用一条中线，避免受按钮文字基线的影响。 */
.booking-confirm__value--with-action {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8rpx;
}
.booking-confirm__link {
  display: inline-flex;
  min-height: 44px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  margin: 0;
  padding: 0 12rpx;
  background: transparent;
  color: var(--brand-primary);
  font-size: var(--font-size-body);
  line-height: 1.4;
  white-space: nowrap;
}
.booking-confirm__note {
  box-sizing: border-box;
  width: 100%;
  height: 152rpx;
  padding: 16rpx;
  border: 1px solid var(--brand-line);
  border-radius: var(--radius-button);
  background: #fff;
  font-size: var(--font-size-body);
}
.booking-confirm__footer {
  display: grid;
  gap: 14rpx;
  padding: 20rpx var(--page-gutter) calc(28rpx + env(safe-area-inset-bottom));
  border-top: 1px solid var(--brand-line);
}
.booking-confirm__hint {
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
}
.booking-confirm__error {
  color: #812e27;
}
</style>
