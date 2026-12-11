<!-- PC 本人资料：预览后台身份，更换头像或修改显示名称。 -->
<script setup>
import { ElMessage } from 'element-plus';
import { computed, onBeforeUnmount, ref } from 'vue';
import { saveAdminAvatar, saveAdminProfile } from '../api/auth.js';
import { useAdminSession } from '#admin-session';
import { imagePreviewUrl } from '../utils/image-previews.js';

const session = useAdminSession();
const editing = ref('');
const dialogOpen = ref(false);
const displayName = ref('');
const avatarFile = ref(null);
const previewUrl = ref('');
const upload = ref(null);
const saving = ref(false);
const errorText = ref('');
let activeSave;

const avatarUrl = computed(() => imagePreviewUrl(session.account?.avatar));
const initials = computed(() =>
  (session.account?.display_name || session.account?.username || '账').slice(0, 1),
);

// 释放临时头像预览，选择下一张图和离开资料页时都执行。
function clearPreview() {
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value);
  previewUrl.value = '';
  avatarFile.value = null;
}

// 每次打开表单，从当前已经保存的本人资料开始。
function startEdit(field) {
  clearPreview();
  editing.value = field;
  errorText.value = '';
  displayName.value = session.account?.display_name || '';
  dialogOpen.value = true;
}

// 上传前校验已有接口支持的图片格式和单文件大小。
function selectAvatar(file) {
  upload.value?.clearFiles();
  clearPreview();
  const image = file.raw;
  const allowedTypes = ['image/jpeg', 'image/png', 'image/webp'];
  errorText.value = '';
  if (!image || !allowedTypes.includes(image.type)) {
    errorText.value = '请选择 JPG、PNG 或 WebP 图片。';
    return;
  }
  if (!image.size || image.size > 5 * 1024 * 1024) {
    errorText.value = '请选择不超过 5 MB 的有效图片。';
    return;
  }
  avatarFile.value = image;
  previewUrl.value = URL.createObjectURL(image);
}

// 只提交正在修改的一项，成功后用服务器返回的资料刷新页面和顶栏。
async function save() {
  if (saving.value) return;
  const isAvatar = editing.value === 'avatar';
  const name = displayName.value.trim();
  if (isAvatar && !avatarFile.value) {
    errorText.value = '请先选择图片。';
    return;
  }
  if (!isAvatar && (!name || name.length > 50)) {
    errorText.value = '请输入 1–50 个字符的显示名称。';
    return;
  }
  const accessToken = session.getAccessToken();
  const controller = new AbortController();
  activeSave = controller;
  saving.value = true;
  errorText.value = '';
  try {
    const data = isAvatar
      ? await saveAdminAvatar(avatarFile.value, controller.signal)
      : await saveAdminProfile(name, controller.signal);
    if (controller.signal.aborted || !session.applySavedProfile(data, accessToken)) return;
    dialogOpen.value = false;
    ElMessage.success(isAvatar ? '头像已更新' : '显示名称已保存');
  } catch (error) {
    if (controller.signal.aborted) return;
    if (isAvatar && session.reauthRequired) {
      clearPreview();
      errorText.value = '登录恢复后，请重新选择头像。';
    } else {
      errorText.value = error.message || '保存失败，请重试。';
    }
  } finally {
    saving.value = false;
    activeSave = undefined;
  }
}

// 离开页面时清理预览，避免已结束的编辑覆盖当前资料。
onBeforeUnmount(() => {
  activeSave?.abort();
  clearPreview();
});
</script>

<template>
  <section aria-labelledby="profile-heading">
    <h1 id="profile-heading" class="page-heading">个人资料</h1>
    <dl class="profile-list">
      <div class="profile-row">
        <dt>头像</dt>
        <dd>
          <ElAvatar :src="avatarUrl" :size="56">{{ initials }}</ElAvatar>
        </dd>
        <ElButton @click="startEdit('avatar')">更换头像</ElButton>
      </div>
      <div class="profile-row">
        <dt>显示名称</dt>
        <dd>{{ session.account?.display_name || '—' }}</dd>
        <ElButton @click="startEdit('name')">修改</ElButton>
      </div>
      <div class="profile-row">
        <dt>登录账号</dt>
        <dd>{{ session.account?.username }}</dd>
      </div>
      <div class="profile-row">
        <dt>账号角色</dt>
        <dd>
          <ElTag effect="plain">{{ session.roleLabel }}</ElTag>
        </dd>
      </div>
    </dl>

    <ElDialog
      v-model="dialogOpen"
      :title="editing === 'avatar' ? '更换头像' : '修改显示名称'"
      width="min(440px, calc(100vw - 32px))"
      :show-close="!saving"
      :close-on-click-modal="false"
      :close-on-press-escape="!saving"
      @closed="clearPreview"
    >
      <div v-if="editing === 'avatar'" class="avatar-editor">
        <ElAvatar :size="72" :src="previewUrl || avatarUrl">{{ initials }}</ElAvatar>
        <ElUpload
          ref="upload"
          accept="image/jpeg,image/png,image/webp"
          :auto-upload="false"
          :show-file-list="false"
          :disabled="saving"
          :on-change="selectAvatar"
        >
          <ElButton :disabled="saving">选择图片</ElButton>
          <template #tip><p class="profile-hint">JPG、PNG 或 WebP，最大 5 MB</p></template>
        </ElUpload>
      </div>
      <ElForm v-else label-position="top" @submit.prevent="save">
        <ElFormItem label="显示名称">
          <ElInput v-model="displayName" maxlength="50" :disabled="saving" />
        </ElFormItem>
      </ElForm>
      <ElAlert v-if="errorText" :title="errorText" type="error" :closable="false" show-icon />
      <template #footer>
        <ElButton :disabled="saving" @click="dialogOpen = false">取消</ElButton>
        <ElButton type="primary" :loading="saving" @click="save">保存</ElButton>
      </template>
    </ElDialog>
  </section>
</template>

<style scoped lang="scss">
.profile-list {
  margin: 0;
  max-width: 780px;
  padding: 0 var(--space-medium);
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: var(--el-border-radius-base);
}
.profile-row {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 60px;
  padding: 10px 0;
}
.profile-row + .profile-row {
  border-top: 1px solid var(--el-border-color-light);
}
dt {
  flex: 0 0 5em;
}
dd {
  flex: 1 1 auto;
  min-width: 0;
  margin: 0;
  overflow-wrap: anywhere;
}
.avatar-editor {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 16px;
  margin-bottom: 12px;
}
.profile-hint {
  margin: 6px 0 0;
  color: var(--el-text-color-secondary);
}
</style>
