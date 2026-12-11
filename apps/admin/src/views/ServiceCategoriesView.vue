<!-- 分类管理：按类型查看分类，维护名称与排序，空分类由管理员删除。 -->
<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { deleteAdminCategory, listAdminCategories, saveAdminCategory } from '../api/services.js';
import { useAdminSession } from '#admin-session';
import { useServiceList } from '../stores/service-list.js';
import {
  defaultCatalogSort,
  maxSort,
  serviceTypeLabel,
  serviceTypes,
} from '../utils/service-project.js';

const router = useRouter();
const session = useAdminSession();
const list = useServiceList();
const canDelete = computed(() => session.canAccess(['admin']));
const rows = ref([]);
const businessType = ref('');
const loading = ref(false);
const loadError = ref('');
const dialogOpen = ref(false);
const working = ref(false);
const formError = ref('');
const draft = ref(null);
let readRequest;
let writeRequest;
let active = true;
const visibleRows = computed(() =>
  rows.value.filter((row) => !businessType.value || row.business_type === businessType.value),
);

async function loadRows() {
  readRequest?.abort();
  const request = new AbortController();
  readRequest = request;
  loading.value = true;
  loadError.value = '';
  try {
    const result = await listAdminCategories(request.signal);
    if (!request.signal.aborted) rows.value = result;
  } catch (error) {
    if (!request.signal.aborted) loadError.value = error.message || '无法读取分类，请重试。';
  } finally {
    if (!request.signal.aborted) loading.value = false;
  }
}

function edit(row) {
  if (working.value) return;
  draft.value = row
    ? { ...row }
    : {
        id: null,
        name: '',
        business_type: businessType.value || 'wellness',
        sort_order: defaultCatalogSort,
      };
  formError.value = '';
  dialogOpen.value = true;
}

async function save() {
  if (!draft.value || working.value) return;
  const { id, sort_order, business_type } = draft.value;
  const name = draft.value.name.trim();
  formError.value = '';
  if (!name || name.length > 32) {
    formError.value = '请输入 1 至 32 字的分类名称。';
    return;
  }
  if (!Number.isInteger(sort_order) || sort_order < 0 || sort_order > maxSort) {
    formError.value = '展示顺序须为 0 至 2147483647 的整数。';
    return;
  }
  const changes = { name, sort_order };
  if (id) {
    const original = rows.value.find((row) => row.id === id);
    if (name === original?.name) delete changes.name;
    if (sort_order === original?.sort_order) delete changes.sort_order;
  } else {
    changes.business_type = business_type;
  }
  const request = new AbortController();
  writeRequest = request;
  working.value = true;
  try {
    const result = await saveAdminCategory(id, changes, request.signal);
    if (request.signal.aborted) return;
    rows.value = [...rows.value.filter((row) => row.id !== result.id), result].sort(
      (first, second) => first.sort_order - second.sort_order || first.id - second.id,
    );
    dialogOpen.value = false;
    ElMessage.success(id ? '分类已保存。' : '分类已新增。');
  } catch (error) {
    if (!request.signal.aborted) formError.value = error.message || '分类保存失败，请重试。';
  } finally {
    if (!request.signal.aborted) working.value = false;
  }
}

function viewProjects(row) {
  list.applyFilters(row.business_type, row.id);
  void router.push({ name: 'service-list' });
}

async function remove(row) {
  if (!canDelete.value || working.value || loading.value) return;
  working.value = true;
  const request = new AbortController();
  writeRequest = request;
  try {
    try {
      await ElMessageBox.confirm('确认删除分类「' + row.name + '」？', '删除分类', {
        type: 'warning',
        confirmButtonText: '确认删除',
        cancelButtonText: '取消',
      });
    } catch {
      return;
    }
    if (request.signal.aborted) return;
    await deleteAdminCategory(row.id, request.signal);
    if (request.signal.aborted) return;
    rows.value = rows.value.filter((item) => item.id !== row.id);
    if (list.categoryId === row.id) list.applyFilters(list.businessType, null);
    ElMessage.success('分类已删除。');
  } catch (error) {
    if (request.signal.aborted) return;
    if (error.code === 410003) {
      try {
        await ElMessageBox.confirm(
          '此分类仍有项目引用，包含已下架项目。可先查看并调整项目分类。',
          '分类仍有项目',
          {
            type: 'info',
            confirmButtonText: '查看项目',
            cancelButtonText: '返回',
          },
        );
        if (active) viewProjects(row);
      } catch {
        // 留在分类列表继续操作。
      }
    } else {
      ElMessage.error(error.message || '分类删除失败，请重试。');
      if (error.statusCode === 404) await loadRows();
    }
  } finally {
    if (!request.signal.aborted) working.value = false;
  }
}

