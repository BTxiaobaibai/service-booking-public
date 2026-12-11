<!-- 共用后台外壳，游客标识和重置入口只由演示版注入。 -->
<script setup>
import { ElMessageBox } from 'element-plus';
import AdminLayout from '../src/layouts/AdminLayout.vue';
import { demoCheckInCode, demoPassword } from './fixtures/data.js';

function showGuide() {
  void ElMessageBox.alert(
    '预约 #101 的签到码为 ' +
      demoCheckInCode +
      '。初始演示密码为 ' +
      demoPassword +
      '，可用于修改和重置演示账号密码。',
    '演示操作说明',
    { confirmButtonText: '知道了' },
  ).catch(() => {});
}

async function reset() {
  try {
    await ElMessageBox.confirm('恢复初始样例，并清除这个标签页的所有演示修改。', '重置演示', {
      confirmButtonText: '确认重置',
      cancelButtonText: '继续体验',
    });
  } catch {
    return;
  }
  window.location.replace(import.meta.env.BASE_URL);
}
</script>

<template>
  <AdminLayout logout-path="/login">
    <template #workspace-notice>
      <div class="tourist-notice">
        <div class="notice-copy">
          <strong class="notice-label">游客演示</strong>
          <span>操作仅影响当前标签页，刷新恢复初始数据。</span>
        </div>
        <div class="notice-actions">
          <ElButton size="small" text type="primary" @click="showGuide">演示说明</ElButton>
          <ElButton size="small" plain @click="reset">重置演示</ElButton>
        </div>
      </div>
    </template>
  </AdminLayout>
</template>

<style scoped lang="scss">
.tourist-notice,
.notice-copy,
.notice-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-small);
}
.tourist-notice {
  justify-content: space-between;
  padding: var(--space-small) var(--space-large);
  color: var(--brand-muted);
  background: var(--brand-soft);
  border-bottom: 1px solid var(--brand-line);
}
.notice-label {
  padding: 3px 8px;
  border-radius: 4px;
  color: white;
  background: var(--brand-primary);
  font-size: var(--font-caption);
}
.notice-copy span {
  font-size: var(--font-caption);
}
.notice-actions .el-button + .el-button {
  margin-left: 0;
}
</style>
