<!-- 门店详情：复用公开查询，展示真实介绍、联系导航及公开图组；空分区不占位。 -->
<script setup>
import { computed } from 'vue';
import { onHide, onShow } from '@dcloudio/uni-app';
import { getStore } from '../../api/store.js';
import AppImage from '../../components/common/AppImage.vue';
import PageState from '../../components/common/PageState.vue';
import StoreContactActions from '../../components/business/StoreContactActions.vue';
import { useImagePreview } from '../../composables/useImagePreview.js';
import { usePageQuery } from '../../composables/usePageQuery.js';
import { getDisplayImageUrl, getMediaAspectPadding } from '../../utils/format.js';
import {
  STORE_DEFAULT_LOGO,
  STORE_DISPLAY_DEFAULTS,
  formatStoreText,
  getStoreImages,
} from '../../utils/store-display.js';

const { data: storeProfile, isLoading, errorMessage, load, cancel } = usePageQuery(getStore);
const exteriorImages = computed(() => getStoreImages(storeProfile.value, 'exterior'));
const storeLogo = computed(() => getDisplayImageUrl(getStoreImages(storeProfile.value, 'logo')[0]));
const openPreview = useImagePreview(load);

// 门店原图按当前分组预览，续签时继续检查点击的图片是否仍属于该组。
function previewStoreImage(usageLocation, mediaId) {
  return openPreview(() => getStoreImages(storeProfile.value, usageLocation), mediaId);
}
const introduction = computed(() =>
  formatStoreText(storeProfile.value?.introduction, STORE_DISPLAY_DEFAULTS.introduction),
);
const imageSections = computed(() =>
  [
    { usageLocation: 'environment', title: '门店环境' },
    { usageLocation: 'certificate', title: '资质公示' },
    { usageLocation: 'poster', title: '门店介绍图片' },
  ]
    .map((section) => ({
      ...section,
      images: getStoreImages(storeProfile.value, section.usageLocation),
    }))
    .filter((section) => section.images.length > 0),
);

// 每次进入详情重取当前配置和签名链接，离开后忽略旧查询，不缓存或自动重试。
onShow(load);
onHide(cancel);
</script>

<template>
  <view class="page-shell page-shell--flush store-detail-page">
    <PageState
      :loading="isLoading"
      :error-message="errorMessage"
      :empty="!storeProfile"
      empty-message="门店资料待完善"
      @retry="load"
    >
      <view v-if="storeProfile" class="store-detail">
        <view v-if="exteriorImages.length" class="media-frame media-frame--landscape">
          <swiper
            class="store-detail__exterior"
            :indicator-dots="exteriorImages.length > 1"
            indicator-color="rgba(255, 255, 255, 0.55)"
            indicator-active-color="#fff6e7"
          >
            <swiper-item v-for="image in exteriorImages" :key="image.media_id">
              <view class="store-detail__slide">
                <AppImage
                  :src="getDisplayImageUrl(image)"
                  :alt="image.caption || '门店外观'"
                  mode="aspectFill"
                  preview
                  @preview="previewStoreImage('exterior', image.media_id)"
                />
              </view>
            </swiper-item>
          </swiper>
        </view>
        <view v-else class="store-detail__brand">
          <view class="store-detail__logo"
            ><AppImage :src="storeLogo" :fallback-src="STORE_DEFAULT_LOGO" alt="门店标志"
          /></view>
        </view>
        <view class="content-section store-detail__summary">
          <view class="store-detail__identity">
            <view class="store-detail__identity-text">
              <text class="store-detail__name">{{ storeProfile.name }}</text>
              <text class="store-detail__positioning">非医疗性质的养生服务</text>
            </view>
            <view
              v-if="exteriorImages.length"
              class="store-detail__logo store-detail__logo--inline"
            >
              <AppImage :src="storeLogo" :fallback-src="STORE_DEFAULT_LOGO" alt="门店标志" />
            </view>
          </view>
          <StoreContactActions :store="storeProfile" />
        </view>
        <view class="content-section">
          <view class="store-detail__title">
            <text class="store-detail__title-label">关于门店</text>
          </view>
          <text class="store-detail__introduction">{{ introduction }}</text>
        </view>
        <view
          v-for="section in imageSections"
          :key="section.usageLocation"
          class="content-section content-section--media store-detail__gallery"
        >
          <view class="store-detail__title">
            <text class="store-detail__title-label">{{ section.title }}</text>
          </view>
          <view
            class="store-detail__images"
            :class="{ 'store-detail__images--single': section.usageLocation !== 'environment' }"
          >
            <view
              v-for="image in section.images"
              :key="image.media_id"
              class="store-detail__figure"
            >
              <view
                class="media-frame"
                :style="{
                  paddingTop:
                    section.usageLocation === 'environment' ? '75%' : getMediaAspectPadding(image),
                }"
              >
                <view class="media-frame__image">
                  <AppImage
                    :src="getDisplayImageUrl(image)"
                    :alt="image.caption || section.title"
                    :mode="section.usageLocation === 'environment' ? 'aspectFill' : 'aspectFit'"
                    preview
                    @preview="previewStoreImage(section.usageLocation, image.media_id)"
                  />
                </view>
              </view>
              <text v-if="image.caption" class="store-detail__caption">{{ image.caption }}</text>
            </view>
          </view>
        </view>
      </view>
    </PageState>
  </view>
