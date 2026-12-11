<!-- 后台侧栏：Element Plus 菜单按路由和账号角色显示入口。 -->
<script setup>
import { computed } from 'vue';
import { useRoute } from 'vue-router';
import brandLogo from '../assets/brand-logo.png';
import { navigation } from '../router/workspace.js';
import { useAdminSession } from '#admin-session';

defineProps({ collapsed: Boolean });
const session = useAdminSession();
const route = useRoute();
const symbols = {
  workbench: '▦',
  'store-settings': '▣',
  'account-management': '♙',
  'customer-list': '▧',
  'audit-logs': '≡',
  security: '◇',
};
const menuSections = {
  预约管理: { id: 'booking-management', first: 'booking-list', icon: '▤' },
  服务项目: { id: 'service-management', first: 'service-list', icon: '▥' },
};
const initialSection = menuSections[route.meta.sectionTitle];
const initialOpenMenus = initialSection ? [initialSection.id] : [];
const activeMenu = computed(() => route.meta.parentTab || String(route.name ?? ''));
const items = computed(() => navigation.filter((item) => session.canAccess(item.meta.roles)));
function sectionItems(title) {
  return items.value.filter((item) => item.meta.sectionTitle === title);
}
</script>

<template>
  <ElAside
    id="admin-sidebar"
    class="sidebar"
    width="auto"
    :class="{ 'sidebar--collapsed': collapsed }"
  >
    <div class="sidebar-brand">
      <ElImage class="sidebar-logo" :src="brandLogo" fit="contain" alt="" />
      <div class="sidebar-brand-label">
        <strong>若瑶安康堂</strong>
        <span>管理后台</span>
      </div>
    </div>
    <nav class="sidebar-navigation" aria-label="后台导航">
      <ElMenu
        class="sidebar-menu"
        :default-active="activeMenu"
        :default-openeds="initialOpenMenus"
        :collapse="collapsed"
        :collapse-transition="false"
        router
      >
        <template v-for="item in items" :key="item.name">
          <ElSubMenu
            v-if="menuSections[item.meta.sectionTitle]?.first === item.name"
            :index="menuSections[item.meta.sectionTitle].id"
          >
            <template #title>
              <ElIcon aria-hidden="true">{{ menuSections[item.meta.sectionTitle].icon }}</ElIcon>
              <span>{{ item.meta.sectionTitle }}</span>
            </template>
            <ElMenuItem
              v-for="entry in sectionItems(item.meta.sectionTitle)"
              :key="entry.name"
              :index="entry.name"
              :route="{ name: entry.name }"
              :aria-current="activeMenu === entry.name ? 'page' : undefined"
            >
              {{ entry.meta.title }}
            </ElMenuItem>
          </ElSubMenu>
          <ElMenuItem
            v-else-if="!item.meta.sectionTitle"
            :index="item.name"
            :route="{ name: item.name }"
            :aria-label="item.meta.title"
            :aria-current="activeMenu === item.name ? 'page' : undefined"
          >
            <ElIcon aria-hidden="true">{{ symbols[item.name] }}</ElIcon>
            <template #title>{{ item.meta.title }}</template>
          </ElMenuItem>
        </template>
      </ElMenu>
    </nav>
  </ElAside>
</template>

