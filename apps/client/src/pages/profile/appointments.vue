<!-- 我的预约：固定状态栏，分页展示本人的预约图文卡并进入详情。 -->
<script setup>
import { computed, ref, shallowRef, watch } from 'vue';
import { onHide, onShow, onUnload } from '@dcloudio/uni-app';
import { listMyBookings } from '../../api/bookings.js';
import { getStore } from '../../api/store.js';
import AppButton from '../../components/common/AppButton.vue';
import AppImage from '../../components/common/AppImage.vue';
import PageState from '../../components/common/PageState.vue';
import { usePageQuery } from '../../composables/usePageQuery.js';
import { useWechatSession } from '../../stores/wechat-session.js';
import { formatBookingListTime } from '../../utils/booking.js';
import { getDisplayImageUrl } from '../../utils/format.js';
import { getStoreImages, STORE_DEFAULT_LOGO } from '../../utils/store-display.js';
import {
  readSeenStoreCancellations,
  rememberStoreCancellations,
} from '../../utils/store-cancellation-notices.js';

defineOptions({ name: 'ProfileAppointments' });

const endedTab = { key: 'ended', label: '已结束', statuses: ['completed', 'cancelled', 'no_show'] };
const tabs = [
  { key: 'all', label: '全部', statuses: [] },
  { key: 'confirmed', label: '已预约', statuses: ['confirmed'] },
  { key: 'in_service', label: '进行中', statuses: ['in_service'] },
  endedTab,
];
const statusLabels = {
  confirmed: '已预约',
  in_service: '进行中',
  completed: '已完成',
  cancelled: '已取消',
  no_show: '已爽约',
};
const pageSize = 20;
const session = useWechatSession();
const {
  data: store,
  load: loadStore,
  cancel: cancelStore,
} = usePageQuery(getStore, {
  cacheKey: () => 'home-store',
  retainOnRefreshError: true,
});
const storeLogo = computed(() => getDisplayImageUrl(getStoreImages(store.value, 'logo')[0]));
const visible = ref(false);
const activeTab = shallowRef(tabs[0]);
const onlyCancelled = ref(false);
const showEndedFilter = computed(() => activeTab.value.key === endedTab.key);
const filterCancelled = computed(() => showEndedFilter.value && onlyCancelled.value);
const items = shallowRef([]);
const storeCancellations = shallowRef([]);
const seenCancellationIds = shallowRef(new Set());
const unseenCancellations = computed(() =>
  storeCancellations.value.filter((notice) => !seenCancellationIds.value.has(notice.booking_id)),
);
const cancellationNames = computed(() =>
  unseenCancellations.value
    .slice(0, 2)
    .map((notice) => notice.service_name_snapshot)
    .join('、'),
);
const total = ref(0);
const nextOffset = ref(0);
const pending = ref('');
const firstError = ref('');
const moreError = ref('');
const refreshing = ref(false);
const hasMore = computed(() => nextOffset.value < total.value);
const rows = computed(() =>
  items.value.map((item) => ({
    ...item,
    time: formatBookingListTime(item.start_at, item.end_at),
  })),
);
let generation = 0;
let ownerId;
let openingDetail = false;

// 标签切换、退出页面或身份变化时废弃旧请求的界面结果。
function invalidateRequests() {
  generation++;
  pending.value = '';
  refreshing.value = false;
}

// 清空上一标签或上一账号的列表快照及分页进度。
function clearList() {
  items.value = [];
  total.value = 0;
  nextOffset.value = 0;
  firstError.value = '';
  moreError.value = '';
}

