<!-- 项目详情：默认展示已保存资料，在本页编辑或新增并维护图片草稿。 -->
<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  deleteAdminService,
  getAdminService,
  listAdminCategories,
  saveAdminService,
  uploadServicePhoto,
} from '../api/services.js';
import ServicePictures from '../components/ServicePictures.vue';
import { useAdminSession } from '#admin-session';
import { useUploadPreviews } from '../utils/image-previews.js';
import { confirmServicePublish } from '../utils/service-publish.js';
import {
  maxSort,
  priceInYuan,
  serviceChanges,
  serviceDraft,
  serviceDraftError,
  servicePhotos,
  serviceTypeLabel,
  serviceTypes,
} from '../utils/service-project.js';

const props = defineProps({ serviceId: { type: Number, default: null } });
const router = useRouter();
const session = useAdminSession();
const canDelete = computed(() => session.canAccess(['admin']));
const saved = ref(null);
const draft = ref(null);
const editing = ref(false);
const photoDraft = ref(servicePhotos(null));
const createPhotoPreview = useUploadPreviews(() => Object.values(photoDraft.value).flat());
const categories = ref([]);
const readingCategories = ref(false);
const categoryError = ref('');
const reading = ref(false);
const readError = ref('');
const working = ref(false);
const uploading = ref(false);
const actionError = ref('');
const editButton = ref(null);
const busy = computed(() => working.value || uploading.value);
const displayedPhotos = computed(() =>
  editing.value ? photoDraft.value : servicePhotos(saved.value),
);
const choices = computed(() =>
  categories.value.filter((item) => item.business_type === draft.value?.business_type),
);
const title = computed(() => {
  if (!props.serviceId) return '新增项目';
  return editing.value ? '修改项目' : saved.value?.name || '项目详情';
});
let detailRequest;
let categoryRequest;
let writeRequest;
let uploadRequest;

async function loadDetail(id) {
  detailRequest?.abort();
  const request = new AbortController();
  detailRequest = request;
  reading.value = true;
  readError.value = '';
  try {
    const result = await getAdminService(id, request.signal);
    if (!request.signal.aborted) saved.value = result;
  } catch (error) {
    if (!request.signal.aborted) readError.value = error.message || '读取项目失败，请重试。';
  } finally {
    if (!request.signal.aborted) reading.value = false;
  }
}

async function loadCategories() {
  categoryRequest?.abort();
  const request = new AbortController();
  categoryRequest = request;
  readingCategories.value = true;
  categoryError.value = '';
  try {
    const result = await listAdminCategories(request.signal);
    if (!request.signal.aborted) categories.value = result;
  } catch (error) {
    if (!request.signal.aborted) categoryError.value = error.message || '读取分类失败，请重试。';
  } finally {
    if (!request.signal.aborted) readingCategories.value = false;
  }
}

function edit() {
  if (busy.value) return;
  draft.value = serviceDraft(saved.value);
  photoDraft.value = servicePhotos(saved.value);
  editing.value = true;
  actionError.value = '';
  void loadCategories();
}

function abortRequests() {
  detailRequest?.abort();
  categoryRequest?.abort();
  writeRequest?.abort();
  uploadRequest?.abort();
}

watch(
  () => props.serviceId,
  (id) => {
    abortRequests();
    draft.value = null;
    photoDraft.value = servicePhotos(null);
    actionError.value = '';
    reading.value = false;
    readError.value = '';
    editing.value = false;
    uploading.value = false;
    working.value = false;
    if (id && saved.value?.id === id) return;
    saved.value = null;
    if (id) void loadDetail(id);
    else edit();
  },
  { immediate: true },
);
onBeforeUnmount(abortRequests);

function returnToList() {
  void router.push({ name: 'service-list' });
}

function preview() {
  editing.value = false;
  draft.value = null;
  photoDraft.value = servicePhotos(null);
  actionError.value = '';
  void nextTick(() => editButton.value?.querySelector('button')?.focus());
}

function cancel() {
  if (busy.value) return;
  categoryRequest?.abort();
  if (props.serviceId) preview();
  else returnToList();
}

function updateType() {
  draft.value.category_id = null;
  draft.value.duration_minutes = null;
}

function changePictures(group, photos) {
  if (editing.value && !busy.value) photoDraft.value[group] = photos;
}

