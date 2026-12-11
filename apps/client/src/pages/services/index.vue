<!-- 服务项目页：固定类型页签，下方两栏独立滚动，选择分类与浏览项目相互联动。 -->
<script setup>
import { computed, getCurrentInstance, nextTick, ref, shallowRef, watch } from 'vue';
import { onHide, onReady, onResize, onShow } from '@dcloudio/uni-app';
import {
  getEarliestServiceCoverExpiry,
  getServiceCatalog,
  serviceCatalogCacheKey,
} from '../../api/services.js';
import ServiceCard from '../../components/business/ServiceCard.vue';
import ServiceCardSkeleton from '../../components/business/ServiceCardSkeleton.vue';
import PageState from '../../components/common/PageState.vue';
import { usePageQuery } from '../../composables/usePageQuery.js';
import { useWechatTabBar } from '../../composables/useWechatTabBar.js';
import { collectNearbyCoverIds } from '../../utils/catalog-covers.js';
import {
  readCatalogLayout,
  readCatalogScrollMax,
  readCatalogScrollTop,
} from '../../utils/catalog-layout.js';

const tabs = [
  { value: 'wellness', label: '养生服务' },
  { value: 'life_service', label: '生活服务价目' },
];
const edgeTolerance = 2;
const scrollMovementThreshold = 0.5;
const pageScope = getCurrentInstance().proxy;
const businessType = ref('wellness');
const paneVersion = ref(0);
const { data, isLoading, errorMessage, load, reload, cancel } = usePageQuery(
  () => getServiceCatalog(businessType.value),
  {
    cacheKey: () => serviceCatalogCacheKey(businessType.value),
    retainOnRefreshError: true,
    getExpiresAt: (result) =>
      getEarliestServiceCoverExpiry(result.groups.flatMap((group) => group.items)),
  },
);
const groups = computed(() => data.value?.groups ?? []);
const refreshFailed = computed(() => Boolean(data.value && errorMessage.value));
const selectedId = ref(null);
const projectView = ref(null);
const projectTarget = ref('');
const animateProject = ref(false);
// H5 自带的属性会先移动整块内容，实际 scrollTop 要等动画结束才更新。
let usesNativeProjectAnimation = false;
// #ifdef MP-WEIXIN
usesNativeProjectAnimation = true;
// #endif
const categoryTarget = ref(0);
const requestedCoverIds = shallowRef(new Set());
const isPullRefreshing = ref(false);

let pageVisible = false;
let layout = null;
let layoutVersion = 0;
let projectJumpVersion = 0;
let categoryJumpVersion = 0;
let projectPosition = 0;
let nativeBottomPosition = null;
let categoryPosition = 0;
let projectScrollRevision = 0;
let unmeasuredProjectScroll = false;
let categoryMovePending = false;
let clickedId = null;
let manualProjectGesture = false;
let pullRequest = null;

// 锚点用分类主键，改名或刷新数据后仍能定位。
function projectAnchor(categoryId) {
  return 'service-group-' + categoryId;
}

// 仅在两栏实际可滚动范围内计算位置，忽略触底回弹越界的距离。
function boundedPosition(value, limit) {
  return Math.min(limit, Math.max(0, value));
}

// 两栏按业务类型重建，迟到的原生事件不能作用到另一个页签。
function isCurrentPane(event) {
  const dataset = event?.currentTarget?.dataset;
  return (
    pageVisible &&
    (dataset?.businessType == null || dataset.businessType === businessType.value) &&
    (dataset?.paneVersion == null || Number(dataset.paneVersion) === paneVersion.value)
  );
}

// 只有右栏确实存在滚动范围时才判定自然触底。
function isAtProjectBottom(position) {
  return (
    layout?.projectMax > edgeTolerance &&
    (position >= layout.projectMax - edgeTolerance ||
      (nativeBottomPosition !== null && position >= nativeBottomPosition - edgeTolerance))
  );
}

