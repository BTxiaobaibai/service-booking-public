<!-- 首页：展示门店、本人最近一笔已确认预约和养生推荐。 -->
<script setup>
import { computed, getCurrentInstance, nextTick, ref, watch } from 'vue';
import { onHide, onReady, onShow } from '@dcloudio/uni-app';
import { listMyBookings } from '../../api/bookings.js';
import { getStore } from '../../api/store.js';
import {
  getEarliestServiceCoverExpiry,
  getHomeServicePreview,
  HOME_SERVICES_CACHE_KEY,
} from '../../api/services.js';
import AppImage from '../../components/common/AppImage.vue';
import PageState from '../../components/common/PageState.vue';
import ServiceCard from '../../components/business/ServiceCard.vue';
import ServiceCardSkeleton from '../../components/business/ServiceCardSkeleton.vue';
import StoreContactActions from '../../components/business/StoreContactActions.vue';
import { navigateToPage } from '../../composables/page-navigation.js';
import { usePageQuery } from '../../composables/usePageQuery.js';
import { useWechatTabBar } from '../../composables/useWechatTabBar.js';
import { useWechatSession } from '../../stores/wechat-session.js';
import { formatBookingListTime } from '../../utils/booking.js';
import { formatBusinessHours, getDisplayImageUrl } from '../../utils/format.js';
import { markStartup } from '../../utils/startup-timing.js';
import {
  STORE_DEFAULT_LOGO,
  STORE_DISPLAY_DEFAULTS,
  formatStoreText,
  getStoreImages,
} from '../../utils/store-display.js';
// #ifdef MP-WEIXIN
import { showInitialWechatPrivacyNotice } from '../../utils/wechat-privacy.js';
// #endif

// 门店接单状态每次进入都重新确认，已有内容供后台更新期间使用。
const {
  data: storeProfile,
  errorMessage: storeErrorMessage,
  reload: reloadStore,
  cancel: cancelStore,
} = usePageQuery(getStore, {
  cacheKey: () => 'home-store',
  retainOnRefreshError: true,
});
// 使用首个有上架项目的养生分类及其预览，公开结果仍按封面有效期缓存。
const {
  data: homeServices,
  isLoading: homeServicesLoading,
  errorMessage: homeServicesErrorMessage,
  load: loadHomeServices,
  reload: reloadHomeServices,
  cancel: cancelHomeServices,
} = usePageQuery(getHomeServicePreview, {
  cacheKey: () => HOME_SERVICES_CACHE_KEY,
  getExpiresAt: (result) => getEarliestServiceCoverExpiry(result.items),
});
const featuredServices = computed(() => homeServices.value?.items ?? []);
const session = useWechatSession();
let homeVisible = false;
const {
  data: recentBookingData,
  reload: reloadRecentBooking,
  cancel: cancelRecentBooking,
} = usePageQuery(getRecentBooking);
const recentBooking = computed(() => {
  const booking = recentBookingData.value;
  return booking?.user_id === session.user?.id && booking?.status === 'confirmed' ? booking : null;
});
const recentBookingTime = computed(() =>
  recentBooking.value
    ? formatBookingListTime(recentBooking.value.start_at, recentBooking.value.end_at)
    : null,
);
const stateLabels = {
  open: '正常接单',
  paused: '当前暂停接单',
  outside_business_hours: '当前非营业时间',
  stale: '状态暂未更新',
};
const bookingState = computed(() =>
  storeErrorMessage.value ? 'stale' : storeProfile.value?.online_booking_state,
);
const storeLogo = computed(() => getDisplayImageUrl(getStoreImages(storeProfile.value, 'logo')[0]));
const exteriorImages = computed(() => getStoreImages(storeProfile.value, 'exterior'));
const currentPhoto = ref(0);
const isPullRefreshing = ref(false);
let refreshRequest = null;
let heroImageReported = false;

function recordHeroImage(index, event) {
  if (!import.meta.env?.DEV || typeof wx === 'undefined' || index !== 0 || heroImageReported)
    return;
  heroImageReported = true;
  markStartup(event);
}
const introduction = computed(() =>
  formatStoreText(storeProfile.value?.introduction, STORE_DISPLAY_DEFAULTS.introduction),
);

// 轮播手势更新当前照片，拒绝刷新前迟到的越界索引。
function changePhoto(event) {
  const nextPhoto = event.detail.current;
  if (nextPhoto >= 0 && nextPhoto < exteriorImages.value.length) currentPhoto.value = nextPhoto;
}