// 读取一页并保护分页进度：重试沿用同一offset，追加时按预约ID去重。
async function loadPage({ append = false, preserveHistory = false } = {}) {
  if (!visible.value || !session.user || pending.value || (append && !hasMore.value)) return;
  const version = ++generation;
  const offset = append ? nextOffset.value : 0;
  pending.value = append ? 'more' : 'first';
  firstError.value = '';
  moreError.value = '';
  try {
    const page = await session.runProtectedRequest((token, userId) =>
      listMyBookings(
        {
          offset,
          limit: pageSize,
          statuses: filterCancelled.value ? ['cancelled'] : activeTab.value.statuses,
          sort: filterCancelled.value ? 'cancelled_at_desc' : undefined,
          includeStoreCancellations: !append,
        },
        token,
        userId,
      ),
    );
    if (!page || version !== generation) return;
    if (!append) storeCancellations.value = page.recent_store_cancellations;

    const firstPage = items.value.slice(0, pageSize);
    const sameFirstPage =
      preserveHistory &&
      total.value === page.total &&
      firstPage.length === page.items.length &&
      page.items.every((item, index) => item.id === firstPage[index].id);
    total.value = page.total;
    if (append) {
      const merged = new Map(items.value.map((item) => [item.id, item]));
      for (const item of page.items) merged.set(item.id, item);
      items.value = [...merged.values()];
    } else {
      items.value = sameFirstPage ? [...page.items, ...items.value.slice(pageSize)] : page.items;
    }
    if (!sameFirstPage)
      nextOffset.value = page.items.length ? offset + page.items.length : page.total;
  } catch (error) {
    if (version !== generation) return;
    const message = error?.message || '暂时无法读取预约，请重试。';
    if (append) moreError.value = message;
    else if (items.value.length) uni.showToast({ title: message, icon: 'none' });
    else firstError.value = message;
  } finally {
    if (version === generation) {
      pending.value = '';
      refreshing.value = false;
    }
  }
}

// 切换主标签或已结束筛选后，从服务端重新读取第一页。
function selectTab(tab, cancelledOnly = onlyCancelled.value) {
  if (tab.key === activeTab.value.key && cancelledOnly === onlyCancelled.value) return;
  invalidateRequests();
  activeTab.value = tab;
  onlyCancelled.value = cancelledOnly;
  clearList();
  void loadPage();
}

// 「知道了」只消除当前显示的这批提醒，新一笔门店取消仍会出现。
function dismissCancellationNotices() {
  if (!session.user || !unseenCancellations.value.length) return;
  seenCancellationIds.value = rememberStoreCancellations(
    session.user.id,
    unseenCancellations.value.map((notice) => notice.booking_id),
  );
}

// 距底部接近阈值时预取下一页，失败后交由显式重试处理。
function onNearBottom() {
  if (!moreError.value) void loadPage({ append: true });
}

// 下拉刷新重新建立第一页和分页边界，避免沿用状态变化后的旧offset。
function refreshList() {
  if (!visible.value || !session.user) return;
  if (pending.value === 'more') invalidateRequests();
  refreshing.value = true;
  void loadPage();
}

// 用缩略图的有效期和地址检查复用项目图片的前端占位规则。
function coverUrl(cover) {
  return getDisplayImageUrl({ display_image: cover });
}

// 从列表按预约编号进入现有本人详情，防止连续点击叠加导航。
function openBooking(id) {
  if (!visible.value || !session.user || openingDetail) return;
  openingDetail = true;
  uni.navigateTo({
    url: '/pages/booking/detail?booking_id=' + id,
    events: { bookingRescheduled: updateBookingTime, bookingCancelled: updateBookingStatus },
    fail: () => uni.showToast({ title: '暂时无法打开预约详情', icon: 'none' }),
    complete: () => {
      openingDetail = false;
    },
  });
}

// 详情改约成功后只更新本人列表中的同一笔预约，保留翻页进度和封面。
function updateBookingTime({ id, user_id, start_at, end_at }) {
  if (session.user?.id !== user_id) return;
  items.value = items.value.map((item) => (item.id === id ? { ...item, start_at, end_at } : item));
}

// 取消成功后更新全部列表，在已预约筛选移除该笔并校正本地分页边界。
function updateBookingStatus({ id, user_id }) {
  if (session.user?.id !== user_id) return;
  const index = items.value.findIndex((item) => item.id === id);
  if (index === -1) return;
  if (activeTab.value.key === 'confirmed') {
    items.value = items.value.filter((item) => item.id !== id);
    total.value = Math.max(0, total.value - 1);
    nextOffset.value = Math.max(0, nextOffset.value - 1);
  } else {
    items.value = items.value.map((item) =>
      item.id === id ? { ...item, status: 'cancelled' } : item,
    );
  }
}

// 当前筛选暂无预约时返回服务目录。
function openServices() {
  uni.switchTab({ url: '/pages/services/index' });
}

