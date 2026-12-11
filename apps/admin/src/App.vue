<!-- 后台应用根节点：显示路由页面及首次会话核验状态。 -->
<script setup>
import { ElConfigProvider } from 'element-plus';
import locale from 'element-plus/es/locale/lang/zh-cn';
import { RouterView, useRoute } from 'vue-router';
import AdminReauthDialog from './components/AdminReauthDialog.vue';

const route = useRoute();
</script>

<template>
  <ElConfigProvider :locale="locale">
    <div v-if="route.matched.length === 0" class="app-loading" role="status">正在检查登录状态…</div>
    <RouterView v-else />
    <AdminReauthDialog />
  </ElConfigProvider>
</template>