// 以可见区域顶部判断分组，在自然滚动底部优先选末组。
function categoryAtPosition() {
  const sections = layout.sections;
  if (layout.projectMax <= edgeTolerance) return sections[0].id;
  if (isAtProjectBottom(projectPosition)) return sections.at(-1).id;

  let id = sections[0].id;
  for (const section of sections) {
    if (section.top > projectPosition + edgeTolerance) break;
    id = section.id;
  }
  return id;
}

// 跳转目标超出自然底部时，以浏览器或小程序实际能到达的位置为准。
function distanceToProjectAnchor(id) {
  const section = layout?.sections.find((item) => item.id === id);
  if (!section) return Infinity;
  return Math.abs(boundedPosition(section.top, layout.projectMax) - projectPosition);
}

// 实测坐标允许少量像素误差。
function isAtProjectAnchor(id) {
  return distanceToProjectAnchor(id) <= edgeTolerance;
}

// 只确认已经写给当前视图的锚点，连点期间忽略上一目标的回报。
function projectJumpArrived() {
  if (clickedId === null || projectTarget.value !== projectAnchor(clickedId)) return false;
  // 动画尾帧剩余位移也低于滚动判定阈值时，再交回普通滚动判断。
  return animateProject.value
    ? distanceToProjectAnchor(clickedId) < scrollMovementThreshold
    : isAtProjectAnchor(clickedId);
}

// 左栏只移动到刚好看全选中项的位置，手动浏览左栏时保留其位置。
async function revealCategory(id) {
  const category = layout?.categories.find((row) => row.id === id);
  if (!category) return;

  let target = categoryPosition;
  if (category.top < categoryPosition || category.bottom - category.top > layout.categoryHeight) {
    target = category.top;
  } else if (category.bottom > categoryPosition + layout.categoryHeight) {
    target = category.bottom - layout.categoryHeight;
  }
  target = boundedPosition(target, layout.categoryMax);
  const version = ++categoryJumpVersion;
  if (Math.abs(target - categoryPosition) < 0.5 && !categoryMovePending) return;

  // 最新选中项可能本来就在视区，也要替换前一次尚未回报的左栏定位。
  if (categoryTarget.value === target) {
    categoryTarget.value = categoryPosition;
    await nextTick();
  }
  if (pageVisible && version === categoryJumpVersion) {
    categoryMovePending = true;
    categoryTarget.value = target;
  }
}

// 用测量结果给当前右栏附近的卡片开放封面加载。
function requestNearbyCovers() {
  if (!layout) return;
  requestedCoverIds.value = collectNearbyCoverIds(
    layout.cards,
    projectPosition,
    layout.projectHeight,
    requestedCoverIds.value,
  );
}

// 使用右栏原生锚点。先清空再回写，同一个目标也能再次触发滚动。
async function moveProjectTo(anchor, animate = false) {
  const version = ++projectJumpVersion;
  projectTarget.value = '';
  animateProject.value = animate;
  await nextTick();
  if (pageVisible && version === projectJumpVersion) projectTarget.value = anchor;
}

// 点击左栏时立刻高亮，右栏自然触底后仍保留本次选择。
function jumpToGroup(id, animate = true) {
  if (!pageVisible || !groups.value.some((group) => group.id === id)) return;
  selectedId.value = id;
  // 距目标仍可能产生滚动事件时，等原生回报后再结束本次点选。
  const replacingJump = clickedId !== null;
  clickedId = !replacingJump && distanceToProjectAnchor(id) < scrollMovementThreshold ? null : id;
  manualProjectGesture = false;
  revealCategory(id);
  moveProjectTo(projectAnchor(id), animate);
}