// 回到前台时刷新首屏，顺序未变时保留已翻到的历史和滚动位置。
onShow(() => {
  if (session.user) session.checkCurrentExpiry();
  else if (session.hasSession) void session.refresh();
  visible.value = true;
  void loadStore();
});

// 停止位于后台的页面接收请求结果。
function hidePage() {
  visible.value = false;
  cancelStore();
}

onHide(hidePage);
onUnload(hidePage);

// 账号改变时同步清空旧资料，重新核验完成后才请求本人的预约。
watch(
  [visible, () => session.user?.id],
  ([shown, id]) => {
    invalidateRequests();
    if (id !== ownerId) {
      ownerId = id;
      activeTab.value = tabs[0];
      onlyCancelled.value = false;
      storeCancellations.value = [];
      seenCancellationIds.value = new Set();
      clearList();
    }
    if (shown && id) {
      seenCancellationIds.value = readSeenStoreCancellations(id);
      void loadPage({ preserveHistory: true });
    }
  },
  { flush: 'sync' },
);
</script>

<template>
  <view class="appointments">
    <view class="appointments__tabs" aria-label="预约状态">
      <button
        v-for="tab in tabs"
        :key="tab.key"
        class="appointments__tab"
        :class="{ 'appointments__tab--active': activeTab.key === tab.key }"
        :aria-pressed="activeTab.key === tab.key"
        @tap="selectTab(tab)"
      >
        {{ tab.label }}
      </button>
    </view>

    <view
      v-if="session.user && showEndedFilter"
      class="appointments__ended-filters"
      aria-label="已结束预约筛选"
    >
      <button
        class="appointments__filter"
        :class="{ 'appointments__filter--active': !filterCancelled }"
        :aria-pressed="!filterCancelled"
        @tap="selectTab(endedTab, false)"
      >
        <text>全部结束</text>
      </button>
      <button
        class="appointments__filter"
        :class="{ 'appointments__filter--active': filterCancelled }"
        :aria-pressed="filterCancelled"
        @tap="selectTab(endedTab, true)"
      >
        <text>已取消</text>
      </button>
    </view>

    <scroll-view
      v-if="session.user"
      :key="session.user.id + ':' + activeTab.key + ':' + filterCancelled"
      class="appointments__list"
      scroll-y
      :show-scrollbar="false"
      :lower-threshold="250"
      refresher-enabled
      :refresher-triggered="refreshing"
      @refresherrefresh="refreshList"
      @scrolltolower="onNearBottom"
    >
      <view class="appointments__content">
        <view
          v-if="unseenCancellations.length"
          class="appointments__notice"
          aria-label="门店取消提醒"
        >
          <view class="appointments__notice-copy" aria-live="polite">
            <text class="appointments__notice-title"
              >门店取消了 {{ unseenCancellations.length }} 笔预约</text
            >
            <text class="appointments__notice-names">{{ cancellationNames }}</text>
          </view>
          <view class="appointments__notice-actions">
            <button class="appointments__notice-dismiss" @tap="dismissCancellationNotices">
              知道了
            </button>
            <button
              v-if="!filterCancelled"
              class="appointments__notice-open"
              @tap="selectTab(endedTab, true)"
            >
              查看已取消 <text aria-hidden="true">›</text>
            </button>
          </view>
        </view>
        <PageState
          :loading="!items.length && pending === 'first'"
          :error-message="firstError"
          :empty="!items.length"
          :empty-message="
            filterCancelled
              ? '暂无已取消预约'
              : activeTab.key === 'all'
                ? '暂无预约记录'
                : '当前状态暂无预约'
          "
          @retry="loadPage()"
        >
          <button
            v-for="item in rows"
            :key="item.id"
            class="appointments__card"
            hover-class="appointments__card--pressed"
            @tap="openBooking(item.id)"
          >
            <view class="appointments__card-head">
              <view class="appointments__store">
                <view class="appointments__logo">
                  <AppImage :src="storeLogo" :fallback-src="STORE_DEFAULT_LOGO" />
                </view>
                <text>{{ store?.name || '门店预约' }}</text>
              </view>
              <text class="appointments__status" :class="'appointments__status--' + item.status">
                {{ statusLabels[item.status] }}
              </text>
            </view>
            <view class="appointments__card-body">
              <view class="media-frame media-frame--landscape appointments__cover">
                <view class="media-frame__image">
                  <AppImage :src="coverUrl(item.service_cover)" alt="暂无封面" lazy-load />
                </view>
              </view>
              <view class="appointments__copy">
                <text class="appointments__project">{{ item.service_name_snapshot }}</text>
                <view class="appointments__time">
                  <text>{{ item.time.date }}</text>
                  <text>{{ item.time.range }}</text>
                </view>
                <text class="appointments__duration">{{ item.time.duration }} 分钟</text>
              </view>
              <text class="appointments__chevron" aria-hidden="true">›</text>
            </view>
          </button>
          <view class="appointments__footer" role="status">
            <view v-if="pending === 'more'" class="appointments__loading-more">
              <view class="appointments__spinner" />
              <text>正在加载更多</text>
            </view>
            <template v-else-if="moreError">
              <text>{{ moreError }}</text>
              <button class="appointments__footer-action" @tap="loadPage({ append: true })">
                重试
              </button>
            </template>
            <button
              v-else-if="hasMore"
              class="appointments__footer-action"
              :disabled="Boolean(pending)"
              @tap="loadPage({ append: true })"
            >
              加载更多
            </button>
            <text v-else>已显示全部预约</text>
          </view>
        </PageState>
        <view v-if="!items.length && !pending && !firstError" class="appointments__empty-action">
          <AppButton @tap="openServices">查看服务项目</AppButton>
        </view>
      </view>
    </scroll-view>

    <view v-else class="appointments__content">
      <PageState :loading="Boolean(session.busy)" empty empty-message="请登录后查看本人预约" />
      <!-- #ifdef MP-WEIXIN -->
      <view v-if="!session.busy" class="appointments__empty-action">
        <text v-if="session.message" class="appointments__duration">{{ session.message }}</text>
        <AppButton
          v-if="session.sessionEndReason !== 'unavailable'"
          @tap="session.continueSignIn()"
        >
          微信一键登录
        </AppButton>
      </view>
      <!-- #endif -->
    </view>
  </view>
