<!-- 更正误标爽约：确认实际结果并记录内部依据。 -->
<script setup>
import { computed, ref } from 'vue';
import AppBottomSheet from '../common/AppBottomSheet.vue';
import StaffBookingReasonField from './StaffBookingReasonField.vue';

const props = defineProps({
  busy: { type: Boolean, default: false },
  error: { type: String, default: '' },
});
const emit = defineEmits(['close', 'edit', 'confirm']);
const choices = [
  { value: 'completed', label: '已完成' },
  { value: 'cancelled', label: '已取消' },
];
const sheet = ref(null);
const status = ref('');
const reason = ref('');
const keyboardHeight = ref(0);
const canContinue = computed(
  () => !sheet.value?.closing && choices.some((item) => item.value === status.value),
);

// 更换结果时清除上次提交的错误。
function selectStatus(event) {
  status.value = event.detail.value;
  emit('edit');
}

// 使用单一输入处理器，避免微信产物重复绑定更新事件。
function editReason(value) {
  reason.value = value;
  emit('edit');
}

// 选择实际结果并填好原因后，交给详情页做二次确认。
function proceed(value) {
  if (props.busy || !canContinue.value) return;
  reason.value = value;
  emit('confirm', { corrected_status: status.value, reason: value.trim() });
}

defineExpose({ dismiss: () => sheet.value?.dismiss() });
</script>

<template>
  <AppBottomSheet
    ref="sheet"
    title="更正爽约"
    close-label="×"
    :busy="busy"
    :bottom-inset="keyboardHeight"
    fit-keyboard
    @close="emit('close')"
  >
    <scroll-view class="correction__body" scroll-y :show-scrollbar="false">
      <view class="correction__content">
        <text class="correction__caption">请按顾客实际情况选择结果，更正原因仅供门店查看。</text>
        <radio-group aria-label="实际预约结果" @change="selectStatus">
          <label v-for="choice in choices" :key="choice.value" class="correction__row">
            <text>{{ choice.label }}</text>
            <radio
              :value="choice.value"
              :checked="status === choice.value"
              :disabled="busy"
              color="#14505d"
            />
          </label>
        </radio-group>
      </view>
    </scroll-view>
    <StaffBookingReasonField
      :model-value="reason"
      label="更正原因"
      :busy="busy"
      :ready="canContinue"
      :error="error"
      @update:model-value="editReason"
      @keyboard="keyboardHeight = $event"
      @confirm="proceed"
    />
  </AppBottomSheet>
</template>

<style scoped>
.correction__body {
  min-height: 0;
  max-height: 64vh;
  flex: 0 1 auto;
}
.correction__content {
  padding: 0 32rpx 20rpx;
  font-size: var(--font-size-body);
}
.correction__caption {
  color: var(--brand-muted);
}
.correction__row {
  display: flex;
  min-height: 44px;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid var(--brand-line);
}
</style>
