<!-- 后台门店管理：两个页签独立保存，成功后用接口响应更新只读预览。 -->
<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { getAdminStore, saveAdminStore, uploadStorePhoto } from '../api/store.js';
import StorePhotoGroups from '../components/StorePhotoGroups.vue';
import StoreProfileFields from '../components/StoreProfileFields.vue';
import StoreRuleFields from '../components/StoreRuleFields.vue';
import { useAdminSession } from '#admin-session';
import { useUploadPreviews } from '../utils/image-previews.js';
import {
  orderedStorePhotos,
  profileDraftFrom,
  profileValidation,
  ruleDraftFrom,
  ruleValidation,
  storeProfileChanges,
  storeRuleChanges,
} from '../utils/store-settings.js';

const session = useAdminSession();
const page = ref(null);
const canEdit = computed(() => session.canAccess(['admin']));
const store = ref(null);
const activeTab = ref('profile');
const editing = ref('');
const loading = ref(true);
const saving = ref(false);
const uploading = ref(false);
const busy = computed(() => saving.value || uploading.value);
const loadError = ref('');
const actionError = ref('');
const ruleNotice = ref('');
const profileDraft = ref(null);
const photoDraft = ref([]);
const createPhotoPreview = useUploadPreviews(() => photoDraft.value);
const rulesDraft = ref(null);
const profileBase = ref(null);
const rulesBase = ref(null);
const savedProfile = computed(() => profileDraftFrom(store.value));
const savedRules = computed(() => ruleDraftFrom(store.value));
const savedPhotos = computed(() => orderedStorePhotos(store.value?.images));
const profileDirty = computed(() =>
  Boolean(
    profileDraft.value &&
    Object.keys(storeProfileChanges(profileDraft.value, photoDraft.value, profileBase.value))
      .length,
  ),
);
const rulesDirty = computed(() =>
  Boolean(
    rulesDraft.value && Object.keys(storeRuleChanges(rulesDraft.value, rulesBase.value)).length,
  ),
);
let readRequest;
let saveRequest;
let uploadRequest;

// 未初始化时按空资料显示，其他读取故障给出重试。
async function loadStore() {
  readRequest?.abort();
  const request = new AbortController();
  readRequest = request;
  loading.value = true;
  loadError.value = '';
  try {
    const result = await getAdminStore(request.signal);
    if (!request.signal.aborted) store.value = result;
  } catch (error) {
    if (request.signal.aborted) return;
    if (error.statusCode === 404 && error.code === 300001) store.value = null;
    else loadError.value = error.message || '读取门店配置失败，请重试。';
  } finally {
    if (!request.signal.aborted) loading.value = false;
  }
}

function beginEdit(tab) {
  if (!canEdit.value || busy.value) return;
  if (tab === 'profile' && !profileDraft.value) {
    profileBase.value = store.value;
    profileDraft.value = profileDraftFrom(profileBase.value);
    photoDraft.value = [...savedPhotos.value];
  }
  if (tab === 'rules') {
    if (!store.value) return;
    if (!rulesDraft.value) {
      rulesBase.value = store.value;
      rulesDraft.value = ruleDraftFrom(rulesBase.value);
    }
  }
  editing.value = tab;
  actionError.value = '';
}

function showPreview() {
  editing.value = '';
  actionError.value = '';
}

function returnToPreview(tab) {
  showPreview();
  nextTick(() => page.value?.querySelector('[data-store-edit="' + tab + '"]')?.focus());
}

function cancelEdit(tab) {
  if (busy.value) return;
  if (tab === 'profile') {
    profileDraft.value = null;
    photoDraft.value = [];
  } else {
    rulesDraft.value = null;
  }
  returnToPreview(tab);
}

function allowTabChange() {
  return !busy.value;
}

function changePhotos(photos) {
  if (canEdit.value && editing.value === 'profile' && !busy.value) photoDraft.value = photos;
}

async function uploadPhoto(file, group) {
  if (!canEdit.value || editing.value !== 'profile' || busy.value) return;
  actionError.value = '';
  const request = new AbortController();
  uploadRequest = request;
  uploading.value = true;
  try {
    const photo = await uploadStorePhoto(file, group, request.signal);
    if (request.signal.aborted) return;
    // 关联在保存资料时一起提交。Logo 在当前草稿中只保留一张。
    if (group === 'logo') {
      photoDraft.value = photoDraft.value.filter((item) => item.usage_location !== 'logo');
    }
    photoDraft.value.push({
      ...photo,
      usage_location: group,
      caption: '',
      is_visible: true,
      localPreviewUrl: createPhotoPreview(file),
    });
    ElMessage.success('图片已上传，保存资料后生效。');
  } catch (error) {
    if (!request.signal.aborted) {
      actionError.value = session.reauthRequired
        ? '登录恢复后，请重新选择要上传的图片。'
        : error.message || '图片上传失败，请重试。';
    }
  } finally {
    if (!request.signal.aborted) uploading.value = false;
  }
}

