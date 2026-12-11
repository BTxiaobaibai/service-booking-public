<!-- 后台重新登录：保留当前页，核验账号后恢复或退出旧工作区。 -->
<script setup>
import { ElMessage } from 'element-plus';
import { onBeforeUnmount, watch } from 'vue';
import { useRouter } from 'vue-router';
import { useAdminSession } from '#admin-session';
import AdminLoginForm from './AdminLoginForm.vue';

const router = useRouter();
const session = useAdminSession();
const background = new Set();
const overlayClass = 'admin-reauth-mask';
let observer;

// 图片预览、下拉菜单也可能直接挂在 body 上，和后台页面一起暂停交互。
function lockBackground() {
  for (const element of document.body.children) {
    if (
      element instanceof HTMLElement &&
      !element.inert &&
      !element.classList.contains(overlayClass)
    ) {
      element.inert = true;
      background.add(element);
    }
  }
}

function unlockBackground() {
  observer?.disconnect();
  observer = undefined;
  for (const element of background) element.inert = false;
  background.clear();
}

watch(
  () => session.workspaceLocked,
  (locked) => {
    if (!locked) {
      unlockBackground();
      return;
    }
    observer = new MutationObserver(lockBackground);
    observer.observe(document.body, { childList: true });
    lockBackground();
  },
  { flush: 'post' },
);
onBeforeUnmount(unlockBackground);

watch(
  () => session.workspaceRedirect,
  async (name) => {
    if (!name) return;
    await router.replace({ name });
    if (session.workspaceRedirect === name && router.currentRoute.value.name === name) {
      session.workspaceRedirect = '';
    }
  },
);

function showSuccess() {
  ElMessage.success('登录成功');
}
</script>

<template>
  <ElDialog
    :model-value="session.workspaceLocked"
    title="重新登录"
    width="min(420px, calc(100vw - 32px))"
    :modal-class="overlayClass"
    :z-index="20000"
    append-to-body
    align-center
    destroy-on-close
    :show-close="false"
    :close-on-press-escape="false"
    :close-on-click-modal="false"
  >
    <ElAlert
      title="登录已过期，请重新登录。编辑内容已保留。"
      type="error"
      :closable="false"
      show-icon
      class="reauth-notice"
    />
    <AdminLoginForm
      :initial-username="session.account?.username || ''"
      :disabled="Boolean(session.workspaceRedirect)"
      @authenticated="showSuccess"
    />
    <div class="reauth-footer">
      <p>换用其他账号会清除当前编辑。</p>
      <ElButton
        text
        :disabled="session.busy || Boolean(session.workspaceRedirect)"
        @click="session.leaveLockedWorkspace()"
      >
        放弃编辑并退出
      </ElButton>
    </div>
  </ElDialog>
</template>

<style scoped lang="scss">
:global(.admin-reauth-mask.el-overlay) {
  background-color: var(--brand-bg);
}

.reauth-notice {
  margin-bottom: var(--space-medium);
  --el-color-danger: var(--el-color-danger-dark-2);
}

.reauth-footer {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: var(--space-small);
  margin-top: var(--space-small);
  color: var(--brand-muted);
}
</style>