</template>

<style scoped>
.appointments {
  display: flex;
  width: 100%;
  max-width: 600px;
  height: calc(100vh - var(--window-top, 0px) - var(--window-bottom, 0px));
  margin: 0 auto;
  flex-direction: column;
  background: var(--brand-bg);
  color: #171d1e;
}

.appointments__tabs {
  display: flex;
  flex-shrink: 0;
  padding: 0 16rpx;
  border-bottom: 1px solid var(--brand-line);
  background: var(--brand-catalog-bg);
}

.appointments__tab,
.appointments__card,
.appointments__footer-action,
.appointments__filter,
.appointments__notice-open,
.appointments__notice-dismiss {
  margin: 0;
  padding: 0;
  border-radius: 0;
  background: transparent;
  color: inherit;
  font-size: inherit;
  line-height: 1.5;
}

.appointments__tab {
  position: relative;
  display: flex;
  min-height: 92rpx;
  flex: 1;
  align-items: center;
  justify-content: center;
  color: var(--brand-muted);
}

.appointments__tab--active {
  color: var(--brand-primary);
  font-weight: 650;
}

.appointments__tab--active::before {
  position: absolute;
  right: 0;
  bottom: 0;
  left: 0;
  width: 52rpx;
  height: 5rpx;
  margin: auto;
  border-radius: 4rpx 4rpx 0 0;
  background: var(--brand-primary);
  content: '';
}

.appointments__ended-filters {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 16rpx;
  padding: 4rpx var(--page-gutter) 0;
  background: var(--brand-catalog-bg);
}

.appointments__filter,
.appointments__notice-open,
.appointments__notice-dismiss {
  display: flex;
  min-height: 44px;
  align-items: center;
  justify-content: center;
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
}

.appointments__filter text {
  padding: 8rpx 24rpx;
  border-radius: 14rpx;
  background: #ebede9;
}

.appointments__filter--active text {
  background: var(--brand-soft);
  color: var(--brand-primary);
  font-weight: 650;
  box-shadow: inset 0 0 0 1px var(--brand-button-outline);
}

