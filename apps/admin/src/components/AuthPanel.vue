<!-- 后台认证布局：登录和改密共用品牌头部及弹性宽度。 -->
<script setup>
import brandLogo from '../assets/brand-logo.png';

defineProps({
  title: { type: String, required: true },
  description: { type: String, required: true },
  brandTitle: Boolean,
});
</script>

<template>
  <main class="auth-screen">
    <ElCard class="auth-panel" shadow="always" aria-labelledby="auth-title">
      <header class="auth-heading">
        <ElImage class="auth-logo" :src="brandLogo" fit="contain" alt="" />
        <h1 id="auth-title" :class="{ 'brand-title': brandTitle }">{{ title }}</h1>
        <p>{{ description }}</p>
      </header>
      <slot />
    </ElCard>
  </main>
</template>

<style scoped lang="scss">
.auth-screen {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
  min-height: 100dvh;
  padding: var(--space-large) var(--space-medium);
  background: var(--brand-bg);
}
.auth-panel {
  width: 100%;
  max-width: 375px;
  --el-card-padding: var(--space-large);
  --el-card-border-color: var(--brand-line);
  --el-card-border-radius: 14px;
  --el-card-bg-color: var(--brand-card);
  --el-box-shadow-light: 0 10px 30px #092f3b0a;
}
.auth-heading {
  margin-bottom: var(--space-large);
  text-align: center;
}
.auth-logo {
  display: block;
  width: 80px;
  height: 80px;
  margin: 0 auto var(--space-small);
}
.auth-heading h1 {
  color: var(--brand-deep);
  font-size: var(--font-page);
  line-height: 1.3;
}
.auth-heading .brand-title {
  font-size: var(--font-brand);
  white-space: nowrap;
}
.auth-heading p {
  margin-top: var(--space-small);
  color: var(--brand-muted);
}
@media (max-width: 420px) {
  .auth-panel :deep(.el-card__body) {
    padding-inline: var(--space-medium);
  }
  .auth-logo {
    width: 72px;
    height: 72px;
  }
  .auth-heading .brand-title {
    font-size: var(--font-brand-compact);
  }
}
</style>
