<!-- 公开项目详情：按项目 ID 读取资料及可公开图片，养生服务提供预约入口。 -->
<script setup>
import { computed, ref, watch } from 'vue';
import { onHide, onLoad, onShow } from '@dcloudio/uni-app';
import { getService, HOME_SERVICES_CACHE_KEY, serviceCatalogCacheKey } from '../../api/services.js';
import { getBookingTimeSlots } from '../../api/bookings.js';
import { getStore } from '../../api/store.js';
import BookingTimeSheet from '../../components/business/BookingTimeSheet.vue';
import { bookingDates } from '../../utils/booking.js';
import AppButton from '../../components/common/AppButton.vue';
import AppImage from '../../components/common/AppImage.vue';
import PageState from '../../components/common/PageState.vue';
import { invalidatePageQuery } from '../../composables/page-query-cache.js';
import { useImagePreview } from '../../composables/useImagePreview.js';
import { usePageQuery } from '../../composables/usePageQuery.js';
import { formatServicePrice, getDisplayImageUrl } from '../../utils/format.js';

defineOptions({ name: 'ServiceDetail' });

const serviceId = ref(null);
const {
  data: service,
  isLoading,
  error,
  errorMessage,
  load,
  cancel,
} = usePageQuery(() => getService(serviceId.value));

const unavailable = computed(() => error.value?.statusCode === 404);
const showActions = computed(() => Boolean(service.value && !isLoading.value && !error.value));
const isWellness = computed(() => service.value?.business_type === 'wellness');
const canBook = computed(() => showActions.value && isWellness.value);

const gallery = computed(() =>
  (service.value?.detail_images ?? []).filter((image) => image && image.is_visible !== false),
);
// 海报用文件原始宽高预留整张图的空间，长图随正文滚动。
const poster = computed(() => {
  const image = service.value?.poster;
  if (!image || image.is_visible === false) return null;
  const { width_px: width, height_px: height } = image;
  return Number.isSafeInteger(width) && width > 0 && Number.isSafeInteger(height) && height > 0
    ? { image, paddingTop: (height / width) * 100 + '%' }
    : null;
});
const activeImage = ref(0);
const openPreview = useImagePreview(load);
const chooseTime = ref(false);
const openingBooking = ref(false);
const {
  data: bookingStore,
  isLoading: loadingBooking,
  errorMessage: bookingError,
  load: loadBookingStore,
  cancel: cancelBookingStore,
} = usePageQuery(getStore);
const bookingDays = computed(() =>
  chooseTime.value ? bookingDates(bookingStore.value?.booking_days_ahead) : [],
);

// 查询门店的开放日期后再打开选时卡，重复点击复用进行中的查询。
async function openBooking() {
  if (!canBook.value || openingBooking.value || chooseTime.value) return;
  await loadBookingStore();
  if (!canBook.value) return;
  if (bookingStore.value) chooseTime.value = true;
  else if (bookingError.value) uni.showToast({ title: bookingError.value, icon: 'none' });
}

// 选时卡只请求用户选中的那天。
function loadSlots(date) {
  return getBookingTimeSlots(serviceId.value, date);
}

// 把公开的时间选择交给确认页，不把个人资料或备注放进路由。
function openConfirmation({ date, start_time, end_time }) {
  if (!canBook.value || openingBooking.value) return;
  openingBooking.value = true;
  uni.navigateTo({
    url:
      '/pages/booking/confirm?service_id=' +
      serviceId.value +
      '&date=' +
      date +
      '&start_time=' +
      start_time +
      '&end_time=' +
      end_time,
    success: () => {
      chooseTime.value = false;
    },
    fail: () => uni.showToast({ title: '暂时无法打开预约确认页', icon: 'none' }),
    complete: () => {
      openingBooking.value = false;
    },
  });
}

// 记录实际可见的详情图，只让近邻页提前加载展示图。
function changeImage(event) {
  const index = event?.detail?.current;
  if (Number.isInteger(index) && index >= 0 && index < gallery.value.length)
    activeImage.value = index;
}

// 重新查询可能移除图片，保留可用索引，否则回到第一张。
watch(
  () => gallery.value.length,
  (length) => {
    if (length > 0 && activeImage.value >= length) activeImage.value = 0;
  },
);

