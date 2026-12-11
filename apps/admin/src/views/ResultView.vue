<!-- 后台状态页：展示权限不足、路由不存在和会话核验网络失败。 -->
<script setup>
import { computed } from 'vue';
import { useRoute, useRouter } from 'vue-router';

const route = useRoute();
const router = useRouter();
const states = {
  forbidden: { title: '当前账号没有访问权限', description: '如需开通此功能，请联系门店管理员。' },
  'not-found': { title: '页面不存在', description: '可以返回工作台重新进入。' },
  'session-unavailable': { title: '暂时无法确认登录状态', description: '请检查网络后重试。' },
};
const state = computed(() => states[route.name]);
</script>

<template>
  <ElResult icon="warning" :title="state.title" :sub-title="state.description">
    <template #extra>
      <ElButton type="primary" @click="router.replace({ name: 'workbench' })">
        {{ route.name === 'session-unavailable' ? '重试' : '返回工作台' }}
      </ElButton>
    </template>
  </ElResult>
</template>
