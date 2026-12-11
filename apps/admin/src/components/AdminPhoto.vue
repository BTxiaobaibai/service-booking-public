<!-- 后台图片回显：缩略图与点开查看共用同一份展示图。 -->
<script setup>
import { computed } from 'vue';
import { imagePreviewUrl } from '../utils/image-previews.js';

const props = defineProps({
  photo: { type: Object, default: null },
  gallery: { type: Array, default: null },
  enlarge: Boolean,
  alt: { type: String, default: '' },
  fallback: { type: String, default: '图片暂不可用' },
});
const src = computed(() => imagePreviewUrl(props.photo));
const previewUrls = computed(() => {
  if (!props.enlarge || !src.value) return [];
  return (props.gallery || [props.photo]).map(imagePreviewUrl).filter(Boolean);
});
const initialIndex = computed(() => Math.max(0, previewUrls.value.indexOf(src.value)));
</script>

<template>
  <ElImage
    :src="src"
    :alt="alt"
    :preview-src-list="previewUrls"
    :initial-index="initialIndex"
    fit="cover"
    preview-teleported
  >
    <template #placeholder>
      <span v-if="!src" class="photo-fallback">{{ fallback }}</span>
    </template>
    <template #error
      ><span class="photo-fallback">{{ fallback }}</span></template
    >
  </ElImage>
</template>

<style scoped lang="scss">
.photo-fallback {
  display: flex;
  min-height: 100%;
  align-items: center;
  justify-content: center;
  color: var(--brand-muted);
  font-size: 12px;
  text-align: center;
}
</style>