// 刷新后照片数量减少时，从可展示的首张重新开始。
function resetPhotoIfUnavailable(photoCount) {
  if (currentPhoto.value >= photoCount) currentPhoto.value = 0;
}

watch(() => exteriorImages.value.length, resetPhotoIfUnavailable);

// 点击固定门店名称与头像进入详情，照片区域可独立滑动。
function openStoreDetails() {
  navigateToPage('/pages/store/index', '暂时无法打开门店详情');
}
// 首页查看全部使用已有服务项目底部 Tab。
function openServices() {
  uni.switchTab({
    url: '/pages/services/index',
    fail: () => uni.showToast({ title: '暂时无法打开服务项目', icon: 'none' }),
  });
}

const businessHours = computed(() =>
  formatBusinessHours(storeProfile.value?.open_time, storeProfile.value?.close_time),
);

// 最近预约通过已核验会话独立读取，保留原本人列表的权限和回包校验。
async function getRecentBooking() {
  const page = await session.runProtectedRequest((token, userId) =>
    listMyBookings(
      { view: 'upcoming', statuses: ['confirmed'], offset: 0, limit: 1 },
      token,
      userId,
    ),
  );
  return { data: page?.items[0] ?? null };
}

// 仅在首页可见且已确认账号时获取最近预约。
function loadRecentBooking() {
  if (homeVisible && session.user) return reloadRecentBooking();
}

// 已登录后回到首页，或首页等待会话恢复后再加载最近预约。
function showHome() {
  homeVisible = true;
  void loadRecentBooking();
}

// 清除旧账号卡片并丢弃未完成的请求，避免离线或换号时展示旧预约。
watch(
  () => session.user?.id,
  () => {
    cancelRecentBooking();
    recentBookingData.value = null;
    void loadRecentBooking();
  },
);

// 整行进入本人预约详情，避免连续点击创建重复页面。
function openRecentBooking() {
  if (!recentBooking.value) return;
  navigateToPage(
    '/pages/booking/detail?booking_id=' + recentBooking.value.id,
    '暂时无法打开预约详情',
  );
}

// 正文下拉并行刷新公开区块和本人预约，旧请求结束时不能关闭新一轮刷新。
async function refreshHome() {
  if (refreshRequest) return;
  isPullRefreshing.value = true;
  const request = Promise.allSettled([reloadStore(), reloadHomeServices(), loadRecentBooking()]);
  refreshRequest = request;
  try {
    await request;
  } finally {
    if (refreshRequest === request) {
      refreshRequest = null;
      isPullRefreshing.value = false;
    }
  }
}

// 隐藏首页时停止当前刷新提示并使旧查询失效。
function hideHome() {
  homeVisible = false;
  cancelStore();
  cancelHomeServices();
  cancelRecentBooking();
  refreshRequest = null;
  isPullRefreshing.value = false;
}
useWechatTabBar();
if (import.meta.env?.DEV && typeof wx !== 'undefined') {
  const page = getCurrentInstance().proxy;
  // 在微信视图层得到实际布局后记点，比接口成功更晚。页面已切走时节点可能不可用。
  async function recordLayout(selector, event) {
    await nextTick();
    const query = uni.createSelectorQuery().in(page);
    query.select(selector).boundingClientRect((rect) => {
      if (rect?.height > 0) markStartup(event);
    });
    query.exec();
  }
  onShow(() => markStartup('home-show'));
  onReady(() => markStartup('home-ready'));
  watch(
    storeProfile,
    () => {
      markStartup('home-store-data');
      recordLayout('.store-hero__name', 'home-store-layout');
      if (exteriorImages.value.length) markStartup('home-hero-image-expected');
      else recordHeroImage(0, 'home-hero-image-skipped');
    },
    { flush: 'post', once: true },
  );
  watch(
    homeServices,
    () => {
      if (featuredServices.value.length) {
        markStartup('home-recommendations-data');
        recordLayout('.home-services .service-card-row', 'home-recommendations-layout');
      } else {
        markStartup('home-recommendations-empty');
      }
    },
    { flush: 'post', once: true },
  );
}
// 首页显示时查询当前门店，底部导航返回首页也会获取最新资料和接单状态。
onShow(reloadStore);
onShow(loadHomeServices);
onShow(showHome);
onHide(hideHome);
// #ifdef MP-WEIXIN
// 首页渲染就绪后请求首次提示，公开内容的查询和展示独立进行。
onReady(() => {
  if (homeVisible) void showInitialWechatPrivacyNotice();
});
// #endif
</script>

