<!-- 后台改密页：首次改密和主动修改共用表单，成功后重新登录。 -->
<script setup>
import { reactive, ref } from 'vue';
import { useRouter } from 'vue-router';
import AuthPanel from '../components/AuthPanel.vue';
import { getFieldError } from '#admin-http';
import { useAdminSession } from '#admin-session';

defineProps({ helper: { type: String, default: '' } });
const router = useRouter();
const session = useAdminSession();
const form = reactive({ oldPassword: '', newPassword: '', confirmation: '' });
const fields = reactive({ oldPassword: '', newPassword: '', confirmation: '' });
const feedback = ref('');

// 核对新密码长度和二次确认，正式修改由现有服务端接口校验。
async function submitPassword() {
  if (session.busy) return;
  const size = [...form.newPassword].length;
  fields.oldPassword = form.oldPassword ? '' : '请输入当前密码。';
  fields.newPassword = '';
  if (size < 15 || size > 128) fields.newPassword = '请输入 15 至 128 位新密码。';
  else if (form.newPassword === form.oldPassword)
    fields.newPassword = '请设置与当前密码不同的新密码。';
  fields.confirmation = form.confirmation === form.newPassword ? '' : '两次输入的新密码不一致。';
  feedback.value = '';
  if (fields.oldPassword || fields.newPassword || fields.confirmation) return;

  try {
    if (await session.updatePassword(form.oldPassword, form.newPassword)) {
      await router.replace({ name: 'login' });
    }
  } catch (error) {
    fields.oldPassword = getFieldError(error, 'old_password');
    fields.newPassword = getFieldError(error, 'new_password');
    if (fields.oldPassword || fields.newPassword) return;
    const message = error.message || '修改未完成，请重试。';
    feedback.value = error.retryAfter
      ? message + ' 可在 ' + error.retryAfter + ' 秒后重试。'
      : message;
  }
}

// 首次改密不能跳过，离开时从服务端退出临时会话。
async function leave() {
  if (session.busy) return;
  if (!session.mustChangePassword) {
    await router.push({ name: 'security' });
    return;
  }
  try {
    if (await session.signOut()) await router.replace({ name: 'login' });
  } catch (error) {
    feedback.value = error.message;
  }
}
</script>

<template>
  <AuthPanel
    :title="session.mustChangePassword ? '修改初始密码' : '修改密码'"
    description="设置新密码后，请重新登录。"
  >
    <ElAlert v-if="helper" :title="helper" class="form-feedback" type="info" :closable="false" />
    <ElForm
      label-position="top"
      size="large"
      :disabled="session.busy"
      @submit.prevent="submitPassword"
    >
      <ElFormItem
        :label="session.mustChangePassword ? '初始密码' : '当前密码'"
        :error="fields.oldPassword"
      >
        <ElInput
          v-model="form.oldPassword"
          type="password"
          autocomplete="current-password"
          placeholder="请输入当前密码"
          show-password
        />
      </ElFormItem>
      <ElFormItem label="新密码" :error="fields.newPassword">
        <ElInput
          v-model="form.newPassword"
          type="password"
          autocomplete="new-password"
          placeholder="请输入 15 至 128 位新密码"
          show-password
        />
      </ElFormItem>
      <ElFormItem label="确认新密码" :error="fields.confirmation">
        <ElInput
          v-model="form.confirmation"
          type="password"
          autocomplete="new-password"
          placeholder="请再次输入新密码"
          show-password
        />
      </ElFormItem>
      <ElAlert
        v-if="feedback"
        :title="feedback"
        type="error"
        :closable="false"
        show-icon
        class="form-feedback"
      />
      <div class="actions">
        <ElButton class="submit-button" type="primary" native-type="submit" :loading="session.busy"
          >修改密码</ElButton
        >
        <ElButton text type="primary" :disabled="session.busy" @click="leave">
          {{ session.mustChangePassword ? '返回登录' : '返回账号安全' }}
        </ElButton>
      </div>
    </ElForm>
  </AuthPanel>
</template>

<style scoped lang="scss">
.form-feedback {
  margin-bottom: var(--space-medium);
}
.actions {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-small);
}
.actions .el-button {
  margin-left: 0;
}
.submit-button {
  width: 100%;
}
</style>
