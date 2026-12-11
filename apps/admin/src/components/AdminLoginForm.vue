<!-- 后台登录表单：普通登录页与原地重新登录共用输入和错误提示。 -->
<script setup>
import { reactive, ref } from 'vue';
import { getFieldError } from '#admin-http';
import { useAdminSession } from '#admin-session';

const props = defineProps({
  initialUsername: { type: String, default: '' },
  disabled: Boolean,
});
const emit = defineEmits(['authenticated']);
const session = useAdminSession();
const form = reactive({ username: props.initialUsername, password: '' });
const fields = reactive({ username: '', password: '' });
const feedback = ref('');

// 校验登录输入，防止连点并保留明确的接口失败提示。
async function submitLogin(event) {
  if (session.busy || props.disabled) return;
  // 浏览器自动填充可能未触发输入事件，提交时从原生表单同步当前值。
  const values = new FormData(event.currentTarget);
  form.username = String(values.get('username') ?? '');
  form.password = String(values.get('password') ?? '');
  const username = form.username.trim();
  const password = form.password;
  const passwordSize = [...password].length;
  fields.username = /^[a-zA-Z0-9_]{3,32}$/.test(username)
    ? ''
    : '请输入 3 至 32 位字母、数字或下划线。';
  fields.password = passwordSize >= 15 && passwordSize <= 128 ? '' : '请输入 15 至 128 位密码。';
  feedback.value = '';
  if (fields.username || fields.password) return;

  try {
    const signedIn = await session.signIn(username, password);
    if (!signedIn) return;
    form.password = '';
    emit('authenticated');
  } catch (error) {
    fields.username = getFieldError(error, 'username');
    fields.password = getFieldError(error, 'password');
    if (fields.username || fields.password) return;
    const message = error.message || '登录未完成，请重试。';
    feedback.value = error.retryAfter
      ? message + ' 可在 ' + error.retryAfter + ' 秒后重试。'
      : message;
  }
}
</script>

<template>
  <ElAlert
    v-if="session.notice && !feedback"
    :title="session.notice.message"
    :type="session.notice.type"
    :closable="false"
    show-icon
    class="form-feedback"
  />
  <ElForm
    label-position="top"
    size="large"
    :disabled="session.busy || disabled"
    @submit.prevent="submitLogin"
  >
    <ElFormItem label="登录账号" :error="fields.username">
      <ElInput
        v-model="form.username"
        name="username"
        placeholder="请输入账号"
        autocomplete="username"
        @input="fields.username = ''"
      />
    </ElFormItem>
    <ElFormItem label="密码" :error="fields.password">
      <ElInput
        v-model="form.password"
        name="password"
        type="password"
        placeholder="请输入密码"
        autocomplete="current-password"
        show-password
        @input="fields.password = ''"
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
    <ElButton class="submit-button" type="primary" native-type="submit" :loading="session.busy"
      >登录</ElButton
    >
  </ElForm>
</template>

<style scoped lang="scss">
.form-feedback {
  margin-bottom: var(--space-medium);
}
.form-feedback.el-alert--error {
  --el-color-danger: var(--el-color-danger-dark-2);
}
.submit-button {
  width: 100%;
}
</style>