<template>
  <scroll-view
    class="home-page tab-page-viewport"
    scroll-y
    enhanced
    :show-scrollbar="false"
    refresher-enabled
    refresher-default-style="white"
    refresher-background="#264751"
    :refresher-triggered="isPullRefreshing"
    @refresherrefresh="refreshHome"
  >
    <PageState
      :loading="!storeProfile && !storeErrorMessage"
      :error-message="storeProfile ? '' : storeErrorMessage"
      @retry="reloadStore"
    >
      <template #loading>
        <view class="store-hero store-hero--skeleton" aria-hidden="true">
          <view class="store-hero__content">
            <view class="store-hero__feature store-hero__feature--photos">
              <view class="store-hero__identity">
                <view class="store-hero__copy">
                  <view class="skeleton-block store-hero__skeleton-name" />
                  <view class="skeleton-block store-hero__skeleton-label" />
                  <view class="skeleton-block store-hero__skeleton-link" />
                </view>
                <view class="skeleton-block store-hero__logo" />
              </view>
            </view>
            <view class="store-hero__summary">
              <view class="store-hero__facts">
                <view class="store-hero__fact">
                  <view class="skeleton-block store-hero__skeleton-link" />
                  <view class="skeleton-block store-hero__skeleton-label" />
                </view>
                <view class="store-hero__fact store-hero__hours">
                  <view class="skeleton-block store-hero__skeleton-link" />
                  <view class="skeleton-block store-hero__skeleton-label" />
                </view>
              </view>
              <view class="store-hero__skeleton-actions">
                <view v-for="index in 3" :key="index" class="skeleton-block" />
              </view>
            </view>
          </view>
        </view>
      </template>
      <view v-if="storeProfile" class="store-hero">
        <view class="store-hero__content">
          <view
            class="store-hero__feature"
            :class="{ 'store-hero__feature--photos': exteriorImages.length }"
          >
            <swiper
              v-if="exteriorImages.length"
              class="store-hero__photos"
              :current="currentPhoto"
              :circular="exteriorImages.length > 1"
              @change="changePhoto"
            >
              <swiper-item v-for="(photo, index) in exteriorImages" :key="photo.media_id">
                <AppImage
                  :src="getDisplayImageUrl(photo)"
                  :alt="photo.caption || '门店外观'"
                  mode="aspectFill"
                  @load="recordHeroImage(index, 'home-hero-image-loaded')"
                  @error="recordHeroImage(index, 'home-hero-image-error')"
                />
              </swiper-item>
            </swiper>
            <view v-if="exteriorImages.length" class="store-hero__shade" aria-hidden="true" />

            <view
              v-if="exteriorImages.length > 1"
              class="store-hero__controls"
              aria-label="选择门店照片"
            >
              <button
                v-for="(photo, index) in exteriorImages"
                :key="photo.media_id"
                class="store-hero__dot-button"
                :class="{ 'store-hero__dot-button--active': index === currentPhoto }"
                :aria-label="'查看第 ' + (index + 1) + ' 张门店照片'"
                :aria-pressed="index === currentPhoto"
                @tap="currentPhoto = index"
              >
                <view class="store-hero__dot" />
              </button>
            </view>

            <button
              class="store-hero__identity"
              hover-class="store-hero__identity--hover"
              @tap="openStoreDetails"
            >
              <view class="store-hero__copy">
                <text class="store-hero__name">{{ storeProfile.name }}</text>
                <text class="store-hero__description">{{ introduction }}</text>
                <text class="store-hero__link">门店详情 ›</text>
              </view>
              <view class="store-hero__logo">
                <AppImage :src="storeLogo" :fallback-src="STORE_DEFAULT_LOGO" alt="门店标志" />
              </view>
            </button>
          </view>

          <view class="store-hero__summary">
            <view class="store-hero__facts">
              <view class="store-hero__fact">
                <text class="store-hero__label">线上接单</text>
                <view class="booking-state" :class="'booking-state--' + bookingState">
                  <view class="booking-state__dot" />
                  <text>{{ stateLabels[bookingState] }}</text>
                </view>
              </view>
              <view class="store-hero__fact store-hero__hours">
                <text class="store-hero__label">营业时间</text>
                <text class="store-hero__value">{{ businessHours }}</text>
              </view>
            </view>
            <StoreContactActions :store="storeProfile" compact />
          </view>
        </view>
      </view>
    </PageState>

    <view v-if="recentBooking && recentBookingTime" class="home-booking">
      <button
        class="home-booking__entry"
        hover-class="home-booking__entry--pressed"
        @tap="openRecentBooking"
      >
        <view class="home-booking__heading">
          <text class="home-booking__label">最近预约</text>
          <text class="home-booking__status">已预约</text>
        </view>
        <view class="home-booking__body">
          <view class="media-frame media-frame--landscape home-booking__cover">
            <view class="media-frame__image">
              <AppImage
                :src="getDisplayImageUrl({ display_image: recentBooking.service_cover })"
                alt="暂无封面"
                mode="aspectFill"
              />
            </view>
          </view>
          <view class="home-booking__details">
            <text class="home-booking__name">{{ recentBooking.service_name_snapshot }}</text>
            <text class="home-booking__date">{{ recentBookingTime.date }}</text>
            <text class="home-booking__time">{{ recentBookingTime.range }}</text>
          </view>
          <text class="home-booking__chevron" aria-hidden="true">›</text>
        </view>
      </button>
    </view>

    <view
      v-if="!homeServicesErrorMessage && (homeServicesLoading || featuredServices.length)"
      class="home-services"
    >
      <view v-if="homeServices?.category" class="home-services__header">
        <text class="home-services__title">{{ homeServices.category.name }}</text>
        <button class="home-services__more" @tap="openServices">查看全部 ›</button>
      </view>
      <PageState :loading="!homeServices && homeServicesLoading">
        <template #loading>
          <view aria-hidden="true">
            <view v-for="index in 2" :key="index" class="service-card-row">
              <ServiceCardSkeleton />
            </view>
          </view>
        </template>
        <view v-for="service in featuredServices" :key="service.id" class="service-card-row">
          <ServiceCard :service="service" :refreshing="homeServicesLoading" />
        </view>
      </PageState>
    </view>
  </scroll-view>