async function saveTab(tab) {
  if (!canEdit.value || busy.value || editing.value !== tab) return;
  const isProfile = tab === 'profile';
  actionError.value = isProfile
    ? profileValidation(profileDraft.value)
    : ruleValidation(rulesDraft.value);
  if (actionError.value) return;
  const changes = isProfile
    ? storeProfileChanges(profileDraft.value, photoDraft.value, profileBase.value)
    : storeRuleChanges(rulesDraft.value, rulesBase.value);
  if (!Object.keys(changes).length) {
    cancelEdit(tab);
    return;
  }

  const previousCapacity = store.value?.booking_capacity;
  const request = new AbortController();
  saveRequest = request;
  saving.value = true;
  try {
    const result = await saveAdminStore(changes, request.signal);
    if (request.signal.aborted) return;
    store.value = result;
    if (isProfile) {
      profileDraft.value = null;
      photoDraft.value = [];
      ElMessage.success('门店资料已保存。');
    } else {
      rulesDraft.value = null;
      ruleNotice.value =
        '规则已生效。新选时、新预约和改约按当前规则校验，已有预约与已生成限制保留。';
      if (result.booking_capacity < previousCapacity) {
        ruleNotice.value +=
          '同时预约容量已调为 ' + result.booking_capacity + ' 笔，已占满的时段暂停接受新预约。';
      }
      ElMessage.success('预约规则已保存。');
    }
    returnToPreview(tab);
  } catch (error) {
    if (!request.signal.aborted) actionError.value = error.message || '保存失败，请重试。';
  } finally {
    if (!request.signal.aborted) saving.value = false;
  }
}

onMounted(loadStore);
onBeforeUnmount(() => {
  readRequest?.abort();
  saveRequest?.abort();
  uploadRequest?.abort();
});
</script>

<template>
  <section ref="page" aria-labelledby="store-heading">
    <h1 id="store-heading" class="page-heading">门店管理</h1>
    <ElSkeleton v-if="loading" :rows="5" animated />
    <div v-else-if="loadError" class="store-load-failed">
      <ElAlert :title="loadError" type="error" :closable="false" show-icon />
      <ElButton @click="loadStore">重试</ElButton>
    </div>
    <ElTabs
      v-else
      v-model="activeTab"
      class="store-settings"
      :before-leave="allowTabChange"
      @tab-change="showPreview"
    >
      <ElTabPane name="profile">
        <template #label>
          <ElBadge
            :is-dot="profileDirty"
            :hidden="!profileDirty"
            :aria-label="profileDirty ? '门店资料，有未保存修改' : undefined"
            >门店资料</ElBadge
          >
        </template>
        <div v-if="activeTab === 'profile'">
          <section class="store-section">
            <div class="store-section-header">
              <h2>{{ editing === 'profile' ? '修改门店资料' : '基本资料' }}</h2>
              <ElButton
                v-if="canEdit && editing !== 'profile'"
                type="primary"
                aria-label="修改门店资料"
                data-store-edit="profile"
                @click="beginEdit('profile')"
                >修改</ElButton
              >
            </div>
            <StoreProfileFields
              :saved="savedProfile"
              :model-value="editing === 'profile' ? profileDraft : null"
              :disabled="busy"
            />
          </section>
          <StorePhotoGroups
            :photos="editing === 'profile' ? photoDraft : savedPhotos"
            :editing="editing === 'profile'"
            :busy="busy"
            :uploading="uploading"
            @upload="uploadPhoto"
            @change="changePhotos"
          />
          <div v-if="editing === 'profile'" class="store-footer">
            <p v-if="actionError" class="store-error" role="alert">{{ actionError }}</p>
            <ElButton :disabled="busy" @click="cancelEdit('profile')">取消</ElButton>
            <ElButton
              type="primary"
              :loading="saving"
              :disabled="uploading"
              @click="saveTab('profile')"
              >保存资料</ElButton
            >
          </div>
        </div>
      </ElTabPane>
      <ElTabPane name="rules">
        <template #label>
          <ElBadge
            :is-dot="rulesDirty"
            :hidden="!rulesDirty"
            :aria-label="rulesDirty ? '预约规则，有未保存修改' : undefined"
            >预约规则</ElBadge
          >
        </template>
        <div v-if="activeTab === 'rules'">
          <div v-if="!store" class="store-rule-notice">
            <ElAlert
              title="请先保存门店名称和营业时间，再设置预约规则。"
              type="info"
              :closable="false"
              show-icon
            />
          </div>
          <div v-else-if="editing === 'rules'" class="store-rule-notice">
            <ElAlert
              title="规则生效范围"
              description="保存后，新选时、新预约和改约按新规则校验。新发生的临期取消和爽约按保存后的规则处理，已有预约与已生成限制保留。"
              type="info"
              :closable="false"
              show-icon
            />
          </div>
          <StoreRuleFields
            :saved="savedRules"
            :model-value="editing === 'rules' ? rulesDraft : null"
            :disabled="busy"
          >
            <template #action>
              <ElButton
                v-if="canEdit && store && editing !== 'rules'"
                type="primary"
                aria-label="修改预约规则"
                data-store-edit="rules"
                @click="beginEdit('rules')"
                >修改</ElButton
              >
            </template>
            <template v-if="ruleNotice" #saved-notice>
              <ElAlert
                class="store-effective-notice"
                :title="ruleNotice"
                type="success"
                :closable="false"
                show-icon
              />
            </template>
          </StoreRuleFields>
          <div v-if="editing === 'rules'" class="store-footer">
            <p v-if="actionError" class="store-error" role="alert">{{ actionError }}</p>
            <ElButton :disabled="busy" @click="cancelEdit('rules')">取消</ElButton>
            <ElButton type="primary" :loading="saving" @click="saveTab('rules')">保存规则</ElButton>
          </div>
        </div>
      </ElTabPane>
    </ElTabs>
  </section>
