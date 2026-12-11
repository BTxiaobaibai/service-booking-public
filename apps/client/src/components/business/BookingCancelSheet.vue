<!-- 取消预约确认卡：先展示后果，再收集顾客选择和补充说明。 -->
<script setup>
import { computed, ref } from 'vue';
import AppBottomSheet from '../common/AppBottomSheet.vue';

const props = defineProps({
  serviceName: { type: String, required: true },
  timeLabel: { type: String, required: true },
  preview: { type: Object, default: null },
  loading: { type: Boolean, default: false },
  submitting: { type: Boolean, default: false },
  message: { type: String, default: '' },
});
const emit = defineEmits(['close', 'retry', 'confirm']);
const reasons = [
  { value: 'unexpected_event', label: '临时有事' },
  { value: 'plan_changed', label: '计划变化' },
  { value: 'wrong_time_or_service', label: '选错时间或项目' },
  { value: 'other', label: '其他' },
];
const sheet = ref(null);
const reason = ref('');
const note = ref('');
const keyboardHeight = ref(0);
const closing = computed(() => sheet.value?.closing);
const restrictionDays = computed(() => props.preview?.restriction_days_if_cancelled);
const impactTitle = computed(() =>
  restrictionDays.value
    ? '本次取消将限制预约 ' + restrictionDays.value + ' 天'
    : '本次属于临期取消',
);
const canSubmit = computed(
  () => props.preview && !props.loading && !props.submitting && !closing.value && reason.value,
);

// 关闭或提交成功时复用选时卡的退场动作，提交中仅允许父页主动关闭。
function dismiss() {
  sheet.value?.dismiss();
}

// 顾客放弃取消时退出确认卡，仍在途的提交需要等结果。
function goBack() {
  if (!props.submitting) dismiss();
}

// 改选原因时清掉仅允许随「其他」提交的补充说明。
function selectReason(event) {
  if (props.submitting) return;
  reason.value = event.detail.value;
  if (reason.value !== 'other') note.value = '';
}

// 补充说明聚焦时抬高底部卡，让输入区域留在键盘上方。
function syncKeyboard(event) {
  const height = event.detail?.height;
  if (!closing.value && Number.isFinite(height) && height >= 0) keyboardHeight.value = height;
}

// 补充说明失焦后让取消卡回落，退出中的卡片保留原位置。
function blurNote() {
  if (!closing.value) keyboardHeight.value = 0;
}

// 只提交本次真正看到的预览后果，后端在事务中再校验。
function confirm() {
  if (!canSubmit.value) return;
  emit('confirm', {
    cancellation_reason: reason.value,
    cancellation_note: reason.value === 'other' ? note.value.trim() || null : null,
    accept_late_cancel: props.preview.is_late_cancel,
    accepted_restriction_days: restrictionDays.value,
  });
}

defineExpose({ dismiss, closing });
</script>

<template>
  <AppBottomSheet
    ref="sheet"
    title="取消预约"
    close-label="×"
    :busy="submitting"
    :bottom-inset="keyboardHeight"
    @close="emit('close')"
  >
    <scroll-view
      class="booking-cancel__body"
      scroll-y
      :show-scrollbar="false"
      :scroll-with-animation="keyboardHeight > 0"
      :scroll-into-view="keyboardHeight ? 'cancel-note-anchor' : ''"
    >
      <view class="booking-cancel__content">
        <view class="booking-cancel__summary">
          <text class="booking-cancel__service">{{ serviceName }}</text>
          <text class="booking-cancel__time">{{ timeLabel }}</text>
        </view>

        <text v-if="loading" class="booking-cancel__hint" role="status">正在核对取消规则…</text>
        <view v-else-if="!preview" role="alert">
          <text class="booking-cancel__error">{{ message }}</text>
          <button class="booking-cancel__retry" @tap.stop="emit('retry')">重新查询</button>
        </view>

        <template v-else>
          <view
            v-if="preview.is_late_cancel"
            class="booking-cancel__impact"
            :class="{ 'booking-cancel__impact--restriction': restrictionDays }"
          >
            <text class="booking-cancel__impact-icon" aria-hidden="true">!</text>
            <view>
              <text class="booking-cancel__impact-title">{{ impactTitle }}</text>
              <text class="booking-cancel__impact-copy">
                近 {{ preview.booking_violation_window_days }} 天已有
                {{ preview.booking_violation_count_in_window }} 次违规，本次取消后累计
                {{ preview.booking_violation_count_in_window + 1 }} 次。
              </text>
            </view>
          </view>
          <text v-else class="booking-cancel__normal-tip">如需取消，建议尽量提前一天。</text>
          <text v-if="message" class="booking-cancel__error" role="status">{{ message }}</text>

          <view class="booking-cancel__reason-heading">
            <text>取消原因</text><text class="booking-cancel__hint">必选</text>
          </view>
          <radio-group class="booking-cancel__reasons" aria-label="取消原因" @change="selectReason">
            <label
              v-for="option in reasons"
              :key="option.value"
              class="booking-cancel__reason"
              :class="{ 'booking-cancel__reason--checked': option.value === reason }"
            >
              <text>{{ option.label }}</text>
              <radio
                class="booking-cancel__radio"
                :value="option.value"
                :checked="option.value === reason"
                :disabled="submitting"
                color="#14505d"
                :aria-label="option.label"
              />
            </label>
          </radio-group>
          <view v-if="reason === 'other'" id="cancel-note-anchor" class="booking-cancel__note">
            <view class="booking-cancel__reason-heading">
              <text>补充说明</text><text class="booking-cancel__hint">选填</text>
            </view>
            <textarea
              v-model="note"
              class="booking-cancel__input"
              placeholder="可补充取消原因"
              aria-label="补充说明"
              :maxlength="300"
              :disabled="submitting"
              :adjust-position="false"
              @keyboardheightchange="syncKeyboard"
              @blur="blurNote"
            />
          </view>
        </template>
      </view>
    </scroll-view>
    <view class="booking-cancel__footer">
      <button
        class="booking-cancel__back"
        :class="{ 'booking-cancel__back--disabled': submitting }"
        :disabled="submitting"
        @tap.stop="goBack"
      >
        暂不取消
      </button>
      <button
        class="booking-cancel__confirm"
        :class="{ 'booking-cancel__confirm--disabled': !canSubmit }"
        :disabled="!canSubmit"
        :loading="submitting"
        @tap.stop="confirm"
      >
        {{ submitting ? '正在取消' : preview?.is_late_cancel ? '仍要取消' : '确认取消' }}
      </button>
    </view>
  </AppBottomSheet>
