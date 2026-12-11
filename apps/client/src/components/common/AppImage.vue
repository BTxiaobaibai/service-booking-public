<!-- 通用图片：业务图与默认图各自加载，统一失败占位及可选预览。 -->
<script setup>
import { computed, ref, watch } from 'vue';

const props = defineProps({
  src: { type: String, default: '' },
  fallbackSrc: { type: String, default: '' },
  alt: { type: String, default: '' },
  mode: { type: String, default: 'aspectFill' },
  lazyLoad: { type: Boolean, default: false },
  preview: { type: Boolean, default: false },
});
const emit = defineEmits(['load', 'error', 'preview']);
// 两张图各自只记录加载中、成功或失败，不把默认图地址换进业务图节点。
const sourceStatus = ref('loading');
const fallbackStatus = ref('loading');
const sourceLoaded = computed(() => Boolean(props.src) && sourceStatus.value === 'loaded');

// 业务地址变化只重置业务图，默认图地址未变时保留已加载的节点与结果。
function resetSource() {
  sourceStatus.value = 'loading';
}

// 默认地址变化只重置默认图，不影响已经显示的业务图。
function resetFallback() {
  fallbackStatus.value = 'loading';
}

// 节点携带自己的图片地址，用来忽略地址替换后旧节点迟到的加载事件。
function isCurrentImage(event, url) {
  return event?.currentTarget?.dataset?.imageUrl === url;
}

// 当前业务图成功后显示它；默认图仅隐藏，保留节点以便后续继续占位。
function handleLoad(event) {
  if (!isCurrentImage(event, props.src) || sourceStatus.value !== 'loading') return;
  sourceStatus.value = 'loaded';
  emit('load');
}

// 当前业务图失败只报告一次，保留正在显示的默认图，不重新挂载或重试。
function handleError(event) {
  if (!isCurrentImage(event, props.src) || sourceStatus.value === 'failed') return;
  sourceStatus.value = 'failed';
  emit('error');
}

// 默认图独立记录成功，只有已经显示的可用图片才作为预览目标。
function handleFallbackLoad(event) {
  if (!isCurrentImage(event, props.fallbackSrc) || fallbackStatus.value === 'failed') return;
  fallbackStatus.value = 'loaded';
}

// 默认图失败后允许文字占位，仍继续等待业务图，不触发业务错误事件。
function handleFallbackError(event) {
  if (!isCurrentImage(event, props.fallbackSrc)) return;
  fallbackStatus.value = 'failed';
}

// 业务图成功显示后才通知父页预览，由父页选择对应的原图组。
function requestPreview() {
  if (props.preview && sourceLoaded.value) emit('preview');
}

watch(() => props.src, resetSource);
watch(() => props.fallbackSrc, resetFallback);
</script>

<template>
  <view class="app-image" @tap="requestPreview">
    <view
      v-if="!sourceLoaded && (!fallbackSrc || fallbackStatus === 'failed')"
      class="app-image__placeholder"
    >
      <slot name="placeholder">
        <text>{{ alt || '暂无图片' }}</text>
      </slot>
    </view>
    <!-- 默认图保持自己的节点；业务图成功后隐藏它，避免透明图片透出底图。 -->
    <image
      v-if="fallbackSrc && fallbackStatus !== 'failed'"
      :key="'fallback-' + fallbackSrc"
      class="app-image__picture"
      :class="{ 'app-image__picture--hidden': sourceLoaded }"
      :src="fallbackSrc"
      :data-image-url="fallbackSrc"
      :mode="mode"
      :alt="alt"
      @load="handleFallbackLoad"
      @error="handleFallbackError"
    />
    <image
      v-if="src && sourceStatus !== 'failed'"
      :key="'source-' + src"
      class="app-image__picture"
      :class="{ 'app-image__picture--hidden': !sourceLoaded }"
      :src="src"
      :data-image-url="src"
      :mode="mode"
      :alt="alt"
      :lazy-load="lazyLoad"
      webp
      @load="handleLoad"
      @error="handleError"
    />
  </view>
</template>

<style scoped>
.app-image,
.app-image__picture {
  width: 100%;
  height: 100%;
}

.app-image {
  position: relative;
  overflow: hidden;
}

.app-image__picture {
  position: absolute;
  inset: 0;
  display: block;
}

.app-image__picture--hidden {
  opacity: 0;
}

.app-image__placeholder {
  display: flex;
  height: 100%;
  align-items: center;
  justify-content: center;
  padding: 12rpx;
  background: var(--brand-soft);
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
  text-align: center;
}
</style>
