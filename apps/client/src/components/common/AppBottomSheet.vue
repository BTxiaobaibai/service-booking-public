<!-- 通用底部卡：共享遮罩、进出场动效、关闭时序及底部安全区布局。 -->
<script setup>
import { onBeforeUnmount, ref } from 'vue';

const props = defineProps({
  title: { type: String, required: true },
  height: { type: String, default: 'auto' },
  bottomInset: { type: Number, default: 0 },
  fitKeyboard: { type: Boolean, default: false },
  busy: { type: Boolean, default: false },
  closeLabel: { type: String, default: '关闭' },
});
const emit = defineEmits(['close']);
const closing = ref(false);
const durationMs = 220;
let closeTimer;
let closingBottomInset = 0;

// 底部卡在动画完成后通知父页卸载，微信未上报结束事件时使用短计时兜底。
function finishClose() {
  if (closeTimer === undefined) return;
  clearTimeout(closeTimer);
  closeTimer = undefined;
  emit('close');
}

// 开始退场，直到动画完成都保留遮罩，防止点击穿透到后面的页面。
function dismiss() {
  if (closing.value) return;
  // 关闭时保留键盘收起前的位置，让底部卡只有一次退场位移。
  closingBottomInset = props.bottomInset;
  closing.value = true;
  closeTimer = setTimeout(finishClose, durationMs + 80);
  if (closingBottomInset > 0) uni.hideKeyboard?.();
}

// 等待写请求时锁住手动退出，父页仍可在收到结果后主动收卡。
function requestClose() {
  if (!props.busy) dismiss();
}

defineExpose({ dismiss, closing });

// 页面卸载时清除尚未触发的退场回调。
onBeforeUnmount(() => clearTimeout(closeTimer));
</script>

<template>
  <view
    class="bottom-sheet"
    :class="{ 'bottom-sheet--closing': closing }"
    :style="{
      '--bottom-sheet-duration': durationMs + 'ms',
      '--bottom-sheet-inset': (closing ? closingBottomInset : bottomInset) + 'px',
      '--bottom-sheet-max-height':
        fitKeyboard && (closing ? closingBottomInset : bottomInset) > 0
          ? 'calc(100% - 8px)'
          : '88%',
    }"
  >
    <view
      class="bottom-sheet__backdrop"
      @tap.stop="requestClose"
      @touchmove.stop.prevent
      @animationend.stop="finishClose"
    />
    <view
      class="bottom-sheet__panel"
      :style="{ height }"
      role="dialog"
      aria-modal="true"
      :aria-label="title"
    >
      <view class="bottom-sheet__header">
        <text class="bottom-sheet__title">{{ title }}</text>
        <button
          class="bottom-sheet__close"
          :class="{ 'bottom-sheet__close--icon': closeLabel === '×' }"
          :disabled="busy"
          aria-label="关闭"
          @tap.stop="requestClose"
        >
          {{ closeLabel }}
        </button>
      </view>
      <slot />
    </view>
  </view>
</template>

<style scoped>
.bottom-sheet {
  position: fixed;
  z-index: 19;
  inset: 0;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  overflow: hidden;
}
.bottom-sheet__backdrop {
  position: absolute;
  inset: 0;
  background: rgba(9, 47, 59, 0.38);
}
.bottom-sheet__panel {
  position: relative;
  display: flex;
  width: 100%;
  max-width: 600px;
  max-height: calc(var(--bottom-sheet-max-height) - var(--bottom-sheet-inset));
  flex-direction: column;
  overflow: hidden;
  margin-bottom: var(--bottom-sheet-inset);
  border-radius: 32rpx 32rpx 0 0;
  background: var(--brand-catalog-bg);
  color: #171d1e;
  animation: bottom-sheet-enter var(--bottom-sheet-duration) ease-out both;
  transition:
    margin-bottom var(--keyboard-offset-motion),
    max-height var(--keyboard-offset-motion);
}
.bottom-sheet--closing .bottom-sheet__panel {
  pointer-events: none;
  animation: bottom-sheet-exit var(--bottom-sheet-duration) ease-in both;
}
.bottom-sheet--closing .bottom-sheet__backdrop {
  animation: bottom-sheet-fade-out var(--bottom-sheet-duration) ease-in both;
}
.bottom-sheet__header {
  display: flex;
  min-height: 96rpx;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  padding: 12rpx 30rpx 12rpx 36rpx;
}
.bottom-sheet__title {
  font-size: var(--font-size-section-title);
  font-weight: 650;
}
.bottom-sheet__close {
  display: flex;
  min-width: 44px;
  align-items: center;
  justify-content: center;
  margin: 0;
  padding: 14rpx;
  background: transparent;
  color: #252c2d;
  font-size: var(--font-size-body);
  line-height: 1.4;
}
.bottom-sheet__close--icon {
  min-height: 44px;
  font-size: var(--font-size-page-title);
  line-height: 1;
}
@keyframes bottom-sheet-enter {
  from {
    transform: translateY(100%);
  }
  to {
    transform: none;
  }
}
@keyframes bottom-sheet-exit {
  to {
    transform: translateY(calc(100% + var(--bottom-sheet-inset)));
  }
}
@keyframes bottom-sheet-fade-out {
  to {
    opacity: 0;
  }
}
@media (prefers-reduced-motion: reduce) {
  .bottom-sheet__panel {
    transition: none;
  }
  .bottom-sheet__panel,
  .bottom-sheet--closing .bottom-sheet__panel,
  .bottom-sheet--closing .bottom-sheet__backdrop {
    animation: none;
  }
  .bottom-sheet--closing .bottom-sheet__panel {
    transform: translateY(calc(100% + var(--bottom-sheet-inset)));
  }
  .bottom-sheet--closing .bottom-sheet__backdrop {
    opacity: 0;
  }
}
</style>