onMounted(loadRows);
onBeforeUnmount(() => {
  active = false;
  readRequest?.abort();
  writeRequest?.abort();
});
</script>

<template>
  <section aria-labelledby="admin-category-title">
    <h1 id="admin-category-title" class="page-heading">分类管理</h1>
    <div class="category-panel">
      <div class="category-toolbar">
        <ElButton
          type="primary"
          :disabled="working || loading || Boolean(loadError)"
          @click="edit(null)"
          >＋ 新增分类</ElButton
        >
        <div class="category-filter">
          <label for="admin-category-type">业务类型</label>
          <ElSelect id="admin-category-type" v-model="businessType" aria-label="业务类型">
            <ElOption label="全部类型" value="" />
            <ElOption
              v-for="item in serviceTypes"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </ElSelect>
        </div>
      </div>
      <div v-if="loadError" class="category-error">
        <ElAlert :title="loadError" type="error" :closable="false" show-icon />
        <ElButton @click="loadRows">重试</ElButton>
      </div>
      <ElTable v-else v-loading="loading" :data="visibleRows" row-key="id" empty-text="暂无分类">
        <ElTableColumn prop="name" label="分类名称" min-width="130" />
        <ElTableColumn label="业务类型" min-width="110">
          <template #default="{ row }">{{ serviceTypeLabel(row.business_type) }}</template>
        </ElTableColumn>
        <ElTableColumn prop="sort_order" label="展示顺序" min-width="92" />
        <ElTableColumn label="操作" min-width="170" align="right">
          <template #default="{ row }">
            <ElButton link type="primary" :disabled="working" @click="edit(row)">编辑</ElButton>
            <ElButton link type="primary" :disabled="working" @click="viewProjects(row)"
              >查看项目</ElButton
            >
            <ElButton v-if="canDelete" link type="danger" :disabled="working" @click="remove(row)"
              >删除</ElButton
            >
          </template>
        </ElTableColumn>
      </ElTable>
      <p class="category-note">数字越小越靠前。首页从首个有上架项目的养生分类取前两项。</p>
    </div>
    <ElDialog
      v-model="dialogOpen"
      :title="draft?.id ? '编辑分类' : '新增分类'"
      width="min(420px, calc(100% - 24px))"
      :close-on-click-modal="!working"
      :close-on-press-escape="!working"
      :show-close="!working"
    >
      <ElForm v-if="draft" label-position="top" :disabled="working" @submit.prevent="save">
        <ElFormItem label="分类名称" required>
          <ElInput v-model="draft.name" maxlength="32" />
        </ElFormItem>
        <ElFormItem label="业务类型" required>
          <ElSelect v-model="draft.business_type" :disabled="Boolean(draft.id)">
            <ElOption
              v-for="item in serviceTypes"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="展示顺序">
          <ElInputNumber
            v-model="draft.sort_order"
            align="left"
            :min="0"
            :max="maxSort"
            :precision="0"
            :controls="false"
          />
          <p class="category-hint">数字越小越靠前。养生分类的顺序也会影响首页。</p>
        </ElFormItem>
        <ElAlert v-if="formError" :title="formError" type="error" :closable="false" show-icon />
      </ElForm>
      <template #footer>
        <ElButton :disabled="working" @click="dialogOpen = false">取消</ElButton>
        <ElButton type="primary" :loading="working" @click="save">保存分类</ElButton>
      </template>
    </ElDialog>
  </section>
</template>

<style scoped lang="scss">
.category-panel {
  border: 1px solid var(--brand-line);
  border-radius: 5px;
  background: var(--brand-card);
}
.category-toolbar,
.category-filter,
.category-error {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-small);
}
.category-toolbar,
.category-error {
  justify-content: space-between;
  padding: 12px var(--space-medium);
}
.category-error .el-alert {
  flex: 1 1 220px;
}
.category-filter .el-select {
  width: 126px;
}
.category-note,
.category-hint {
  color: var(--brand-muted);
  font-size: var(--font-caption);
}
.category-note {
  padding: 10px var(--space-medium);
}
.category-hint {
  margin-top: 4px;
  width: 100%;
  line-height: 1.5;
}
:deep(.el-table) {
  --el-table-header-bg-color: var(--brand-soft);
  --el-table-bg-color: var(--brand-card);
  --el-table-tr-bg-color: var(--brand-card);
}
</style>