<style scoped lang="scss">
.sidebar {
  --sidebar-logo-size: 48px;
  flex: 0 0 12.75rem;
  min-height: 0;
  overflow: auto;
  background: var(--brand-deep);
  color: #e4eeed;
}
.sidebar-brand {
  display: flex;
  align-items: center;
  gap: var(--space-small);
  min-height: 75px;
  padding: var(--space-small) var(--space-medium);
  border-bottom: 1px solid #2b4d57;
}
.sidebar-logo {
  width: var(--sidebar-logo-size);
  height: var(--sidebar-logo-size);
  flex: none;
}
.sidebar-brand strong {
  display: block;
  color: var(--brand-paper);
  font-size: var(--font-section);
  white-space: nowrap;
}
.sidebar-brand-label span {
  display: block;
  margin-top: 2px;
  color: #b9cac9;
  font-size: var(--font-caption);
}
.sidebar-menu {
  --el-menu-bg-color: var(--brand-deep);
  --el-menu-text-color: #e4eeed;
  --el-menu-active-color: var(--brand-paper);
  --el-menu-hover-bg-color: #1a424e;
  --el-menu-item-height: 42px;
  --el-menu-base-level-padding: 12px;
  display: flex;
  width: 100%;
  flex-direction: column;
  gap: 5px;
  padding: 13px 10px;
  border: 0;
}
.sidebar-menu :deep(.el-menu-item),
.sidebar-menu :deep(.el-sub-menu__title) {
  border-radius: 7px;
}
.sidebar-menu :deep(.el-sub-menu__icon-arrow) {
  right: 10px;
  font-size: 14px;
  color: #b9cac9;
}
.sidebar-menu :deep(.el-sub-menu.is-opened > .el-sub-menu__title .el-sub-menu__icon-arrow) {
  color: var(--brand-paper);
}
.sidebar-menu :deep(.el-menu--inline) {
  margin-left: var(--space-small);
}
.sidebar-menu :deep(.el-menu--inline .el-menu-item) {
  min-width: 0;
  padding-inline: var(--space-medium);
}
.sidebar-menu :deep(.el-menu-item.is-active) {
  background: #23606a;
}
.sidebar-menu :deep(.el-menu-item .el-icon),
.sidebar-menu :deep(.el-sub-menu__title > .el-icon:first-child) {
  margin-right: var(--space-small);
}
.sidebar-menu :deep(.el-menu-tooltip__trigger) {
  padding: 0;
  justify-content: center;
}
.sidebar-menu :deep(.el-menu-tooltip__trigger .el-icon) {
  margin: 0;
}
.sidebar--collapsed .sidebar-menu {
  padding-inline: 4px;
}
.sidebar--collapsed .sidebar-menu :deep(.el-sub-menu__title) {
  justify-content: center;
  padding-inline: 0;
}
.sidebar--collapsed .sidebar-menu :deep(.el-sub-menu__title > .el-icon:first-child) {
  margin-right: 0;
}
@media (prefers-reduced-motion: reduce) {
  .sidebar-menu :deep(.el-collapse-transition-enter-active),
  .sidebar-menu :deep(.el-collapse-transition-leave-active),
  .sidebar-menu :deep(.el-sub-menu__icon-arrow) {
    transition-duration: 0s;
  }
}
.sidebar--collapsed {
  --sidebar-logo-size: 44px;
  flex-basis: 62px;
}
.sidebar--collapsed .sidebar-brand-label {
  display: none;
}
.sidebar--collapsed .sidebar-brand {
  justify-content: center;
  padding-inline: var(--space-small);
}
@media (max-width: 850px) {
  .sidebar {
    flex-basis: 11.25rem;
  }
  .sidebar--collapsed {
    flex-basis: 62px;
  }
}
@media (max-width: 640px) {
  .sidebar,
  .sidebar--collapsed {
    --sidebar-logo-size: 36px;
    display: flex;
    flex: none;
    flex-wrap: wrap;
    align-items: center;
  }
  .sidebar-brand,
  .sidebar--collapsed .sidebar-brand {
    min-height: 48px;
    padding: 6px 10px;
    border: 0;
  }
  .sidebar-brand-label {
    display: none;
  }
  .sidebar-navigation {
    flex: 1;
    min-width: 0;
  }
  .sidebar-menu {
    --el-menu-item-height: 38px;
    --el-menu-base-level-padding: 8px;
    flex-direction: row;
    flex-wrap: wrap;
    padding: 4px 8px 4px 0;
  }
  .sidebar-menu :deep(.el-sub-menu__title) {
    padding-right: 24px;
  }
  .sidebar-menu :deep(.el-sub-menu__title > .el-icon:first-child) {
    display: none;
  }
  .sidebar-menu :deep(.el-menu--inline) {
    margin-left: 0;
  }
  .sidebar--collapsed .sidebar-navigation {
    display: none;
  }
}
</style>