</template>

<style scoped>
.home-booking {
  box-sizing: border-box;
  max-width: 600px;
  margin: 0 auto;
  padding: 20rpx 32rpx 0;
}
.home-booking__entry {
  box-sizing: border-box;
  display: block;
  width: 100%;
  margin: 0;
  padding: 20rpx 24rpx;
  border: 1px solid var(--brand-button-outline);
  border-radius: var(--radius-card);
  background: var(--brand-catalog-bg);
  color: var(--brand-text);
  line-height: 1.4;
  text-align: left;
}
.home-booking__entry::after {
  border: 0;
}
.home-booking__entry--pressed {
  background: var(--brand-soft);
}
.home-booking__heading,
.home-booking__body {
  display: flex;
  align-items: center;
  gap: 20rpx;
}
.home-booking__heading {
  justify-content: space-between;
  margin-bottom: 16rpx;
  font-size: var(--font-size-caption);
}
.home-booking__label {
  color: var(--brand-deep);
  font-weight: 650;
}
.home-booking__status,
.home-booking__chevron {
  flex-shrink: 0;
  color: var(--brand-primary);
}
.home-booking__status {
  padding: 3rpx 13rpx;
  border-radius: 10rpx;
  background: var(--brand-soft);
}
.home-booking__cover {
  width: 35%;
  max-width: 210rpx;
  flex: none;
  border-radius: 16rpx;
}
.home-booking__details {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  gap: 4rpx;
}
.home-booking__name {
  overflow: hidden;
  font-size: var(--font-size-emphasis);
  font-weight: 650;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.home-booking__date,
.home-booking__time {
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
}
.home-booking__time {
  color: var(--brand-primary);
  font-variant-numeric: tabular-nums;
}
.home-services {
  max-width: 600px;
  margin: 0 auto;
  padding: 20rpx 32rpx 32rpx;
}

.home-services__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
  margin-bottom: 10rpx;
}

.home-services__title {
  color: var(--brand-deep);
  font-size: var(--font-size-section-title);
  font-weight: 600;
}

.home-services__more {
  display: flex;
  min-height: 44px;
  align-items: center;
  justify-content: flex-end;
  margin: 0;
  padding: 0 0 0 16rpx;
  background: transparent;
  color: var(--brand-primary);
  font-size: var(--font-size-body);
  line-height: 1.5;
}

.home-page {
  background: var(--brand-bg);
}

.store-hero {
  background: linear-gradient(
    180deg,
    var(--brand-home-hero-start) 48%,
    var(--brand-home-hero-end) 100%
  );
  color: #fff6e7;
}

.store-hero--skeleton {
  --skeleton-fill: rgba(232, 240, 234, 0.18);
}

.store-hero__skeleton-name {
  width: 230rpx;
  max-width: 100%;
  height: 46rpx;
}

.store-hero__skeleton-label {
  width: 196rpx;
  max-width: 100%;
  height: 30rpx;
}

.store-hero__skeleton-link {
  width: 118rpx;
  max-width: 100%;
  height: 32rpx;
}

