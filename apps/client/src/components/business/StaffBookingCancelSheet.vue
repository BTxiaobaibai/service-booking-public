<!-- 门店取消底部卡：联系顾客后填写原因并记录告知结果。 -->
<script setup>
import { computed, ref } from 'vue';
import AppBottomSheet from '../common/AppBottomSheet.vue';

const props = defineProps({
  serviceName: { type: String, required: true },
  timeLabel: { type: String, required: true },
  phone: { type: String, default: '' },
  busy: { type: Boolean, default: false },
  error: { type: String, default: '' },
});
const emit = defineEmits(['close', 'call', 'confirm']);
const options = [
  { value: 'notified', label: '已通知', description: '顾客已知悉' },
  { value: 'pending', label: '待告知', description: '暂未联系上' },
];
const sheet = ref(null);
const reason = ref('');
const notificationStatus = ref('');
const keyboardHeight = ref(0);
const trimmedReason = computed(() => reason.value.trim());
const reasonLength = computed(() => [...trimmedReason.value].length);
const canSubmit = computed(
  () =>
    !props.busy &&
    !sheet.value?.closing &&
    reasonLength.value > 0 &&
    reasonLength.value <= 500 &&
    options.some((option) => option.value === notificationStatus.value),
);

// 关闭时沿用公共底部卡的退场动画，直到动画结束才卸载表单。
function dismiss() {
  sheet.value?.dismiss();
}

// 跟随键盘高度保持输入可见，退场时由公共底部卡保留原位置。
function syncKeyboard(event) {
  const height = event?.detail?.height;
  if (!sheet.value?.closing && Number.isFinite(height) && height >= 0) {
    keyboardHeight.value = height;
  }
}

// 校验通过后只提交现有接口要求的取消原因和告知结果。
function confirm() {
  if (!canSubmit.value) return;
  emit('confirm', {
    cancellation_reason: trimmedReason.value,
    customer_notification_status: notificationStatus.value,
  });
}

defineExpose({ dismiss });
</script>

<template>
  <AppBottomSheet
    ref="sheet"
    title="取消预约"
    close-label="×"
    :busy="busy"
    :bottom-inset="keyboardHeight"
    @close="emit('close')"
  >
    <scroll-view
      class="staff-cancel__body"
      scroll-y
      :show-scrollbar="false"
      :scroll-with-animation="keyboardHeight > 0"
      :scroll-into-view="keyboardHeight ? 'staff-cancel-reason' : ''"
    >
      <view class="staff-cancel__content">
        <view class="staff-cancel__summary">
          <text class="staff-cancel__heading">{{ serviceName }}</text>
          <text class="staff-cancel__caption">{{ timeLabel }}</text>
        </view>
        <view class="staff-cancel__contact">
          <view>
            <text class="staff-cancel__caption">请先尝试联系顾客</text>
            <text class="staff-cancel__heading">{{ phone || '无联系电话' }}</text>
          </view>
          <button v-if="phone" class="staff-cancel__back" :disabled="busy" @tap.stop="emit('call')">
            拨打电话
          </button>
        </view>
        <view id="staff-cancel-reason" class="staff-cancel__reason">
          <text class="staff-cancel__heading">取消原因</text>
          <textarea
            v-model="reason"
            class="staff-cancel__input"
            placeholder="填写取消原因，顾客可在预约详情中看到"
            aria-label="取消原因"
            :maxlength="500"
            :disabled="busy"
            :adjust-position="false"
            @keyboardheightchange="syncKeyboard"
            @blur="keyboardHeight = 0"
          />
        </view>
        <text class="staff-cancel__heading">告知结果</text>
        <radio-group aria-label="告知结果" @change="notificationStatus = $event.detail.value">
          <label v-for="option in options" :key="option.value" class="staff-cancel__choice">
            <view>
              <text>{{ option.label }}</text>
              <text class="staff-cancel__caption">{{ option.description }}</text>
            </view>
            <radio
              :value="option.value"
              :checked="option.value === notificationStatus"
              :disabled="busy"
              :aria-label="option.label"
              color="#14505d"
            />
          </label>
        </radio-group>
        <text v-if="error" class="staff-cancel__error" role="alert">{{ error }}</text>
      </view>
    </scroll-view>
    <view class="staff-cancel__footer">
      <button class="staff-cancel__back" :disabled="busy" @tap.stop="dismiss">返回</button>
      <button
        class="staff-cancel__confirm"
        :class="{ 'staff-cancel__confirm--disabled': !canSubmit }"
        :disabled="!canSubmit"
        :loading="busy"
        :aria-disabled="!canSubmit"
        :aria-busy="busy"
        @tap.stop="confirm"
      >
        确认取消
      </button>
    </view>
  </AppBottomSheet>
</template>

<style scoped>
.staff-cancel__body {
  min-height: 0;
  max-height: 68vh;
  flex: 0 1 auto;
}
.staff-cancel__content {
  padding: 0 32rpx 20rpx;
  font-size: var(--font-size-body);
}
.staff-cancel__summary,
.staff-cancel__contact,
.staff-cancel__choice {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8rpx 20rpx;
}
.staff-cancel__summary {
  flex-wrap: wrap;
  padding-bottom: 18rpx;
  border-bottom: 1px solid var(--brand-line);
}
.staff-cancel__heading,
.staff-cancel__caption {
  display: block;
  overflow-wrap: anywhere;
}
.staff-cancel__heading {
  font-weight: 650;
}
.staff-cancel__caption {
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
}
.staff-cancel__contact {
  margin: 20rpx 0;
  padding: 12rpx 18rpx;
  border-radius: var(--radius-button);
  background: #e8f0ef;
}
.staff-cancel__contact .staff-cancel__heading {
  margin-top: 4rpx;
}
.staff-cancel__reason {
  margin-bottom: 20rpx;
}
.staff-cancel__input {
  box-sizing: border-box;
  width: 100%;
  height: 140rpx;
  margin-top: 10rpx;
  padding: 14rpx;
  border: 1px solid var(--brand-line);
  border-radius: var(--radius-button);
  background: #fff;
}
.staff-cancel__choice {
  min-height: 44px;
  padding: 6rpx 2rpx;
  border-bottom: 1px solid var(--brand-line);
}
.staff-cancel__error {
  display: block;
  margin-top: 12rpx;
  color: #8b352e;
}
.staff-cancel__footer {
  display: flex;
  flex-shrink: 0;
  gap: 16rpx;
  padding: 16rpx 32rpx max(16rpx, env(safe-area-inset-bottom, 0px));
  border-top: 1px solid var(--brand-line);
}
.staff-cancel__back,
.staff-cancel__confirm {
  display: flex;
  min-height: 44px;
  align-items: center;
  justify-content: center;
  margin: 0;
  padding: 10rpx 20rpx;
  border-radius: var(--radius-button);
  font-size: var(--font-size-body);
  line-height: 1.4;
}
.staff-cancel__footer .staff-cancel__back,
.staff-cancel__confirm {
  flex: 1;
}
.staff-cancel__back {
  border: 1px solid var(--brand-button-outline);
  background: #fffefa;
  color: var(--brand-primary);
}
.staff-cancel__confirm {
  background: #9e352d;
  color: #fff;
}
.staff-cancel__confirm--disabled {
  background: var(--brand-disabled);
  color: var(--brand-disabled-text);
  box-shadow: inset 0 0 0 1px var(--brand-button-outline);
}
</style>