// 每次渲染完成仅查询一次两栏、有序分组和项目矩形。
async function measureLayout(canRetry = true) {
  const version = ++layoutVersion;
  await nextTick();
  const renderedGroups = groups.value;
  if (!pageVisible || version !== layoutVersion || !renderedGroups.length) return;

  const scrollRevisionAtQuery = projectScrollRevision;
  const query = uni.createSelectorQuery().in(pageScope);
  query.select('.service-catalog__projects').boundingClientRect();
  query.select('.service-catalog__content').boundingClientRect();
  query.selectAll('.service-catalog__group-heading').boundingClientRect();
  query.selectAll('.service-card-row').boundingClientRect();
  query.select('.service-catalog__categories').boundingClientRect();
  query.select('.service-catalog__category-list').boundingClientRect();
  query.selectAll('.service-catalog__category').boundingClientRect();
  query.exec((results) => {
    if (!pageVisible || version !== layoutVersion) return;
    const measured = readCatalogLayout(results, renderedGroups);
    if (!measured) {
      if (canRetry) {
        setTimeout(() => {
          if (pageVisible && version === layoutVersion) measureLayout(false);
        }, 32);
      }
      return;
    }

    const newerScroll = projectScrollRevision !== scrollRevisionAtQuery;
    const followMovement = unmeasuredProjectScroll || (newerScroll && manualProjectGesture);
    layout = measured;
    projectPosition = boundedPosition(
      newerScroll || unmeasuredProjectScroll ? projectPosition : measured.projectPosition,
      layout.projectMax,
    );
    categoryPosition = measured.categoryPosition;
    unmeasuredProjectScroll = false;
    requestNearbyCovers();
    const reachedAnchor = projectJumpArrived();
    if (reachedAnchor || (followMovement && manualProjectGesture)) {
      clickedId = null;
      projectTarget.value = '';
    }

    const selected = layout.sections.find((section) => section.id === selectedId.value);
    const visibleId = categoryAtPosition();
    const followVisible = followMovement && !reachedAnchor && layout.projectMax > edgeTolerance;
    if (!selected || (followVisible && clickedId === null)) {
      selectedId.value = visibleId;
    } else if (
      clickedId === null &&
      projectTarget.value !== 'service-catalog-start' &&
      layout.projectMax > edgeTolerance &&
      visibleId !== selected.id &&
      !isAtProjectAnchor(selected.id)
    ) {
      jumpToGroup(selected.id, false);
      return;
    }
    revealCategory(selectedId.value);
  });
}

// 右栏手势取消尚未写入的锚点，已交给原生滚动的目标等位置事件确认。
function startManualProjectScroll(event) {
  if (!isCurrentPane(event)) return;
  manualProjectGesture = true;
  projectJumpVersion++;
  // #ifdef H5
  if (animateProject.value && projectTarget.value) {
    // 停在实际位置，让这次滚轮或触摸接续，避免浏览器继续完成旧锚点。
    const scroller = projectView.value?.$getMain?.();
    scroller?.scrollTo({ top: scroller.scrollTop, behavior: 'instant' });
  }
  // #endif
  animateProject.value = false;
  if (!projectTarget.value) clickedId = null;
}

// 测量期间也记录实际滚动。已发出的锚点到达时保留点击选中，手滑离开后再同步。
function handleProjectScroll(event) {
  if (!isCurrentPane(event)) return;
  const scrollTop = readCatalogScrollTop(event);
  if (scrollTop === null) return;

  const previous = projectPosition;
  const wasAtBottom = isAtProjectBottom(previous);
  if (layout) {
    // 原生滚动内容高度包含实际滚动范围，可能与内容节点的测量值有少量偏差。
    layout.projectMax = readCatalogScrollMax(event, layout.projectHeight) ?? layout.projectMax;
  }
  projectPosition = layout ? boundedPosition(scrollTop, layout.projectMax) : Math.max(0, scrollTop);
  const moved = Math.abs(projectPosition - previous) >= scrollMovementThreshold;
  // 慢滑时单帧位移也可能小于阈值，仍要识别首次向下进入底部。
  const enteredBottom =
    !wasAtBottom && projectPosition > previous && isAtProjectBottom(projectPosition);
  if (moved || enteredBottom) projectScrollRevision++;
  if (!layout) {
    if (moved && manualProjectGesture) unmeasuredProjectScroll = true;
    return;
  }

  requestNearbyCovers();
  const manualBottom =
    manualProjectGesture &&
    (moved || enteredBottom) &&
    projectPosition > previous &&
    isAtProjectBottom(projectPosition);
  if (clickedId !== null) {
    // 手滑到自然底部时，最后一帧不能当成旧点选的锚点回报。
    if (!manualBottom && projectJumpArrived()) {
      clickedId = null;
      projectTarget.value = '';
      return;
    }
    if (!manualProjectGesture) return;
  }
  if (!moved && !enteredBottom) return;
  clickedId = null;
  projectTarget.value = '';
  if (layout.projectMax > edgeTolerance) syncProjectSelection();
}