</template>

<style scoped>
.store-detail-page {
  --brand-muted: #52686a;
  background: var(--brand-catalog-bg);
}

.store-detail .content-section + .content-section {
  border-top: 0;
}

.store-detail__exterior {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}
.store-detail__slide {
  width: 100%;
  height: 100%;
  overflow: hidden;
}
.store-detail__brand {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 28rpx 0;
  background: var(--brand-soft);
}
.store-detail__logo {
  width: 140rpx;
  height: 140rpx;
  overflow: hidden;
  border-radius: 50%;
}
.store-detail__summary {
  padding-top: 28rpx;
  padding-bottom: 16rpx;
  border-top: 1px solid var(--brand-line);
}
.store-detail__identity {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18rpx;
  padding-bottom: 26rpx;
}
.store-detail__identity-text {
  min-width: 0;
}
.store-detail__name {
  display: block;
  color: var(--brand-deep);
  font-size: var(--font-size-page-title);
  font-weight: 700;
  line-height: 1.2;
  overflow-wrap: anywhere;
}
.store-detail__positioning {
  display: block;
  margin-top: 8rpx;
  color: var(--brand-muted);
  font-size: var(--font-size-body);
}
.store-detail__logo--inline {
  width: 84rpx;
  height: 84rpx;
  flex: 0 0 auto;
  border: 1px solid var(--brand-line);
}
.store-detail__title {
  display: flex;
  align-items: center;
  gap: 22rpx;
  margin-bottom: 12rpx;
  color: var(--brand-deep);
  font-size: var(--font-size-section-title);
  font-weight: 700;
  line-height: 1.3;
}
.store-detail__title::after {
  min-width: 36rpx;
  height: 1px;
  flex: 1;
  background: var(--brand-line);
  content: '';
}
.store-detail__title-label {
  min-width: 0;
  overflow-wrap: anywhere;
}
.store-detail__introduction {
  display: block;
  font-size: var(--font-size-body);
  line-height: 1.8;
  white-space: pre-line;
  overflow-wrap: anywhere;
}
.store-detail__images {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 4rpx;
}
.store-detail__images--single {
  grid-template-columns: minmax(0, 1fr);
}
.store-detail__figure {
  min-width: 0;
}
.store-detail__gallery .store-detail__title,
.store-detail__caption {
  margin-right: var(--page-gutter);
  margin-left: var(--page-gutter);
}
.store-detail__caption {
  display: block;
  margin-top: 12rpx;
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
  overflow-wrap: anywhere;
}
</style>
