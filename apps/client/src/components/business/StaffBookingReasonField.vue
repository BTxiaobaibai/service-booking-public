<!-- 运营预约更正与限制解除共用的内部原因输入。 -->
<script setup>
import { computed } from 'vue';

const props = defineProps({
  modelValue: { type: String, required: true },
  label: { type: String, required: true },
  busy: { type: Boolean, default: false },
  ready: { type: Boolean, default: true },
  showCancel: { type: Boolean, default: false },
  error: { type: String, default: '' },
});
const emit = defineEmits(['update:modelValue', 'keyboard', 'cancel', 'confirm']);

// 使用平台文本框的 v-model，H5 和微信编译后都同步输入值。
const input = computed({
  get: () => props.modelValue,
  set: (value) => emit('update:modelValue', value),
});
const canContinue = computed(() => props.ready && !props.busy && Boolean(input.value.trim()));

// 键盘打开时直接提交原生表单，优先使用事件里的最终文字。
function submitReason(event) {
  const reason = event.detail?.value?.reason ?? input.value;
  if (!props.ready || props.busy || !reason.trim()) return;
  emit('confirm', reason);
}

// 根据原生输入框上报的高度移动整张原因卡。
function updateKeyboard(event) {
  const height = event.detail?.height;
  if (Number.isFinite(height) && height >= 0) emit('keyboard', height);
}
</script>

<template>
  <form class="staff-reason" @submit="submitReason">
    <view class="staff-reason__field">
      <text class="staff-reason__label"
        >{{ label }} <text class="staff-reason__required">必填</text></text
      >
      <textarea
        v-model="input"
        class="staff-reason__input"
        name="reason"
        :aria-label="label"
        placeholder="填写内部处理依据"
        :maxlength="500"
        :disabled="busy"
        :adjust-position="false"
        :fixed="true"
        :show-confirm-bar="false"
        :hold-keyboard="true"
        @focus="updateKeyboard"
        @keyboardheightchange="updateKeyboard"
        @blur="emit('keyboard', 0)"
      />
      <text v-if="error" class="staff-reason__error" role="alert">{{ error }}</text>
    </view>
    <view class="staff-reason__footer">
      <button
        v-if="showCancel"
        class="staff-reason__cancel"
        :disabled="busy"
        @tap.stop="emit('cancel')"
      >
        取消
      </button>
      <button
        class="staff-reason__submit"
        :class="{ 'staff-reason__submit--disabled': !canContinue }"
        form-type="submit"
        :disabled="!canContinue"
        :aria-disabled="!canContinue"
        :loading="busy"
      >
        继续
      </button>
    </view>
  </form>
</template>

<style scoped>
.staff-reason {
  flex-shrink: 0;
}
.staff-reason__field {
  padding: 8rpx 32rpx 16rpx;
}
.staff-reason__label {
  font-size: var(--font-size-body);
  font-weight: 650;
}
.staff-reason__required {
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
  font-weight: 400;
}
.staff-reason__input {
  box-sizing: border-box;
  width: 100%;
  height: clamp(48px, 15vw, 76px);
  margin-top: 10rpx;
  padding: 14rpx;
  border: 1px solid var(--brand-button-outline);
  border-radius: var(--radius-button);
  background: #fff;
  font-size: var(--font-size-body);
}
.staff-reason__error {
  display: block;
  margin-top: 8rpx;
  color: #8b352e;
  font-size: var(--font-size-caption);
}
.staff-reason__footer {
  display: flex;
  justify-content: flex-end;
  gap: 16rpx;
  padding: 16rpx 32rpx max(16rpx, env(safe-area-inset-bottom, 0px));
  border-top: 1px solid var(--brand-line);
}
.staff-reason__cancel,
.staff-reason__submit {
  display: flex;
  min-height: 44px;
  align-items: center;
  justify-content: center;
  margin: 0;
  padding: 8rpx 24rpx;
  border-radius: var(--radius-button);
  font-size: var(--font-size-body);
  line-height: 1.4;
}
.staff-reason__cancel {
  flex: 0.65;
  border: 1px solid var(--brand-button-outline);
  background: #fffefa;
  color: var(--brand-primary);
}
.staff-reason__submit {
  flex: 1;
  background: var(--brand-primary);
  color: #fff;
}
.staff-reason__submit--disabled {
  background: var(--brand-disabled);
  color: var(--brand-disabled-text);
  box-shadow: inset 0 0 0 1px var(--brand-button-outline);
}
.staff-reason__cancel::after,
.staff-reason__submit::after {
  border: 0;
}
</style>