</template>

<style scoped lang="scss">
.store-settings {
  --el-tabs-header-height: 42px;
  border: 1px solid var(--brand-line);
  border-radius: 5px;
  background: var(--brand-card);
}

.store-settings :deep(.el-tabs__header) {
  margin: 0;
  padding: 0 var(--space-medium);
}

.store-settings :deep(.el-tabs__nav-wrap::after) {
  height: 1px;
  background: var(--brand-line);
}

.store-settings :deep(.el-badge__content.is-fixed) {
  top: 4px;
}

.store-load-failed {
  display: flex;
  align-items: flex-start;
  gap: var(--space-small);
}

.store-section,
.store-settings :deep(.store-section) {
  padding: 14px var(--space-medium);
}

.store-settings :deep(.store-section + .store-section) {
  border-top: 1px solid var(--brand-line);
}

.store-settings :deep(.store-section-header) {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-small);
  margin-bottom: var(--space-small);
}

.store-settings :deep(h2) {
  color: var(--brand-deep);
  font-size: var(--font-emphasis);
}

.store-settings :deep(.store-read-fields),
.store-settings :deep(.store-form-fields) {
  display: flex;
  flex-wrap: wrap;
}

.store-settings :deep(.store-read-fields > div) {
  display: flex;
  flex: 0 0 50%;
  gap: var(--space-small);
  min-width: 0;
  padding: 8px;
  border-top: 1px solid var(--brand-line);
}

.store-settings :deep(.store-read-fields dt) {
  flex: none;
  width: 5em;
  color: var(--brand-muted);
}

.store-settings :deep(.store-read-fields dd) {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.store-settings :deep(.store-form-fields) {
  gap: 8px var(--space-medium);
}

.store-settings :deep(.store-form-fields .el-form-item) {
  flex: 0 0 calc((100% - var(--space-medium)) / 2);
  min-width: 0;
  margin-bottom: 0;
}

.store-settings :deep(.store-read-fields .store-full),
.store-settings :deep(.store-form-fields .store-full) {
  flex-basis: 100%;
}

.store-settings :deep(.store-read-fields.store-rule-fields > div) {
  flex-basis: 33.333%;
  flex-wrap: wrap;
}

.store-settings :deep(.store-rule-fields dt) {
  width: auto;
}

.store-settings :deep(.store-form-fields.store-rule-fields .el-form-item) {
  flex-basis: calc((100% - 2 * var(--space-medium)) / 3);
}

.store-settings :deep(.store-hours),
.store-settings :deep(.store-number) {
  display: flex;
  width: 100%;
  align-items: center;
  gap: var(--space-small);
}

.store-settings :deep(.store-hours .el-select),
.store-settings :deep(.store-number .el-input-number) {
  flex: 1;
  min-width: 0;
}

.store-settings :deep(.store-number span),
.store-settings :deep(.store-field-help) {
  color: var(--brand-muted);
  font-size: var(--font-caption);
}

.store-settings :deep(.store-field-help) {
  line-height: 1.5;
}

.store-rule-notice {
  margin: 14px var(--space-medium) 0;
}

.store-effective-notice {
  --el-color-success: var(--brand-primary);
  --el-color-success-light-9: var(--brand-soft);
  margin-bottom: var(--space-small);
}

.store-footer {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  align-items: center;
  gap: var(--space-small);
  padding: 12px var(--space-medium);
  border-top: 1px solid var(--brand-line);
}

.store-footer .el-button {
  margin-left: 0;
}

.store-error {
  flex: 1 1 240px;
  color: var(--el-color-danger-dark-2);
}

@media (max-width: 1080px) {
  .store-settings :deep(.store-read-fields.store-rule-fields > div) {
    flex-basis: 50%;
  }
  .store-settings :deep(.store-form-fields.store-rule-fields .el-form-item) {
    flex-basis: calc((100% - var(--space-medium)) / 2);
  }
}

@media (max-width: 640px) {
  .store-settings :deep(.store-read-fields > div),
  .store-settings :deep(.store-form-fields .el-form-item),
  .store-settings :deep(.store-read-fields.store-rule-fields > div),
  .store-settings :deep(.store-form-fields.store-rule-fields .el-form-item) {
    flex-basis: 100%;
  }
}
</style>