// 原图预览重查后仍按同一张图片的编号进入。
function previewDetailImage(mediaId) {
  return openPreview(() => gallery.value, mediaId);
}
// 海报独立于轮播组，点击后只预览当前海报原图。
function previewPoster() {
  if (poster.value) {
    return openPreview(
      () => (poster.value ? [poster.value.image] : []),
      poster.value.image.media_id,
    );
  }
}
// 路由参数来自项目卡片，只接受正整数 ID，避免向后端发出无效详情请求。
onLoad((query) => {
  const rawId = query?.service_id;
  if (
    typeof rawId === 'string' &&
    /^[1-9]\d*$/.test(rawId) &&
    Number.isSafeInteger(Number(rawId))
  ) {
    serviceId.value = Number(rawId);
  }
});

// 回到详情也查询最新资料，避免继续展示期间下架的项目。
onShow(() => {
  if (serviceId.value !== null) load();
});
// 离开项目详情时丢弃尚未完成的门店查询，避免返回时意外拉起选时卡。
onHide(() => {
  cancel();
  cancelBookingStore();
  chooseTime.value = false;
});

// 404 无法判断项目原类型，失效两个目录缓存和首页推荐。
watch(error, (failure) => {
  if (failure?.statusCode !== 404) return;
  invalidatePageQuery(HOME_SERVICES_CACHE_KEY);
  invalidatePageQuery(serviceCatalogCacheKey('wellness'));
  invalidatePageQuery(serviceCatalogCacheKey('life_service'));
});

// 项目不存在时提供返回服务列表的入口。
function openServiceList() {
  uni.switchTab({
    url: '/pages/services/index',
    fail: () => uni.showToast({ title: '暂时无法打开服务项目', icon: 'none' }),
  });
}

// 单门店项目复用已上线的公开门店详情。
function openStore() {
  uni.navigateTo({
    url: '/pages/store/index',
    fail: () => uni.showToast({ title: '暂时无法打开门店详情', icon: 'none' }),
  });
}
</script>

<template>
  <view
    class="page-shell page-shell--flush service-detail"
    :class="{ 'service-detail--with-footer': showActions }"
  >
    <PageState
      :loading="isLoading"
      :error-message="unavailable ? '' : errorMessage"
      :empty="unavailable || !service"
      :empty-message="serviceId === null ? '项目地址无效' : '该项目暂不可查看'"
      @retry="load"
    >
      <view v-if="service" class="service-detail__body">
        <view v-if="gallery.length" class="service-detail__gallery">
          <view class="media-frame media-frame--landscape">
            <view class="media-frame__image">
              <swiper
                v-if="gallery.length > 1"
                class="service-detail__photos"
                :current="activeImage"
                :indicator-dots="true"
                @change="changeImage"
              >
                <swiper-item v-for="(image, index) in gallery" :key="image.media_id">
                  <AppImage
                    :src="Math.abs(index - activeImage) <= 1 ? getDisplayImageUrl(image) : ''"
                    :alt="image.caption || '项目图片'"
                    mode="aspectFill"
                    preview
                    @preview="previewDetailImage(image.media_id)"
                  />
                </swiper-item>
              </swiper>
              <view v-else class="service-detail__photos">
                <AppImage
                  :src="getDisplayImageUrl(gallery[0])"
                  :alt="gallery[0].caption || '项目图片'"
                  mode="aspectFill"
                  preview
                  @preview="previewDetailImage(gallery[0].media_id)"
                />
              </view>
            </view>
          </view>
          <text v-if="gallery[activeImage]?.caption" class="service-detail__caption">
            {{ gallery[activeImage].caption }}
          </text>
        </view>

        <view class="content-section">
          <text class="service-detail__category">{{ service.category_name }}</text>
          <text class="page-heading">{{ service.name }}</text>
          <view class="service-detail__meta">
            <text class="service-detail__price">{{ formatServicePrice(service.price_cent) }}</text>
            <text v-if="isWellness">{{ service.duration_minutes }} 分钟</text>
            <text>{{ isWellness ? '到店付款' : '到店咨询' }}</text>
          </view>
        </view>

        <view v-if="service.description" class="content-section">
          <text class="service-detail__title">服务介绍</text>
          <text class="service-detail__description">{{ service.description }}</text>
        </view>

        <view v-if="poster" class="content-section content-section--media service-detail__poster">
          <text class="service-detail__title service-detail__poster-title">项目海报</text>
          <view class="media-frame" :style="{ paddingTop: poster.paddingTop }">
            <view class="media-frame__image">
              <AppImage
                :src="getDisplayImageUrl(poster.image)"
                :alt="service.name + '项目海报'"
                mode="aspectFit"
                preview
                @preview="previewPoster"
              />
            </view>
          </view>
        </view>
      </view>
    </PageState>
    <view v-if="showActions" class="service-detail__footer">
      <button class="service-detail__store" @tap.stop="openStore">门店详情</button>
      <!-- #ifdef MP-WEIXIN -->
      <AppButton
        v-if="canBook"
        class="service-detail__book"
        :loading="loadingBooking"
        :disabled="openingBooking"
        @tap="openBooking"
      >
        立即预约
      </AppButton>
      <!-- #endif -->
    </view>
    <BookingTimeSheet
      v-if="canBook && chooseTime"
      :days="bookingDays"
      :load-slots="loadSlots"
      @close="chooseTime = false"
      @select="openConfirmation"
    />

    <view v-if="!isLoading && (unavailable || serviceId === null)" class="content-section">
      <AppButton @tap="openServiceList">查看其他项目</AppButton>
    </view>
  </view>
