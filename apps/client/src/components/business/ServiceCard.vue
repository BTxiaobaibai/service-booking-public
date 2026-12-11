<!-- 公开项目列表行：首页和项目目录共用，两类项目均可进入详情。 -->
<script setup>
import { computed } from 'vue';
import AppImage from '../common/AppImage.vue';
import { navigateToPage } from '../../composables/page-navigation.js';
import { formatServicePrice, getDisplayImageUrl, getImageExpiry } from '../../utils/format.js';

const props = defineProps({
  service: { type: Object, required: true },
  refreshing: { type: Boolean, default: false },
  loadCover: { type: Boolean, default: undefined },
});

const isWellness = computed(() => props.service.business_type === 'wellness');
// 目录首次启用封面或页面刷新时检查签名，待加载或过期时保留占位。
const coverUrl = computed(() => {
  if (props.loadCover === false) return '';
  const cover = props.service.cover;
  if (
    (props.refreshing || props.loadCover === true) &&
    getImageExpiry(cover?.display_image) <= Date.now()
  )
    return '';
  return getDisplayImageUrl(cover);
});
const price = computed(() => formatServicePrice(props.service.price_cent));

// 点击项目卡片时传项目 ID 打开公开详情。
function openDetail() {
  navigateToPage('/pages/services/detail?service_id=' + props.service.id, '暂时无法打开项目详情');
}
</script>

<template>
  <view class="service-card" hover-class="service-card--hover" aria-role="button" @tap="openDetail">
    <view class="media-frame media-frame--landscape service-card__cover">
      <view class="media-frame__image">
        <AppImage :src="coverUrl" alt="暂无图片" mode="aspectFill" />
      </view>
    </view>
    <view class="service-card__copy">
      <text class="service-card__name">{{ service.name }}</text>
      <text v-if="service.description" class="service-card__summary">{{
        service.description
      }}</text>
      <view class="service-card__meta">
        <text class="service-card__price">{{ price }}</text>
        <text v-if="isWellness" class="service-card__note"
          >{{ service.duration_minutes }} 分钟</text
        >
        <text v-else class="service-card__note">到店咨询</text>
      </view>
      <text class="service-card__chevron" aria-hidden="true">›</text>
    </view>
  </view>
</template>

<style scoped>
.service-card {
  position: relative;
  min-width: 0;
  cursor: pointer;
}

.service-card--hover {
  background: var(--brand-soft);
}

.service-card__cover {
  width: calc(50% - 12rpx);
  border-radius: 14rpx;
}

/* 文字列与封面等宽等高，长文案由详情承接，避免改变列表和滚动锚点的高度。 */
.service-card__copy {
  position: absolute;
  inset: 0 0 0 auto;
  display: flex;
  width: calc(50% - 12rpx);
  min-width: 0;
  overflow: hidden;
  flex-direction: column;
  justify-content: center;
  padding-right: 22rpx;
}

.service-card__name {
  display: -webkit-box;
  overflow: hidden;
  flex-shrink: 0;
  color: var(--brand-deep);
  font-size: var(--font-size-body);
  font-weight: 600;
  line-height: 1.25;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow-wrap: anywhere;
}

.service-card__summary {
  display: -webkit-box;
  overflow: hidden;
  margin-top: 4rpx;
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
  line-height: 1.3;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 1;
  overflow-wrap: anywhere;
}

.service-card__meta {
  display: flex;
  flex-shrink: 0;
  gap: 2rpx 10rpx;
  flex-wrap: wrap;
  align-items: baseline;
  margin-top: 6rpx;
}

.service-card__price {
  color: var(--brand-primary);
  font-size: var(--font-size-emphasis);
  font-weight: 600;
  line-height: 1.15;
  overflow-wrap: anywhere;
}

.service-card__note {
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
  line-height: 1.2;
  white-space: nowrap;
}

.service-card__chevron {
  position: absolute;
  top: 50%;
  right: 0;
  color: var(--brand-primary);
  font-size: var(--font-size-emphasis);
  line-height: 1;
  transform: translateY(-50%);
}
</style>
