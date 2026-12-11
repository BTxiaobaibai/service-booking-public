<!-- 账号安全页：查看本人账号和角色，进入修改密码流程。 -->
<script setup>
import { useRouter } from 'vue-router';
import { useAdminSession } from '#admin-session';

const router = useRouter();
const session = useAdminSession();
</script>

<template>
  <section>
    <h1 class="page-heading">账号安全</h1>
    <ElDescriptions class="security-info" :column="1" :label-width="96">
      <ElDescriptionsItem label="登录账号">{{ session.account?.username }}</ElDescriptionsItem>
      <ElDescriptionsItem label="账号角色">
        {{ session.roleLabel }}
      </ElDescriptionsItem>
      <ElDescriptionsItem label="登录密码">
        <ElButton @click="router.push({ name: 'change-password' })">修改密码</ElButton>
      </ElDescriptionsItem>
    </ElDescriptions>
  </section>
</template>

<style scoped lang="scss">
.security-info {
  max-width: 680px;
}
.security-info :deep(.el-descriptions__body) {
  background: transparent;
}
.security-info :deep(.el-descriptions__cell) {
  padding: var(--space-small) 0;
  border-bottom: 1px solid var(--brand-line);
}
.security-info :deep(.el-descriptions__content) {
  overflow-wrap: anywhere;
}
</style>
