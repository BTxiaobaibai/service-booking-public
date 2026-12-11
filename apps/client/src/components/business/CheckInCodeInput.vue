<!-- 六格签到码：用一个原生数字输入承载输入、退格和粘贴。 -->
<script setup>
import { ref } from 'vue';

const props = defineProps({
  modelValue: { type: String, required: true },
  disabled: { type: Boolean, default: false },
});
const emit = defineEmits(['update:modelValue', 'confirm', 'keyboard']);
const focused = ref(false);

// 将平台输入统一为六位以内的数字字符串，保留开头的零。
function readInput(event) {
  const code = String(event.detail?.value ?? '')
    .replace(/[^0-9]/g, '')
    .slice(0, 6);
  if (code !== props.modelValue) emit('update:modelValue', code);
  return code;
}

// 签到码只把键盘目标高度传给弹层。
function syncKeyboard(event) {
  const height = event.detail?.height;
  if (Number.isFinite(height) && height >= 0) emit('keyboard', height);
}

// 失焦时清除高亮，通知签到卡回到原位。
function blur() {
  focused.value = false;
  emit('keyboard', 0);
}
</script>

<template>
  <view class="check-in-code">
    <view class="check-in-code__cells" aria-hidden="true">
      <text
        v-for="index in 6"
        :key="index"
        class="check-in-code__cell"
        :class="{
          'check-in-code__cell--active': focused && index === modelValue.length + 1,
        }"
      >
        {{ modelValue[index - 1] || '' }}
      </text>
    </view>
    <!-- 原生输入接管键盘和粘贴，数字和当前格状态统一由上面的六格绘制。 -->
    <input
      class="check-in-code__input"
      aria-label="六位签到码"
      type="number"
      inputmode="numeric"
      :value="modelValue"
      :maxlength="6"
      :disabled="disabled"
      :adjust-position="false"
      :always-embed="true"
      :cursor="modelValue.length"
      @input="readInput"
      @focus="focused = true"
      @blur="blur"
      @keyboardheightchange="syncKeyboard"
      @confirm="emit('confirm')"
    />
  </view>
</template>

<style scoped>
.check-in-code {
  position: relative;
}
.check-in-code__cells {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 12rpx;
  pointer-events: none;
}
.check-in-code__cell {
  display: grid;
  height: 94rpx;
  min-height: 44px;
  place-items: center;
  border: 1px solid #cbd9d5;
  border-radius: 12rpx;
  background: #fff;
  color: #182324;
  font-size: var(--font-size-page-title);
  font-variant-numeric: tabular-nums;
  font-weight: 700;
}
.check-in-code__cell--active {
  border-color: #14505d;
  box-shadow: inset 0 0 0 1px #14505d;
}
.check-in-code__input {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  color: transparent;
  caret-color: transparent;
  opacity: 0;
}
</style>