.store-hero__skeleton-actions {
  display: flex;
  gap: 12rpx;
}

.store-hero__skeleton-actions .skeleton-block {
  min-height: 44px;
  flex: 1;
  border-radius: var(--radius-button);
}

.store-hero__content {
  max-width: 600px;
  margin: 0 auto;
}

.store-hero__feature {
  position: relative;
  display: flex;
  min-height: 248rpx;
  flex-direction: column;
  justify-content: center;
}

.store-hero__feature--photos {
  min-height: 410rpx;
  justify-content: flex-end;
}

.store-hero__photos,
.store-hero__shade {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}

.store-hero__photos {
  --brand-soft: var(--brand-home-hero-start);
  --brand-muted: #c8dedb;
}

.store-hero__shade {
  background: linear-gradient(
    180deg,
    var(--brand-home-hero-start),
    rgba(9, 47, 59, 0) 23%,
    rgba(9, 47, 59, 0.3) 49%,
    rgba(9, 47, 59, 0.88) 76%,
    var(--brand-home-hero-start)
  );
  pointer-events: none;
}

.store-hero__controls {
  position: relative;
  display: flex;
  max-width: 100%;
  flex-wrap: wrap;
  align-self: flex-end;
  justify-content: flex-end;
  padding: 0 20rpx;
}

.store-hero__dot-button {
  display: flex;
  width: 54rpx;
  min-width: 28px;
  height: 64rpx;
  min-height: 32px;
  align-items: center;
  justify-content: center;
  margin: 0;
  padding: 0;
  background: transparent;
}

.store-hero__dot {
  width: 12rpx;
  height: 12rpx;
  border-radius: 999rpx;
  background: rgba(255, 249, 238, 0.68);
}

.store-hero__dot-button--active .store-hero__dot {
  width: 30rpx;
  background: #fff2d1;
}

.store-hero__identity {
  position: relative;
  display: flex;
  width: 100%;
  min-height: 172rpx;
  align-items: center;
  justify-content: space-between;
  gap: 28rpx;
  margin: 0;
  padding: 12rpx 32rpx 24rpx;
  background: transparent;
  color: inherit;
  text-align: left;
}

.store-hero__identity--hover {
  opacity: 0.85;
}

.store-hero__copy {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  gap: 6rpx;
}

.store-hero__name {
  display: -webkit-box;
  overflow: hidden;
  color: #fff3d9;
  font-size: var(--font-size-hero-title);
  font-weight: 650;
  line-height: 1.2;
  overflow-wrap: anywhere;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.store-hero__description {
  display: block;
  overflow: hidden;
  color: #e3eee9;
  font-size: var(--font-size-body);
  line-height: 1.5;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.store-hero__link {
  align-self: flex-start;
  margin-top: 8rpx;
  color: #e7c78e;
  font-size: var(--font-size-body);
  font-weight: 600;
  line-height: 1.4;
}

.store-hero__logo {
  width: 92rpx;
  height: 92rpx;
  flex-shrink: 0;
  overflow: hidden;
  border: 1px solid rgba(231, 199, 142, 0.5);
  border-radius: 50%;
}

.store-hero__summary {
  position: relative;
  padding: 0 32rpx 28rpx;
}

.store-hero__facts {
  display: flex;
  padding: 20rpx 0 20rpx;
  border-top: 1px solid rgba(232, 240, 234, 0.24);
}

.store-hero__fact {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  align-items: flex-start;
  gap: 4rpx;
}

.store-hero__hours {
  padding-left: 24rpx;
  border-left: 1px solid rgba(232, 240, 234, 0.18);
}

.store-hero__label {
  color: #c8dedb;
  font-size: var(--font-size-caption);
}

.store-hero__value,
.booking-state {
  font-size: var(--font-size-emphasis);
  font-weight: 600;
  line-height: 1.4;
}

.store-hero__value {
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}

.booking-state {
  display: flex;
  align-items: center;
  gap: 10rpx;
  color: #bceada;
}

.booking-state__dot {
  width: 12rpx;
  height: 12rpx;
  flex-shrink: 0;
  border-radius: 50%;
  background: #87d8b9;
}

.booking-state--stale {
  color: #d0dedb;
}

.booking-state--stale .booking-state__dot {
  background: #a6bfbd;
}

.booking-state--paused {
  color: #f4dfb6;
}

.booking-state--paused .booking-state__dot {
  background: #e7c78e;
}

.booking-state--outside_business_hours {
  color: #d0dedb;
}

.booking-state--outside_business_hours .booking-state__dot {
  background: #a6bfbd;
}
</style>
