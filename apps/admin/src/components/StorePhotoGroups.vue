<!-- 门店图组：预览展示全部分类，编辑支持逐组上传、排序和移除。 -->
<script setup>
import { computed, ref } from 'vue';
import AdminPhoto from './AdminPhoto.vue';
import { storePhotoGroups } from '../utils/store-settings.js';

const props = defineProps({
  photos: { type: Array, required: true },
  editing: Boolean,
  busy: Boolean,
  uploading: Boolean,
});
const emit = defineEmits(['upload', 'change']);
const selectedGroup = ref('exterior');
const upload = ref(null);
const activePhotos = computed(() => photosFor(selectedGroup.value));
const replacingLogo = computed(
  () => selectedGroup.value === 'logo' && activePhotos.value.length > 0,
);

function photosFor(group) {
  return props.photos.filter((photo) => photo.usage_location === group);
}

function choosePhoto(photo) {
  upload.value.clearFiles();
  if (photo.raw && !props.busy) emit('upload', photo.raw, selectedGroup.value);
}

function movePhoto(index, offset) {
  if (props.busy) return;
  const neighbor = activePhotos.value[index + offset];
  if (!neighbor) return;
  const photos = [...props.photos];
  const first = photos.indexOf(activePhotos.value[index]);
  const second = photos.indexOf(neighbor);
  const moved = photos[first];
  photos[first] = photos[second];
  photos[second] = moved;
  emit('change', photos);
}

function removePhoto(photo) {
  if (!props.busy)
    emit(
      'change',
      props.photos.filter((item) => item !== photo),
    );
}

function photoTitle(photo, index) {
  return photo.caption || '图片 ' + (index + 1);
}
</script>

<template>
  <div class="store-photo-groups">
    <div class="store-section-header">
      <h2>门店图片</h2>
      <ElUpload
        v-if="editing"
        ref="upload"
        :auto-upload="false"
        :show-file-list="false"
        :disabled="busy"
        :on-change="choosePhoto"
        accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp"
      >
        <ElButton native-type="button" :loading="uploading" :disabled="busy">
          {{ replacingLogo ? '更换 Logo' : '上传图片' }}
        </ElButton>
      </ElUpload>
    </div>
    <template v-if="editing">
      <ElRadioGroup v-model="selectedGroup" aria-label="图片分组">
        <ElRadioButton v-for="group in storePhotoGroups" :key="group.name" :value="group.name">
          {{ group.label }}
        </ElRadioButton>
      </ElRadioGroup>
      <ol v-if="activePhotos.length" class="photo-list" aria-label="当前分组的图片顺序">
        <li v-for="(photo, index) in activePhotos" :key="photo.media_id" class="photo-edit-row">
          <span class="photo-order">{{ index + 1 }}</span>
          <AdminPhoto class="photo-thumb" :photo="photo" :alt="photoTitle(photo, index)" enlarge />
          <div class="photo-caption">
            {{ photoTitle(photo, index) }}
            <ElTag v-if="!photo.is_visible" type="info" size="small">已隐藏</ElTag>
          </div>
          <div class="photo-actions">
            <template v-if="selectedGroup !== 'logo'">
              <ElButton link :disabled="busy || index === 0" @click="movePhoto(index, -1)">
                前移
              </ElButton>
              <ElButton
                link
                :disabled="busy || index === activePhotos.length - 1"
                @click="movePhoto(index, 1)"
              >
                后移
              </ElButton>
            </template>
            <ElButton link type="danger" :disabled="busy" @click="removePhoto(photo)"
              >移除</ElButton
            >
          </div>
        </li>
      </ol>
      <p v-else class="photo-note">这个分组还没有图片。</p>
      <p class="photo-note">图片和排序在保存资料后生效。</p>
    </template>
    <dl v-else class="picture-groups">
      <div v-for="group in storePhotoGroups" :key="group.name">
        <dt>{{ group.label }}</dt>
        <dd>
          <ol v-if="photosFor(group.name).length" class="picture-strip">
            <li v-for="(photo, index) in photosFor(group.name)" :key="photo.media_id">
              <AdminPhoto
                class="photo-thumb"
                :photo="photo"
                :alt="photoTitle(photo, index)"
                enlarge
              />
              <span>{{ photoTitle(photo, index) }}</span>
              <ElTag v-if="!photo.is_visible" type="info" size="small">已隐藏</ElTag>
            </li>
          </ol>
        </dd>
      </div>
    </dl>
  </div>
</template>

<style scoped lang="scss">
.store-photo-groups {
  padding: 14px var(--space-medium);
  border-top: 1px solid var(--brand-line);
}
.el-radio-group {
  gap: 5px 0;
}
.picture-groups > div {
  display: flex;
  gap: var(--space-small);
  padding: 8px 0;
  border-top: 1px solid var(--brand-line);
}
.picture-groups dt {
  flex: 0 0 5.5em;
  color: var(--brand-muted);
}
.picture-groups dd {
  flex: 1;
  min-width: 0;
}
.picture-strip,
.photo-list {
  margin: 0;
  padding: 0;
  list-style: none;
}
.picture-strip,
.photo-edit-row,
.photo-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-small);
}
.picture-strip li {
  display: flex;
  width: 92px;
  flex-direction: column;
  align-items: flex-start;
  gap: 3px;
  font-size: var(--font-caption);
  overflow-wrap: anywhere;
}
.photo-edit-row {
  align-items: center;
  padding: 8px 0;
  border-bottom: 1px solid var(--brand-line);
}
.photo-thumb {
  flex: none;
  width: 60px;
  height: 42px;
  border-radius: 4px;
  background: var(--brand-soft);
}
.picture-strip .photo-thumb {
  width: 92px;
  height: 56px;
}
.photo-caption {
  flex: 1 1 75px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.photo-order,
.photo-note {
  color: var(--brand-muted);
  font-size: var(--font-caption);
}
.photo-note {
  padding-top: var(--space-small);
}
.photo-actions .el-button {
  margin-left: 0;
}
</style>
