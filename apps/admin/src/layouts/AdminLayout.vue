<!-- 管理后台外壳：固定顶部导航和页签，内容区独立滚动。 -->
<script setup>
import { ref } from 'vue';
import { RouterView, useRouter } from 'vue-router';
import AdminSidebar from '../components/AdminSidebar.vue';
import AdminTopbar from '../components/AdminTopbar.vue';
import PageTabs from '../components/PageTabs.vue';
import { useAdminSession } from '#admin-session';

const props = defineProps({ logoutPath: { type: String, default: '' } });
const router = useRouter();
const session = useAdminSession();
const collapsed = ref(false);
const logoutError = ref('');

// 会话退出后，跨应用地址使用整页导航，正式版继续交给其路由器。
async function logout() {
  logoutError.value = '';
  try {
    if (!(await session.signOut())) return;
    if (props.logoutPath) window.location.replace(props.logoutPath);
    else await router.replace({ name: 'login' });
  } catch (error) {
    logoutError.value = error.message;
  }
}
</script>

<template>
  <!-- 会话清除后先卸载受保护内容，避免页签重置时重新挂载旧业务页。 -->
  <ElContainer
    v-if="session.account && !session.workspaceRedirect && !session.mustChangePassword"
    class="admin-layout"
    :class="{ 'is-locked': session.reauthRequired }"
  >
    <AdminSidebar :collapsed="collapsed" />
    <ElContainer class="admin-main" direction="vertical">
      <AdminTopbar
        :collapsed="collapsed"
        @toggle-sidebar="collapsed = !collapsed"
        @logout="logout"
      />
      <slot name="workspace-notice" />
      <PageTabs>
        <ElMain class="admin-content">
          <ElAlert
            v-if="logoutError"
            :title="logoutError"
            type="error"
            show-icon
            @close="logoutError = ''"
          />
          <RouterView />
        </ElMain>
      </PageTabs>
    </ElContainer>
  </ElContainer>
</template>

<style scoped lang="scss">
.admin-layout {
  width: 100%;
  height: 100vh;
  height: 100dvh;
}

.admin-layout.is-locked {
  visibility: hidden;
}

.admin-main {
  flex: 1;
  min-width: 0;
  min-height: 0;
}

.admin-content {
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow: auto;
  padding: var(--space-large);
  background: var(--brand-paper);
}

.admin-content .el-alert {
  margin-bottom: var(--space-medium);
}

@media (max-width: 640px) {
  .admin-layout {
    flex-direction: column;
  }
  .admin-content {
    padding: var(--space-medium) var(--space-medium) var(--space-large);
  }
}
</style>
