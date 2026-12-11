<!-- 后台登录页：核验本人后进入改密页或工作台。 -->
<script setup>
import { onMounted } from 'vue';
import { ElMessage } from 'element-plus';
import { useRouter } from 'vue-router';
import AdminLoginForm from '../components/AdminLoginForm.vue';
import AuthPanel from '../components/AuthPanel.vue';
import { useAdminSession } from '#admin-session';

const router = useRouter();
const session = useAdminSession();
const touristEnabled = import.meta.env.VITE_TOURIST_ENABLED === 'true';

onMounted(() => {
  const toast = session.takeNoticeToast();
  if (toast) ElMessage(toast);
});

async function enterWorkspace() {
  const name = session.mustChangePassword ? 'change-password' : 'workbench';
  await router.replace({ name });
  if (router.currentRoute.value.name === name) ElMessage.success('登录成功');
}
</script>

<template>
  <AuthPanel title="若瑶安康堂" description="管理后台" brand-title>
    <AdminLoginForm @authenticated="enterWorkspace" />
    <div v-if="touristEnabled" class="tourist-entry">
      <ElLink href="/tourist/" type="primary">游客体验</ElLink>
    </div>
  </AuthPanel>
</template>

<style scoped lang="scss">
.tourist-entry {
  margin-top: var(--space-medium);
  text-align: center;
}
</style>
