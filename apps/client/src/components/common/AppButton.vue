<!-- 通用按钮：统一品牌外观、禁用和加载状态，并在事件入口阻止重复点击。 -->
<script setup>
const props = defineProps({
  disabled: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
});
const emit = defineEmits(['tap']);

// 只向父页发送一次组件事件；模板阻止原生tap继续冒泡，避免重复导航或重试。
function handleTap() {
  if (props.disabled || props.loading) return;
  emit('tap');
}
</script>

<template>
  <button
    class="app-button"
    :class="{ 'app-button--disabled': disabled || loading }"
    :disabled="disabled || loading"
    :loading="loading"
    :aria-disabled="disabled || loading"
    :aria-busy="loading"
    hover-class="app-button--hover"
    @tap.stop="handleTap"
  >
    <slot />
  </button>
</template>

<style scoped>
.app-button {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 88rpx;
  margin: 0;
  padding: 16rpx 32rpx;
  border-radius: var(--radius-button);
  background: var(--brand-primary);
  color: #fff;
  font-size: var(--font-size-body);
  font-weight: 500;
  line-height: 1.5;
}

.app-button--hover {
  opacity: 0.85;
}

/* 微信组件使用类选择器表达禁用外观，点击限制仍由disabled及事件入口负责。 */
.app-button.app-button--disabled {
  background: var(--brand-disabled);
  color: var(--brand-disabled-text);
  box-shadow: inset 0 0 0 1px var(--brand-button-outline);
}
</style>