// 使用原生触底信号补偿机型上滚动高度或视口测量的误差。
function handleProjectLower(event) {
  if (!isCurrentPane(event) || !manualProjectGesture || projectPosition <= edgeTolerance) return;

  // scrolltolower 不总带坐标，沿用最近的 scroll 位置来识别触底后的小幅回弹。
  nativeBottomPosition = projectPosition;
  projectScrollRevision++;
  clickedId = null;
  projectTarget.value = '';
  if (!layout) {
    unmeasuredProjectScroll = true;
    return;
  }
  syncProjectSelection();
}

// 按右栏的位置同步左栏，只有分类实际切换时才移动选中项。
function syncProjectSelection() {
  const id = categoryAtPosition();
  if (id !== selectedId.value) {
    selectedId.value = id;
    revealCategory(id);
  }
}

// 左栏手势取消还在等待视图更新的自动移动，保留用户独立浏览的位置。
function startManualCategoryScroll(event) {
  if (!isCurrentPane(event)) return;
  categoryJumpVersion++;
  categoryMovePending = false;
}

// 只记录可用的左栏位置，收到当前自动目标才结束这一轮自动滚动。
function handleCategoryScroll(event) {
  if (!isCurrentPane(event)) return;
  const scrollTop = readCatalogScrollTop(event);
  if (scrollTop === null) return;
  categoryPosition = layout
    ? boundedPosition(scrollTop, layout.categoryMax)
    : Math.max(0, scrollTop);
  if (categoryMovePending) {
    categoryMovePending = false;
    if (Math.abs(categoryPosition - categoryTarget.value) >= 0.5) revealCategory(selectedId.value);
  }
}

// 换业务类型时清掉前一个类型的布局、定位以及已启用的封面。
function switchType(value) {
  if (businessType.value === value) return;
  cancel();
  layoutVersion++;
  projectJumpVersion++;
  categoryJumpVersion++;
  layout = null;
  projectPosition = 0;
  nativeBottomPosition = null;
  categoryPosition = 0;
  unmeasuredProjectScroll = false;
  categoryMovePending = false;
  selectedId.value = null;
  clickedId = null;
  manualProjectGesture = false;
  projectTarget.value = '';
  animateProject.value = false;
  categoryTarget.value = 0;
  requestedCoverIds.value = new Set();
  pullRequest = null;
  isPullRefreshing.value = false;
  businessType.value = value;
  paneVersion.value++;
  load();
}

// 右栏顶部手势跳过缓存。类型切换或离开页面后，旧请求不结束新页签的刷新。
async function refreshCatalog(event) {
  if (!isCurrentPane(event) || isPullRefreshing.value) return;
  isPullRefreshing.value = true;
  const request = reload();
  pullRequest = request;
  try {
    await request;
  } finally {
    if (pullRequest === request) {
      pullRequest = null;
      isPullRefreshing.value = false;
    }
  }
}

// 回到服务页时检查缓存并读取实际位置，已返回的正确分类无需再次跳转。
function showCatalog() {
  pageVisible = true;
  load();
  measureLayout();
}

