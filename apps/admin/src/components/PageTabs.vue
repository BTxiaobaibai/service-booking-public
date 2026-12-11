<!-- 后台页签：用 Element Plus 显示路由页签和当前页面。 -->
<script setup>
import { computed } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useAdminTabs } from '../stores/tabs.js';

const route = useRoute();
const router = useRouter();
const tabs = useAdminTabs();
const activeTab = computed(() => tabs.tabs.find((tab) => tab.name === route.name)?.name ?? '');

// 选中页签时进入对应路由，详情页签带上最后打开的预约编号。
function switchTab(name) {
  const tab = tabs.tabs.find((item) => item.name === name);
  if (tab && route.name !== name) void router.push(tab.location);
}

// 关闭当前页签回到所属列表或相邻页，其他页签只从导航移除。
function closeTab(name) {
  const next = tabs.close(name);
  if (route.name === name) void router.push(next);
}
</script>

<template>
  <ElTabs
    class="page-tabs"
    :class="{ 'page-tabs--outside': !activeTab }"
    :model-value="activeTab"
    type="card"
    aria-label="已打开页面"
    @update:model-value="switchTab"
    @tab-remove="closeTab"
  >
    <ElTabPane
      v-for="tab in tabs.tabs"
      :key="tab.name"
      :label="tab.title"
      :name="tab.name"
      :closable="tab.name !== 'workbench'"
      lazy
    >
      <slot v-if="activeTab === tab.name" />
    </ElTabPane>
  </ElTabs>
  <slot v-if="!activeTab" />
</template>

<style scoped lang="scss">
.page-tabs,
.page-tabs > :deep(.el-tabs__content),
.page-tabs > :deep(.el-tabs__content > .el-tab-pane) {
  display: flex;
  flex: 1;
  min-width: 0;
  min-height: 0;
  flex-direction: column;
}
.page-tabs {
  --el-tabs-header-height: 36px;
}
.page-tabs--outside {
  flex: none;
}
.page-tabs--outside > :deep(.el-tabs__content) {
  display: none;
}
.page-tabs > :deep(.el-tabs__header) {
  flex: none;
  margin: 0;
  padding-inline: var(--space-medium);
  border-bottom: 1px solid var(--brand-line);
  background: var(--brand-card);
}
.page-tabs > :deep(.el-tabs__header .el-tabs__nav) {
  align-items: center;
  gap: 5px;
  padding-block: 4px;
  border: 0;
}

// 卡片样式保留 Element Plus 的切换、关闭和横向滚动，每个页签独立描边。
.page-tabs.el-tabs--card > :deep(.el-tabs__header .el-tabs__item.is-top) {
  height: 28px;
  margin-top: 0;
  padding: 0 9px;
  gap: 4px;
  border: 1px solid var(--el-color-primary-light-8);
  border-radius: 4px;
  color: var(--brand-text);
  font-size: var(--font-caption);
  line-height: 1;
  transition: none;
}
.page-tabs.el-tabs--card > :deep(.el-tabs__header .el-tabs__item:hover) {
  color: var(--brand-primary);
  background: var(--brand-soft);
}
.page-tabs.el-tabs--card > :deep(.el-tabs__header .el-tabs__item.is-active.is-top) {
  border-color: var(--brand-primary);
  color: var(--brand-card);
  background: var(--brand-primary);
}
.page-tabs > :deep(.el-tabs__header .el-tabs__item.is-active::before) {
  flex: none;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
  content: '';
}
.page-tabs > :deep(.el-tabs__header .el-tabs__item.is-active:focus-visible) {
  box-shadow: 0 0 0 2px var(--el-color-primary-light-5) inset;
}
.page-tabs.el-tabs--card > :deep(.el-tabs__header .el-tabs__item.is-top .is-icon-close) {
  right: 0;
  width: 15px;
  height: 15px;
  margin: 0;
  color: inherit;
  transition: none;
}
.page-tabs.el-tabs--card > :deep(.el-tabs__header .el-tabs__item.is-top .is-icon-close:hover) {
  background: var(--el-color-primary-light-8);
}
.page-tabs.el-tabs--card
  > :deep(.el-tabs__header .el-tabs__item.is-active.is-top .is-icon-close:hover) {
  color: var(--brand-card);
  background: rgb(255 255 255 / 20%);
}
@media (max-width: 640px) {
  .page-tabs > :deep(.el-tabs__header) {
    padding-inline: var(--space-small);
  }
}
</style>
