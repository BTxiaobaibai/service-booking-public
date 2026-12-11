<!-- 通用页面状态：显示加载、错误、空内容及重试，把页面状态与具体业务内容解耦。 -->
<script setup>
import AppButton from './AppButton.vue';

defineProps({
  loading: { type: Boolean, default: false },
  errorMessage: { type: String, default: '' },
  empty: { type: Boolean, default: false },
  emptyMessage: { type: String, default: '暂无内容' },
});
const emit = defineEmits(['retry']);

// 通知父页面重试：请求和状态仍由页面所属查询逻辑管理。
function retry() {
  emit('retry');
}
</script>

<template>
  <view v-if="loading" role="status" aria-live="polite" aria-label="正在加载">
    <slot name="loading">
      <view class="page-state">
        <view class="page-state__spinner" />
        <text class="page-state__title">正在加载</text>
        <text class="page-state__message">请稍候</text>
      </view>
    </slot>
  </view>
  <view v-else-if="errorMessage" class="page-state" role="alert">
    <text class="page-state__title">暂时无法加载</text>
    <text class="page-state__message">{{ errorMessage }}</text>
    <view class="page-state__action">
      <AppButton @tap="retry">重新加载</AppButton>
    </view>
  </view>
  <view v-else-if="empty" class="page-state" role="status">
    <text class="page-state__title">{{ emptyMessage }}</text>
  </view>
  <slot v-else />
</template>

<style scoped>
.page-state {
  display: flex;
  min-height: 360rpx;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 48rpx 32rpx;
  text-align: center;
}

.page-state__title {
  font-size: var(--font-size-emphasis);
  font-weight: 500;
}

.page-state__message {
  margin-top: 16rpx;
  color: var(--brand-muted);
  font-size: var(--font-size-body);
  line-height: 1.7;
  overflow-wrap: anywhere;
}

.page-state__action {
  width: 240rpx;
  max-width: 100%;
  margin-top: 32rpx;
}

.page-state__spinner {
  width: 36rpx;
  height: 36rpx;
  margin-bottom: 24rpx;
  border: 4rpx solid var(--brand-soft);
  border-top-color: var(--brand-primary);
  border-radius: 50%;
  animation: page-spin 0.9s linear infinite;
}

@keyframes page-spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