// 关闭正在使用的视图回调，已显示的数据和滚动位置留给返回后的页面。
function hideCatalog() {
  pageVisible = false;
  layoutVersion++;
  projectJumpVersion++;
  categoryJumpVersion++;
  if (clickedId !== null && !isAtProjectAnchor(clickedId)) {
    selectedId.value = layout ? categoryAtPosition() : null;
  }
  clickedId = null;
  animateProject.value = false;
  manualProjectGesture = false;
  unmeasuredProjectScroll = false;
  categoryMovePending = false;
  projectTarget.value = '';
  pullRequest = null;
  isPullRefreshing.value = false;
  cancel();
}

// 目录变更后重测。如果成功响应移除了当前分类，回到首组和右栏自然起点。
function updateCatalog() {
  layout = null;
  nativeBottomPosition = null;
  layoutVersion++;
  if (!data.value) return;

  const first = groups.value[0];
  if (!groups.value.some((group) => group.id === selectedId.value)) {
    const hadSelection = selectedId.value !== null;
    selectedId.value = first?.id ?? null;
    clickedId = null;
    manualProjectGesture = false;
    projectJumpVersion++;
    projectTarget.value = '';
    if (hadSelection && first) moveProjectTo('service-catalog-start');
  }
  measureLayout();
}

watch(groups, updateCatalog, { flush: 'post' });
// 刷新失败的提示行只改变可用高度，不重建滚动容器。
watch(refreshFailed, () => measureLayout(), { flush: 'post' });
useWechatTabBar();
onShow(showCatalog);
onHide(hideCatalog);
onReady(() => measureLayout());
onResize(() => {
  nativeBottomPosition = null;
  measureLayout();
});
</script>

<template>
  <view class="service-catalog tab-page-viewport">
    <view class="service-catalog__tabs" role="tablist" aria-label="服务类型">
      <button
        v-for="tab in tabs"
        :key="tab.value"
        class="service-catalog__tab"
        :class="{ 'service-catalog__tab--selected': businessType === tab.value }"
        role="tab"
        :aria-selected="businessType === tab.value"
        @tap="switchType(tab.value)"
      >
        {{ tab.label }}
      </button>
    </view>

    <text
      v-if="refreshFailed"
      class="service-catalog__refresh-note load-refresh-note"
      role="status"
    >
      服务项目暂未更新，可下拉重试。
    </text>
    <view class="service-catalog__frame">
      <PageState
        v-if="!data"
        :loading="!errorMessage"
        :error-message="errorMessage"
        @retry="reload"
      >
        <template #loading>
          <view class="service-catalog__layout" aria-hidden="true">
            <view class="service-catalog__categories">
              <view v-for="index in 3" :key="index" class="service-catalog__category">
                <view class="skeleton-block service-catalog__skeleton-label" />
              </view>
            </view>
            <view class="service-catalog__projects service-catalog__content">
              <view class="service-catalog__group-heading">
                <view class="skeleton-block service-catalog__skeleton-heading" />
              </view>
              <view v-for="index in 3" :key="index" class="service-card-row">
                <ServiceCardSkeleton />
              </view>
            </view>
          </view>
        </template>
      </PageState>
      <view v-else :key="paneVersion" class="service-catalog__layout">
        <scroll-view
          v-if="groups.length"
          class="service-catalog__categories"
          scroll-y
          enhanced
          :bounces="true"
          :show-scrollbar="false"
          :scroll-top="categoryTarget"
          aria-label="项目分类"
          :data-business-type="businessType"
          :data-pane-version="paneVersion"
          @touchmove="startManualCategoryScroll"
          @wheel="startManualCategoryScroll"
          @scroll="handleCategoryScroll"
        >
          <view class="service-catalog__category-list">
            <button
              v-for="group in groups"
              :id="'service-category-' + group.id"
              :key="group.id"
              class="service-catalog__category"
              :class="{ 'service-catalog__category--selected': selectedId === group.id }"
              :aria-current="selectedId === group.id"
              hover-class="service-catalog__category--pressed"
              :hover-start-time="20"
              :hover-stay-time="70"
              @tap="jumpToGroup(group.id)"
            >
              <view class="service-catalog__category-highlight" aria-hidden="true">
                <view class="service-catalog__category-marker" />
              </view>
              <text class="service-catalog__category-label">{{ group.name }}</text>
            </button>
          </view>
        </scroll-view>

        <scroll-view
          ref="projectView"
          class="service-catalog__projects"
          :class="{ 'service-catalog__projects--animated': animateProject }"
          scroll-y
          :scroll-with-animation="usesNativeProjectAnimation && animateProject"
          :lower-threshold="edgeTolerance"
          enhanced
          :bounces="true"
          :show-scrollbar="false"
          refresher-enabled
          :refresher-triggered="isPullRefreshing"
          :scroll-into-view="projectTarget"
          aria-label="按分类排列的项目"
          :data-business-type="businessType"
          :data-pane-version="paneVersion"
          @refresherrefresh="refreshCatalog"
          @touchmove.capture="startManualProjectScroll"
          @wheel="startManualProjectScroll"
          @scroll="handleProjectScroll"
          @scrolltolower="handleProjectLower"
        >
          <view id="service-catalog-start" class="service-catalog__content">
            <PageState v-if="!groups.length" empty empty-message="暂无已上架项目" />
            <text v-else-if="businessType === 'life_service'" class="service-catalog__arrival-note">
              生活服务价目供参考，具体服务请到店咨询。
            </text>
            <view v-for="group in groups" :key="group.id" class="service-catalog__group">
              <view :id="projectAnchor(group.id)" class="service-catalog__group-heading">
                <text class="service-catalog__group-title">{{ group.name }}</text>
              </view>
              <view
                v-for="service in group.items"
                :id="'service-card-' + service.id"
                :key="service.id"
                class="service-card-row"
              >
                <ServiceCard
                  :service="service"
                  :refreshing="isLoading"
                  :load-cover="requestedCoverIds.has(service.id)"
                />
              </view>
            </view>
          </view>
        </scroll-view>
      </view>
    </view>
  </view>
