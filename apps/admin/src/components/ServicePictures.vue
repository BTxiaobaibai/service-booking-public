<!-- 项目图片：按封面、详情图和海报查看展示图、编辑草稿。 -->
<script setup>
import { computed, ref } from 'vue';
import AdminPhoto from './AdminPhoto.vue';
import { projectImageGroups } from '../utils/service-project.js';

const props = defineProps({
  photos: { type: Object, required: true },
  editing: Boolean,
  busy: Boolean,
  uploading: Boolean,
});
const emit = defineEmits(['change', 'upload']);
const selected = ref('detail');
const picker = ref(null);
const currentPhotos = computed(() => props.photos[selected.value]);
const currentGroup = computed(() => projectImageGroups.find((item) => item.key === selected.value));
const replacing = computed(() => selected.value !== 'detail' && currentPhotos.value.length > 0);

function chooseFile(item) {
  picker.value?.clearFiles();
  if (item.raw && !props.busy) emit('upload', item.raw, selected.value);
}

function title(photo, index, group) {
  return photo.caption || (group.key === 'detail' ? '详情图 ' + (index + 1) : group.label);
}

function move(index, by) {
  if (props.busy) return;
  const photos = [...currentPhotos.value];
  const [item] = photos.splice(index, 1);
  photos.splice(index + by, 0, item);
  emit('change', selected.value, photos);
}

function remove(id) {
  if (!props.busy)
    emit(
      'change',
      selected.value,
      currentPhotos.value.filter((photo) => photo.media_id !== id),
    );
}
</script>

<template>
  <section class="project-pictures">
    <div class="pictures-heading">
      <h2>项目图片</h2>
      <ElUpload
        v-if="editing"
        ref="picker"
        :auto-upload="false"
        :show-file-list="false"
        :disabled="busy"
        :on-change="chooseFile"
        accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp"
      >
        <ElButton :disabled="busy" :loading="uploading">
          {{ replacing ? '更换' + currentGroup.label : '＋ 上传图片' }}
        </ElButton>
      </ElUpload>
    </div>
    <template v-if="editing">
      <ElRadioGroup v-model="selected" aria-label="图片分组">
        <ElRadioButton v-for="group in projectImageGroups" :key="group.key" :value="group.key">{{
          group.label
        }}</ElRadioButton>
      </ElRadioGroup>
      <ol v-if="currentPhotos.length" class="pictures-sort" aria-label="当前分组的图片顺序">
        <li v-for="(photo, index) in currentPhotos" :key="photo.media_id">
          <span class="picture-order">{{ index + 1 }}</span>
          <AdminPhoto
            class="picture-thumb"
            :photo="photo"
            :gallery="currentPhotos"
            :alt="title(photo, index, currentGroup)"
            enlarge
          />
          <span class="picture-label"
            >{{ title(photo, index, currentGroup) }}
            <ElTag v-if="!photo.is_visible" type="info" size="small">已隐藏</ElTag></span
          >
          <span class="picture-actions">
            <template v-if="selected === 'detail'">
              <ElButton
                link
                type="primary"
                :disabled="busy || index === 0"
                :aria-label="'前移第 ' + (index + 1) + ' 张详情图'"
                @click="move(index, -1)"
                >前移</ElButton
              >
              <ElButton
                link
                type="primary"
                :disabled="busy || index === currentPhotos.length - 1"
                :aria-label="'后移第 ' + (index + 1) + ' 张详情图'"
                @click="move(index, 1)"
                >后移</ElButton
              >
            </template>
            <ElButton
              link
              type="danger"
              :disabled="busy"
              :aria-label="'移除第 ' + (index + 1) + ' 张' + currentGroup.label"
              @click="remove(photo.media_id)"
              >移除</ElButton
            >
          </span>
        </li>
      </ol>
      <p v-else class="pictures-note">这个分组还没有图片。</p>
      <p class="pictures-note">
        保存项目后更新图片关联{{ selected === 'detail' ? '和展示顺序' : '' }}。
      </p>
    </template>
    <dl v-else class="pictures-read">
      <div v-for="group in projectImageGroups" :key="group.key">
        <dt>{{ group.label }}</dt>
        <dd>
          <ol v-if="photos[group.key].length" class="pictures-strip">
            <li v-for="(photo, index) in photos[group.key]" :key="photo.media_id">
              <AdminPhoto
                class="picture-thumb"
                :class="{ 'poster-thumb': group.key === 'poster' }"
                :photo="photo"
                :gallery="photos[group.key]"
                :alt="title(photo, index, group)"
                enlarge
              />
              <span>{{ title(photo, index, group) }}</span>
              <ElTag v-if="!photo.is_visible" type="info" size="small">已隐藏</ElTag>
            </li>
          </ol>
        </dd>
      </div>
    </dl>
  </section>
</template>

<style scoped lang="scss">
.project-pictures {
  padding: 14px var(--space-medium);
  border-top: 1px solid var(--brand-line);
}
.pictures-heading,
.pictures-strip,
.pictures-sort li,
.picture-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-small);
}
.pictures-heading {
  justify-content: space-between;
  margin-bottom: var(--space-small);
}
.pictures-heading h2 {
  color: var(--brand-deep);
  font-size: var(--font-emphasis);
}
.pictures-read > div {
  display: flex;
  gap: var(--space-small);
  padding: 8px 0;
  border-top: 1px solid var(--brand-line);
}
.pictures-read dt {
  flex: 0 0 4em;
  color: var(--brand-muted);
}
.pictures-read dd {
  flex: 1;
  min-width: 0;
}
.pictures-strip,
.pictures-sort {
  margin: 0;
  padding: 0;
  list-style: none;
}
.pictures-strip {
  align-items: flex-start;
}
.pictures-strip li {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 3px;
  width: 96px;
  font-size: var(--font-caption);
  overflow-wrap: anywhere;
}
.pictures-sort li {
  min-width: 0;
  padding: 8px 0;
  border-bottom: 1px solid var(--brand-line);
}
.picture-thumb {
  flex: none;
  width: 60px;
  height: 42px;
  background: var(--brand-soft);
  border-radius: 4px;
}
.pictures-strip .picture-thumb {
  width: 96px;
  height: 63px;
}
.pictures-strip .poster-thumb {
  height: 88px;
}
.picture-order,
.pictures-note {
  color: var(--brand-muted);
  font-size: var(--font-caption);
}
.pictures-note {
  padding-top: var(--space-small);
}
.picture-label {
  flex: 1 1 72px;
  overflow-wrap: anywhere;
}
.picture-actions .el-button {
  margin-left: 0;
}
</style>