</template>

<style scoped>
.service-detail {
  --service-action-height: max(44px, 88rpx);
  --service-footer-padding: 12rpx;
  --service-bottom-inset: env(safe-area-inset-bottom, 0px);
}

/* 正文预留底栏及安全区，长海报最后一行也能够完整滑到可见区域。 */
.service-detail--with-footer {
  padding-bottom: calc(
    var(--service-action-height) + 2 * var(--service-footer-padding) + var(--service-bottom-inset) +
      var(--window-bottom, 0px) + 1px
  );
}

.service-detail__photos {
  width: 100%;
  height: 100%;
}

.service-detail__category {
  display: block;
  margin-bottom: 6rpx;
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
}

.service-detail__meta {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 10rpx 22rpx;
  color: var(--brand-muted);
  font-size: var(--font-size-body);
}

.service-detail__price {
  color: var(--brand-primary);
  font-size: var(--font-size-emphasis);
  font-weight: 600;
}

.service-detail__title {
  display: block;
  margin-bottom: 14rpx;
  font-size: var(--font-size-section-title);
  font-weight: 600;
}

.service-detail__description,
.service-detail__caption {
  display: block;
  overflow-wrap: anywhere;
  white-space: pre-line;
}

.service-detail__description {
  font-size: var(--font-size-body);
  line-height: 1.8;
}

.service-detail__caption {
  display: block;
  padding: 8rpx var(--page-gutter);
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
}
.service-detail__poster {
  padding-bottom: 0;
}

.service-detail__poster-title {
  padding-inline: var(--page-gutter);
}

.service-detail__footer {
  position: fixed;
  z-index: 10;
  right: 0;
  bottom: var(--window-bottom, 0px);
  left: 0;
  display: grid;
  max-width: 600px;
  grid-template-columns: minmax(115rpx, 1fr) minmax(0, 2.4fr);
  align-items: stretch;
  gap: 16rpx;
  margin-inline: auto;
  padding: var(--service-footer-padding) var(--page-gutter)
    calc(var(--service-footer-padding) + var(--service-bottom-inset));
  border-top: 1px solid var(--brand-line);
  background: var(--brand-catalog-bg);
}

.service-detail__store,
.service-detail__book {
  height: var(--service-action-height);
}

.service-detail__store {
  display: flex;
  box-sizing: border-box;
  width: 100%;
  align-items: center;
  justify-content: center;
  margin: 0;
  padding: 0;
  border: 1px solid var(--brand-button-outline);
  border-radius: var(--radius-button);
  background: transparent;
  color: var(--brand-text);
  font-size: var(--font-size-body);
  font-weight: 600;
  line-height: 1.4;
  white-space: nowrap;
}

/* 只显示门店入口时，按钮占满底栏。 */
.service-detail__store:only-child {
  grid-column: 1 / -1;
}
</style>