.appointments__notice {
  display: flex;
  flex-direction: column;
  gap: 8rpx;
  margin-bottom: 20rpx;
  padding: 20rpx 24rpx 12rpx;
  border-radius: var(--radius-card);
  background: #f7efdf;
}

.appointments__notice-copy {
  display: flex;
  flex-direction: column;
  gap: 4rpx;
  overflow-wrap: anywhere;
}

.appointments__notice-title {
  font-size: var(--font-size-body);
  font-weight: 650;
}

.appointments__notice-names {
  color: #774c25;
  font-size: var(--font-size-caption);
}

.appointments__notice-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 12rpx;
}

.appointments__notice-open,
.appointments__notice-dismiss {
  padding: 8rpx 20rpx;
  border-radius: var(--radius-button);
}

.appointments__notice-open {
  gap: 8rpx;
  background: var(--brand-primary);
  color: white;
  font-weight: 600;
}

.appointments__list {
  height: 0;
  flex: 1;
}

.appointments__content {
  padding: 24rpx var(--page-gutter) calc(12rpx + env(safe-area-inset-bottom));
}

.appointments__card {
  display: block;
  width: 100%;
  margin-bottom: 20rpx;
  padding: 0 24rpx;
  border-radius: var(--radius-card);
  background: #fffefa;
  text-align: left;
}

.appointments__card--pressed {
  background: var(--brand-soft);
}

.appointments__card-head,
.appointments__store {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 14rpx;
}

.appointments__card-head {
  min-height: 80rpx;
  justify-content: space-between;
  border-bottom: 1px solid var(--brand-line);
}

.appointments__store {
  font-size: var(--font-size-caption);
  font-weight: 600;
  overflow-wrap: anywhere;
}

.appointments__logo {
  width: 38rpx;
  height: 38rpx;
  flex: none;
  overflow: hidden;
  border-radius: 50%;
}

.appointments__status {
  flex: none;
  padding: 3rpx 13rpx;
  border-radius: 10rpx;
  background: #e4efec;
  font-size: var(--font-size-caption);
}

.appointments__status--in_service {
  background: #d8e9e6;
}

.appointments__status--cancelled {
  background: #ebede9;
}

.appointments__status--no_show {
  background: #f5e9d5;
}

.appointments__card-body {
  display: flex;
  align-items: center;
  gap: 20rpx;
  padding: 23rpx 0;
}

.appointments__cover {
  width: 35%;
  max-width: 210rpx;
  flex: none;
  overflow: hidden;
  border-radius: 16rpx;
}

.appointments__copy {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  gap: 5rpx;
}

.appointments__project {
  font-size: var(--font-size-emphasis);
  font-weight: 650;
  line-height: 1.35;
  overflow-wrap: anywhere;
}

.appointments__time {
  display: flex;
  flex-wrap: wrap;
  column-gap: 10rpx;
  font-size: var(--font-size-caption);
  font-variant-numeric: tabular-nums;
}

.appointments__time text {
  white-space: nowrap;
}

.appointments__chevron,
.appointments__duration,
.appointments__footer {
  color: var(--brand-muted);
}

.appointments__duration,
.appointments__footer {
  font-size: var(--font-size-caption);
}

.appointments__footer,
.appointments__empty-action {
  display: flex;
  min-height: 84rpx;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12rpx;
  text-align: center;
}

.appointments__empty-action {
  width: 280rpx;
  margin: 0 auto;
}

.appointments__footer-action {
  display: flex;
  min-height: 84rpx;
  align-items: center;
  justify-content: center;
  padding: 18rpx 26rpx;
  color: var(--brand-primary);
}

.appointments__loading-more {
  display: flex;
  align-items: center;
  gap: 10rpx;
}

.appointments__spinner {
  width: 23rpx;
  height: 23rpx;
  border: 3rpx solid var(--brand-line);
  border-top-color: var(--brand-primary);
  border-radius: 50%;
  animation: appointments-spin 0.8s linear infinite;
}

@keyframes appointments-spin {
  to {
    transform: rotate(360deg);
  }
}

@media (prefers-reduced-motion: reduce) {
  .appointments__spinner {
    animation: none;
  }
}
</style>