async function upload(file, group) {
  if (!editing.value || busy.value) return;
  const request = new AbortController();
  uploadRequest = request;
  uploading.value = true;
  actionError.value = '';
  try {
    const result = await uploadServicePhoto(file, group, request.signal);
    if (request.signal.aborted) return;
    const photo = {
      ...result,
      caption: '',
      is_visible: true,
      localPreviewUrl: createPhotoPreview(file),
    };
    if (group === 'detail') photoDraft.value.detail.push(photo);
    else photoDraft.value[group] = [photo];
    ElMessage.success('图片已上传，保存项目后生效。');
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

async function save() {
  if (!editing.value || busy.value || readingCategories.value || categoryError.value) return;
  actionError.value = serviceDraftError(draft.value, categories.value);
  if (actionError.value) return;
  const changes = serviceChanges(draft.value, photoDraft.value, saved.value);
  if (!Object.keys(changes).length) {
    preview();
    return;
  }
  const id = props.serviceId;
  const request = new AbortController();
  writeRequest = request;
  working.value = true;
  try {
    const result = await saveAdminService(id, changes, request.signal);
    if (request.signal.aborted) return;
    saved.value = result;
    preview();
    ElMessage.success(id ? '项目已保存。' : '项目已创建，当前为下架状态。');
    if (!id) await router.replace({ name: 'service-detail', params: { serviceId: result.id } });
  } catch (error) {
    if (!request.signal.aborted) actionError.value = error.message || '项目保存失败，请重试。';
  } finally {
    if (!request.signal.aborted) working.value = false;
  }
}

async function publish() {
  if (!saved.value || busy.value) return;
  const request = new AbortController();
  writeRequest = request;
  working.value = true;
  try {
    const result = await confirmServicePublish(saved.value, request.signal);
    if (!result || request.signal.aborted) return;
    saved.value = result;
    ElMessage.success(result.published ? '项目已上架。' : '项目已下架。');
  } catch (error) {
    if (!request.signal.aborted) ElMessage.error(error.message || '状态更新失败，请重试。');
  } finally {
    if (!request.signal.aborted) working.value = false;
  }
}

async function remove() {
  if (!saved.value || busy.value || !canDelete.value) return;
  const item = saved.value;
  const request = new AbortController();
  writeRequest = request;
  working.value = true;
  try {
    try {
      await ElMessageBox.confirm(
        '确认删除「' + item.name + '」？项目及图片关联将被移除。',
        '删除项目',
        {
          type: 'warning',
          confirmButtonText: '确认删除',
          cancelButtonText: '取消',
        },
      );
    } catch {
      return;
    }
    if (request.signal.aborted) return;
    await deleteAdminService(item.id, request.signal);
    if (request.signal.aborted) return;
    ElMessage.success('项目已删除。');
    returnToList();
  } catch (error) {
    if (request.signal.aborted) return;
    ElMessage.error(error.message || '项目删除失败，请重试。');
    if (error.statusCode === 404) returnToList();
  } finally {
    if (!request.signal.aborted) working.value = false;
  }
}
</script>

<template>
  <section aria-labelledby="admin-service-title">
    <div class="project-heading">
      <div class="project-title">
        <ElButton
          link
          type="primary"
          aria-label="返回项目列表"
          :disabled="busy"
          @click="returnToList"
          >‹ 返回列表</ElButton
        >
        <h1 id="admin-service-title" class="page-heading">{{ title }}</h1>
      </div>
      <div v-if="saved && !editing" class="project-actions">
        <ElButton v-if="canDelete" link type="danger" :disabled="busy" @click="remove"
          >删除</ElButton
        >
        <ElButton :disabled="busy" @click="publish">{{
          saved.published ? '下架' : '上架'
        }}</ElButton>
        <span ref="editButton"
          ><ElButton type="primary" :disabled="busy" @click="edit">修改</ElButton></span
        >
      </div>
    </div>
    <ElSkeleton v-if="reading" :rows="5" animated />
    <div v-else-if="readError" class="project-read-error">
      <ElAlert :title="readError" type="error" :closable="false" show-icon />
      <ElButton @click="loadDetail(serviceId)">重试</ElButton>
    </div>
    <div v-else-if="editing || saved" class="project-panel">
      <section class="project-section">
        <div class="section-heading">
          <h2>基本资料</h2>
          <ElTag
            v-if="!editing && saved"
            :type="saved.published ? 'success' : 'info'"
            size="small"
            >{{ saved.published ? '已上架' : '已下架' }}</ElTag
          >
        </div>
        <template v-if="editing && draft">
          <div v-if="categoryError" class="project-read-error">
            <ElAlert :title="categoryError" type="error" :closable="false" show-icon />
            <ElButton :disabled="busy" @click="loadCategories">重试读取分类</ElButton>
          </div>
          <ElForm class="project-form" label-position="top" :disabled="busy" @submit.prevent="save">
            <ElFormItem label="项目名称" required
              ><ElInput v-model="draft.name" maxlength="100"
            /></ElFormItem>
            <ElFormItem label="业务类型" required>
              <ElSelect
                v-model="draft.business_type"
                :disabled="Boolean(serviceId)"
                @change="updateType"
              >
                <ElOption
                  v-for="item in serviceTypes"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
                />
              </ElSelect>
              <p v-if="serviceId" class="project-note">创建后固定业务类型。</p>
            </ElFormItem>
            <ElFormItem label="所属分类" required>
              <ElSelect
                v-model="draft.category_id"
                placeholder="选择所属分类"
                :loading="readingCategories"
                :disabled="Boolean(categoryError)"
              >
                <ElOption
                  v-for="item in choices"
                  :key="item.id"
                  :label="item.name"
                  :value="item.id"
                />
              </ElSelect>
              <p
                v-if="!readingCategories && !categoryError && !choices.length"
                class="project-note"
              >
                请先在分类管理新增对应业务类型的分类。
              </p>
            </ElFormItem>
            <ElFormItem label="价格（元）" required>
              <ElInput v-model="draft.price" inputmode="decimal" />
            </ElFormItem>
            <ElFormItem v-if="draft.business_type === 'wellness'" label="服务时长（分钟）" required>
              <ElInputNumber
                v-model="draft.duration_minutes"
                align="left"
                :min="15"
                :max="1440"
                :controls="false"
                :step="15"
                :precision="0"
              />
              <p class="project-note">按 15 分钟递增。</p>
            </ElFormItem>
            <ElFormItem label="项目排序">
              <ElInputNumber
                v-model="draft.sort_order"
                align="left"
                :min="0"
                :max="maxSort"
                :controls="false"
                :precision="0"
              />
              <p class="project-note">数字越小越靠前。</p>
            </ElFormItem>
            <ElFormItem label="项目介绍" class="full-width">
              <ElInput v-model="draft.description" type="textarea" :rows="3" maxlength="10000" />
            </ElFormItem>
          </ElForm>
        </template>
        <dl v-else-if="saved" class="project-fields">
          <div>
            <dt>项目名称</dt>
            <dd>{{ saved.name }}</dd>
          </div>
          <div>
            <dt>业务类型</dt>
            <dd>{{ serviceTypeLabel(saved.business_type) }}</dd>
          </div>
          <div>
            <dt>所属分类</dt>
            <dd>{{ saved.category_name }}</dd>
          </div>
          <div>
            <dt>价格</dt>
            <dd>¥{{ priceInYuan(saved.price_cent) }}</dd>
          </div>
          <div>
            <dt>服务时长</dt>
            <dd>{{ saved.duration_minutes === null ? '' : saved.duration_minutes + ' 分钟' }}</dd>
          </div>
          <div>
            <dt>展示顺序</dt>
            <dd>{{ saved.sort_order }}</dd>
          </div>
          <div class="full-width">
            <dt>项目介绍</dt>
            <dd>{{ saved.description }}</dd>
          </div>
        </dl>
      </section>
      <ServicePictures
        :photos="displayedPhotos"
        :editing="editing"
        :busy="busy"
        :uploading="uploading"
        @upload="upload"
        @change="changePictures"
      />
      <div v-if="editing" class="project-footer">
        <p v-if="actionError" class="project-error" role="alert">{{ actionError }}</p>
        <ElButton :disabled="busy" @click="cancel">取消</ElButton>
        <ElButton
          type="primary"
          :loading="working"
          :disabled="uploading || readingCategories || Boolean(categoryError)"
          @click="save"
          >保存项目</ElButton
        >
      </div>
    </div>
  </section>
</template>

<style scoped lang="scss">
.project-heading,
.project-title,
.project-actions,
.section-heading,
.project-footer,
.project-read-error {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-small);
}
.project-heading,
.section-heading {
  justify-content: space-between;
}
.project-heading {
  margin-bottom: var(--space-medium);
}
.project-title {
  min-width: 0;
}
.project-title h1 {
  margin: 0;
  overflow-wrap: anywhere;
}
.project-actions .el-button,
.project-footer .el-button {
  margin-left: 0;
}
.project-panel {
  border: 1px solid var(--brand-line);
  border-radius: 5px;
  background: var(--brand-card);
}
.project-section {
  padding: 14px var(--space-medium);
}
.section-heading {
  margin-bottom: var(--space-small);
}
.section-heading h2 {
  color: var(--brand-deep);
  font-size: var(--font-emphasis);
}
.project-fields,
.project-form {
  display: flex;
  flex-wrap: wrap;
}
.project-fields > div {
  display: flex;
  flex: 0 0 50%;
  gap: var(--space-small);
  min-width: 0;
  padding: 8px;
  border-top: 1px solid var(--brand-line);
}
.project-fields dt {
  flex: 0 0 5em;
  color: var(--brand-muted);
}
.project-fields dd {
  min-width: 0;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
.project-form {
  gap: 2px var(--space-medium);
}
.project-form .el-form-item {
  flex: 0 0 calc((100% - var(--space-medium)) / 2);
  min-width: 0;
  margin-bottom: 8px;
}
.project-form .el-input-number {
  width: 100%;
}
.project-fields .full-width,
.project-form .full-width {
  flex-basis: 100%;
}
.project-note {
  width: 100%;
  margin-top: 4px;
  color: var(--brand-muted);
  font-size: var(--font-caption);
  line-height: 1.5;
}
.project-read-error {
  margin-bottom: var(--space-small);
}
.project-read-error .el-alert {
  flex: 1 1 220px;
}
.project-footer {
  justify-content: flex-end;
  padding: 12px var(--space-medium);
  border-top: 1px solid var(--brand-line);
}
.project-error {
  flex: 1 1 220px;
  color: var(--el-color-danger-dark-2);
}
@media (max-width: 640px) {
  .project-fields > div,
  .project-form .el-form-item {
    flex-basis: 100%;
  }
}
</style>