</template>

<style scoped>
.service-catalog {
  display: flex;
  width: 100%;
  max-width: 600px;
  flex-direction: column;
  margin: 0 auto;
  background: var(--brand-catalog-bg);
}

.service-catalog__tabs {
  display: flex;
  flex-shrink: 0;
  border-bottom: 1px solid var(--brand-line);
}

.service-catalog__tab {
  position: relative;
  display: flex;
  min-width: 0;
  min-height: 48px;
  flex: 1;
  align-items: center;
  justify-content: center;
  margin: 0;
  padding: 16rpx 8rpx;
  border-radius: 0;
  background: transparent;
  color: #52686a;
  font-size: var(--font-size-emphasis);
  font-weight: 500;
  line-height: 1.4;
}

.service-catalog__tab--selected {
  color: var(--brand-primary);
  font-weight: 700;
}

.service-catalog__tab--selected::before {
  position: absolute;
  right: 36%;
  bottom: 0;
  left: 36%;
  height: 4rpx;
  border-radius: 4rpx 4rpx 0 0;
  background: currentColor;
  content: '';
}

.service-catalog__refresh-note {
  flex-shrink: 0;
  padding: 10rpx 24rpx;
  background: var(--brand-soft);
}

.service-catalog__skeleton-label {
  width: 86rpx;
  height: 26rpx;
}

.service-catalog__skeleton-heading {
  width: 128rpx;
  height: 32rpx;
}

.service-catalog__frame {
  position: relative;
  min-height: 0;
  flex: 1;
  overflow: hidden;
}

/* 两个 scroll-view 共享固定高度，内容变长时只增长各自的滚动区域。 */
.service-catalog__layout {
  position: absolute;
  inset: 0;
  display: flex;
}

.service-catalog__categories {
  width: 174rpx;
  max-width: 24%;
  height: 100%;
  flex: 0 0 auto;
  background: var(--brand-catalog-rail);
}

