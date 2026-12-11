<!-- 本人头像：复用签名缩略图和统一的空头像。 -->
<script setup>
import { computed } from 'vue';
import AppImage from '../common/AppImage.vue';
import { getDisplayImageUrl } from '../../utils/format.js';

const props = defineProps({
  avatar: { type: Object, default: null },
  localPath: { type: String, default: '' },
});
const src = computed(() => props.localPath || getDisplayImageUrl(props.avatar));
</script>

<template>
  <view class="profile-avatar">
    <AppImage :src="src" alt="头像" class="profile-avatar__image">
      <template #placeholder>
        <view class="profile-avatar__placeholder" aria-hidden="true" />
      </template>
    </AppImage>
  </view>
</template>

<style scoped>
.profile-avatar {
  position: relative;
  width: 100%;
  height: 100%;
  overflow: hidden;
  border-radius: 50%;
  background: var(--brand-soft);
}

.profile-avatar__image {
  width: 100%;
  height: 100%;
}

.profile-avatar__placeholder::before,
.profile-avatar__placeholder::after {
  position: absolute;
  left: 50%;
  transform: translateX(-50%);
  border: 1.5px solid var(--brand-muted);
  content: '';
}

.profile-avatar__placeholder::before {
  top: 23%;
  width: 22%;
  height: 22%;
  border-radius: 50%;
}

.profile-avatar__placeholder::after {
  bottom: 23%;
  width: 43%;
  height: 22%;
  border-radius: 999px 999px 30% 30%;
}
</style>