</template>

<style scoped>
.booking-cancel__body {
  min-height: 0;
  max-height: 68vh;
  flex: 0 1 auto;
}
.booking-cancel__content {
  padding: 0 36rpx 24rpx;
  overscroll-behavior: contain;
}
.booking-cancel__summary {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: baseline;
  gap: 4rpx 16rpx;
  padding: 0 0 18rpx;
  border-bottom: 1px solid var(--brand-line);
}
.booking-cancel__service {
  font-weight: 650;
  overflow-wrap: anywhere;
}
.booking-cancel__time,
.booking-cancel__hint,
.booking-cancel__normal-tip {
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
}
.booking-cancel__summary + .booking-cancel__hint {
  display: block;
  margin-top: 18rpx;
}
.booking-cancel__normal-tip {
  display: block;
  margin-top: 12rpx;
}
.booking-cancel__impact {
  display: flex;
  align-items: flex-start;
  gap: 14rpx;
  margin-top: 18rpx;
  padding: 16rpx;
  border-radius: var(--radius-button);
  background: #fbf0dd;
  color: #763f19;
}
.booking-cancel__impact--restriction {
  background: #fbebe7;
  color: #8f3029;
}
.booking-cancel__impact-icon {
  display: flex;
  width: 30rpx;
  height: 30rpx;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  margin-top: 3rpx;
  border: 1px solid currentColor;
  border-radius: 50%;
  font-size: var(--font-size-caption);
  line-height: 1;
}
.booking-cancel__impact-title,
.booking-cancel__impact-copy {
  display: block;
}
.booking-cancel__impact-title {
  font-weight: 650;
}
.booking-cancel__impact-copy {
  margin-top: 4rpx;
  font-size: var(--font-size-caption);
}
.booking-cancel__reason-heading {
  display: flex;
  align-items: baseline;
  gap: 12rpx;
  margin: 20rpx 0 4rpx;
  font-weight: 650;
}
.booking-cancel__hint {
  font-weight: 400;
}
.booking-cancel__reasons {
  display: block;
  overflow: hidden;
  border: 1px solid var(--brand-line);
  border-radius: var(--radius-button);
  background: #fffefa;
}
.booking-cancel__reason {
  display: flex;
  min-height: 44px;
  justify-content: space-between;
  align-items: center;
  gap: 16rpx;
  padding: 0 16rpx;
}
.booking-cancel__reason + .booking-cancel__reason {
  border-top: 1px solid var(--brand-line);
}
.booking-cancel__radio {
  transform: scale(0.8);
  transform-origin: right center;
}
.booking-cancel__reason--checked {
  background: var(--brand-soft);
  font-weight: 650;
}
.booking-cancel__input {
  box-sizing: border-box;
  display: block;
  width: 100%;
  height: 134rpx;
  margin-top: 8rpx;
  padding: 14rpx 16rpx;
  border: 1px solid var(--brand-line);
  border-radius: var(--radius-button);
  background: #fffefa;
  font-size: var(--font-size-body);
  line-height: 1.45;
}
.booking-cancel__error {
  display: block;
  margin-top: 14rpx;
  color: #8f3029;
  font-size: var(--font-size-caption);
  overflow-wrap: anywhere;
}
.booking-cancel__retry {
  margin: 8rpx 0 0;
  padding: 12rpx 0;
  background: transparent;
  color: var(--brand-primary);
  font-size: var(--font-size-body);
  text-align: left;
}
.booking-cancel__footer {
  display: grid;
  flex-shrink: 0;
  grid-template-columns: 1fr 1.18fr;
  gap: 16rpx;
  padding: 16rpx 36rpx calc(20rpx + env(safe-area-inset-bottom));
  border-top: 1px solid var(--brand-line);
}
.booking-cancel__back,
.booking-cancel__confirm {
  display: flex;
  min-height: 44px;
  align-items: center;
  justify-content: center;
  margin: 0;
  padding: 12rpx;
  border: 1px solid var(--brand-button-outline);
  border-radius: var(--radius-button);
  background: #fffefa;
  color: #171d1e;
  font-size: var(--font-size-body);
  font-weight: 650;
  line-height: 1.4;
}
.booking-cancel__confirm {
  border-color: transparent;
  background: #a03630;
  color: #fff;
}
.booking-cancel__back.booking-cancel__back--disabled {
  background: var(--brand-disabled);
  color: var(--brand-disabled-text);
}
.booking-cancel__confirm.booking-cancel__confirm--disabled {
  border-color: var(--brand-danger-disabled-outline);
  background: var(--brand-danger-disabled-background);
  color: var(--brand-danger-disabled-text);
}
</style>