.service-catalog__category {
  position: relative;
  display: flex;
  width: 100%;
  min-height: 96rpx;
  align-items: center;
  justify-content: center;
  margin: 0;
  padding: 20rpx 12rpx 20rpx 24rpx;
  border-radius: 0;
  background: transparent;
  color: #40595c;
  font-size: var(--font-size-body);
  line-height: 1.35;
  overflow-wrap: anywhere;
  transition: color 110ms cubic-bezier(0.2, 0, 0.38, 0.9);
}

.service-catalog__category-label {
  position: relative;
  min-width: 0;
  max-width: 100%;
  word-break: break-all;
}

/* 用独立节点画选中底和竖条，避开微信原生按钮的边框伪元素。 */
.service-catalog__category-highlight {
  position: absolute;
  top: 10rpx;
  right: 10rpx;
  bottom: 10rpx;
  left: 12rpx;
  display: flex;
  align-items: center;
  overflow: hidden;
  padding-left: 4rpx;
  border-radius: 16rpx;
  background: rgba(20, 80, 93, 0.12);
  opacity: 0;
  pointer-events: none;
  transition: opacity 150ms cubic-bezier(0.2, 0, 0.38, 0.9);
}

.service-catalog__category-marker {
  width: 4rpx;
  height: 36rpx;
  flex: 0 0 auto;
  border-radius: 4rpx;
  background: #17616a;
  opacity: 0;
  transform: scaleY(0.55);
  transition:
    opacity 150ms cubic-bezier(0.2, 0, 0.38, 0.9),
    transform 150ms cubic-bezier(0.2, 0, 0.38, 0.9);
}

.service-catalog__category--pressed .service-catalog__category-highlight {
  background: rgba(20, 80, 93, 0.08);
  opacity: 1;
  transition-duration: 70ms;
}

.service-catalog__category--selected {
  color: var(--brand-deep);
  font-weight: 700;
}

.service-catalog__category--selected .service-catalog__category-highlight {
  opacity: 1;
}

.service-catalog__category--selected .service-catalog__category-marker {
  opacity: 1;
  transform: none;
}

.service-catalog__projects {
  height: 100%;
  min-width: 0;
  flex: 1;
}

/* #ifdef H5 */
@media (prefers-reduced-motion: no-preference) {
  /* uni-app H5 的内层节点是真正产生滚动事件的容器。 */
  .service-catalog__projects--animated :deep(.uni-scroll-view-scrollbar-hidden) {
    scroll-behavior: smooth;
  }
}
/* #endif */

@media (prefers-reduced-motion: reduce) {
  .service-catalog__category,
  .service-catalog__category-highlight,
  .service-catalog__category--pressed .service-catalog__category-highlight,
  .service-catalog__category-marker {
    transition: none;
  }
}

.service-catalog__content {
  padding: 24rpx 24rpx 28rpx;
}

.service-catalog__arrival-note {
  display: block;
  margin-bottom: 20rpx;
  padding-bottom: 14rpx;
  border-bottom: 1px solid var(--brand-line);
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
}

.service-catalog__group {
  display: flex;
  flex-direction: column;
}

.service-catalog__group + .service-catalog__group {
  margin-top: 28rpx;
  padding-top: 12rpx;
}

.service-catalog__group-heading {
  display: flex;
  min-height: 68rpx;
  align-items: center;
  gap: 22rpx;
  padding-bottom: 12rpx;
}

.service-catalog__group-heading::after {
  min-width: 40rpx;
  height: 1px;
  flex: 1;
  background: linear-gradient(90deg, rgba(20, 80, 93, 0.23), rgba(20, 80, 93, 0.07));
  content: '';
}

.service-catalog__group-title {
  min-width: 0;
  color: var(--brand-deep);
  font-size: var(--font-size-section-title);
  font-weight: 700;
  line-height: 1.3;
  overflow-wrap: anywhere;
}
</style>
