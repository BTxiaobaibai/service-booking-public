<!-- 游客根节点复用 Element Plus 中文配置，单独挂载游客路由。 -->
<script setup>
import { ElConfigProvider } from 'element-plus';
import locale from 'element-plus/es/locale/lang/zh-cn';
import { RouterView } from 'vue-router';
</script>

<template>
  <ElConfigProvider :locale="locale">
    <RouterView />
  </ElConfigProvider>
</template>
