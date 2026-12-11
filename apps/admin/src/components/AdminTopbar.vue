<!-- 后台顶部栏：提供侧栏切换、当前位置和当前账号菜单。 -->
<script setup>
import { computed } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useAdminSession } from '#admin-session';
import { imagePreviewUrl } from '../utils/image-previews.js';

defineProps({ collapsed: Boolean });
const emit = defineEmits(['toggleSidebar', 'logout']);
const router = useRouter();
const route = useRoute();
const session = useAdminSession();
const name = computed(
  () => session.account?.display_name || session.account?.username || '后台账号',
);
const avatarUrl = computed(() => imagePreviewUrl(session.account?.avatar));

// 个人中心入口由当前账号触发，退出交给布局统一处理。
function runAccountAction(action) {
  if (action === 'profile') void router.push({ name: 'personal-profile' });
  if (action === 'password') void router.push({ name: 'change-password' });
  if (action === 'logout') emit('logout');
}
</script>

<template>
  <ElHeader class="topbar" height="auto">
    <div class="location">
      <ElButton
        class="sidebar-toggle"
        text
        aria-controls="admin-sidebar"
        :aria-expanded="!collapsed"
        :aria-label="collapsed ? '展开侧栏' : '折叠侧栏'"
        @click="emit('toggleSidebar')"
      >
        <span aria-hidden="true">☰</span>
      </ElButton>
      <ElBreadcrumb class="breadcrumb" separator="/" aria-label="当前位置">
        <ElBreadcrumbItem>
          <RouterLink v-if="route.name !== 'workbench'" :to="{ name: 'workbench' }">
            工作台
          </RouterLink>
          <span v-else aria-current="page">工作台</span>
        </ElBreadcrumbItem>
        <ElBreadcrumbItem v-if="route.meta.sectionTitle">
          <RouterLink v-if="route.meta.parentTab" :to="{ name: route.meta.parentTab }">
            {{ route.meta.sectionTitle }}
          </RouterLink>
          <span v-else>{{ route.meta.sectionTitle }}</span>
        </ElBreadcrumbItem>
        <ElBreadcrumbItem v-if="route.name !== 'workbench'">
          <span aria-current="page">{{ route.meta.title }}</span>
        </ElBreadcrumbItem>
      </ElBreadcrumb>
    </div>
    <ElDropdown trigger="click" @command="runAccountAction">
      <ElButton class="account-button" text aria-label="个人中心">
        <ElAvatar :size="28" :src="avatarUrl">{{ name.slice(0, 1) }}</ElAvatar>
        <span class="account-name">{{ name }}</span>
        <span aria-hidden="true">⌄</span>
      </ElButton>
      <template #dropdown>
        <ElDropdownMenu>
          <ElDropdownItem disabled>{{ session.roleLabel }}</ElDropdownItem>
          <ElDropdownItem command="profile">个人资料</ElDropdownItem>
          <ElDropdownItem command="password">修改密码</ElDropdownItem>
          <ElDropdownItem divided command="logout" :disabled="session.busy"
            >退出登录</ElDropdownItem
          >
        </ElDropdownMenu>
      </template>
    </ElDropdown>
  </ElHeader>
</template>

<style scoped lang="scss">
.topbar {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  min-height: 52px;
  padding: 6px 18px;
  border-bottom: 1px solid var(--brand-line);
  background: var(--brand-card);
}

.location,
.account-button :deep(> span) {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.breadcrumb {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 0;
  line-height: 1.3;
}
.breadcrumb :deep(.el-breadcrumb__separator) {
  margin-inline: 6px;
}
.breadcrumb a {
  color: var(--brand-muted);
  font-weight: 400;
  text-decoration: none;
}
.breadcrumb [aria-current='page'] {
  color: var(--brand-text);
  font-weight: 600;
}
.breadcrumb a:hover {
  text-decoration: underline;
}
.account-button {
  height: auto;
  min-width: 0;
  padding: 5px;
  --el-fill-color-light: var(--brand-soft);
}
.account-button .el-avatar {
  flex: none;
  color: var(--brand-primary);
  background: var(--brand-soft);
}
.account-name {
  max-width: 140px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

@media (max-width: 480px) {
  .topbar {
    padding-inline: 7px;
  }
  .location {
    gap: 5px;
  }
  .sidebar-toggle {
    width: 30px;
    padding-inline: 0;
  }
  .breadcrumb :deep(.el-breadcrumb__separator) {
    margin-inline: 4px;
  }
  .account-name {
    max-width: 68px;
  }
}
@media (max-width: 360px) {
  .account-name {
    display: none;
  }
}
</style>
