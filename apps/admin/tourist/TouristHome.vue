<!-- 游客退出或演示改密后从这里重新进入，沿用当前标签页的样例。 -->
<script setup>
import { useRouter } from 'vue-router';
import AuthPanel from '../src/components/AuthPanel.vue';
import { useAdminSession } from './session.js';

const router = useRouter();
const session = useAdminSession();

function enter() {
  session.enter();
  void router.replace({ name: 'workbench' });
}
</script>

<template>
  <AuthPanel title="若瑶安康堂" description="游客演示" brand-title>
    <ElButton type="primary" class="enter" @click="enter">进入游客工作台</ElButton>
  </AuthPanel>
</template>

<style scoped lang="scss">
.enter {
  width: 100%;
}
</style>
