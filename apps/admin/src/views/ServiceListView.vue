<!-- 项目列表：按业务类型和分类在服务端分页，保留筛选并确认上下架。 -->
<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { listAdminCategories, listAdminServices } from '../api/services.js';
import AdminPhoto from '../components/AdminPhoto.vue';
import { useServiceList } from '../stores/service-list.js';
import { confirmServicePublish } from '../utils/service-publish.js';
import { priceInYuan, serviceTypes } from '../utils/service-project.js';

const router = useRouter();
const list = useServiceList();
const draftType = ref(list.businessType);
const draftCategory = ref(list.categoryId);
const categories = ref([]);
const rows = ref([]);
const total = ref(0);
const loading = ref(false);
const readingCategories = ref(false);
const listError = ref('');
const categoryError = ref('');
const publishing = ref(false);
const categoryOptions = computed(() =>
  categories.value.filter((item) => !draftType.value || item.business_type === draftType.value),
);
const maxPage = computed(() => Math.floor(1_000_000 / list.pageSize) + 1);
const pageCount = computed(() =>
  Math.max(1, Math.min(maxPage.value, Math.ceil(total.value / list.pageSize))),
);
let listRequest;
let categoryRequest;
let publishRequest;

async function loadCategories() {
  categoryRequest?.abort();
  const request = new AbortController();
  categoryRequest = request;
  categoryError.value = '';
  readingCategories.value = true;
  try {
    const result = await listAdminCategories(request.signal);
    if (!request.signal.aborted) categories.value = result;
  } catch (error) {
    if (!request.signal.aborted) categoryError.value = error.message || '分类读取失败，请重试。';
  } finally {
    if (!request.signal.aborted) readingCategories.value = false;
  }
}

async function loadRows() {
  listRequest?.abort();
  const request = new AbortController();
  listRequest = request;
  loading.value = true;
  listError.value = '';
  const query = {
    businessType: list.businessType,
    categoryId: list.categoryId,
    limit: list.pageSize,
  };
  let page = list.page;
  try {
    let result = await listAdminServices(
      { ...query, offset: (page - 1) * query.limit },
      request.signal,
    );
    const lastPage = Math.max(1, Math.ceil(result.total / query.limit));
    // 从详情删除末页最后一项时，回到最后有效页后再读取。
    if (!request.signal.aborted && page > lastPage) {
      page = lastPage;
      result = await listAdminServices(
        { ...query, offset: (page - 1) * query.limit },
        request.signal,
      );
    }
    if (request.signal.aborted) return;
    list.page = page;
    total.value = result.total;
    rows.value = result.items;
  } catch (error) {
    if (!request.signal.aborted) listError.value = error.message || '读取项目列表失败，请重试。';
  } finally {
    if (!request.signal.aborted) loading.value = false;
  }
}

function refresh() {
  return Promise.all([loadCategories(), loadRows()]);
}

function updateType() {
  if (!categoryOptions.value.some((item) => item.id === draftCategory.value))
    draftCategory.value = null;
}

function query() {
  if (publishing.value) return;
  list.applyFilters(draftType.value || '', draftCategory.value);
  void loadRows();
}

function clear() {
  draftType.value = '';
  draftCategory.value = null;
  query();
}

function changePage(page) {
  if (publishing.value || page === list.page || page < 1 || page > pageCount.value) return;
  list.page = page;
  void loadRows();
}

function resizePage(size) {
  if (publishing.value || size === list.pageSize) return;
  list.pageSize = size;
  list.page = 1;
  void loadRows();
}

function showDetails(id) {
  void router.push({ name: 'service-detail', params: { serviceId: id } });
}

async function publish(row) {
  if (publishing.value || loading.value) return;
  const request = new AbortController();
  publishRequest = request;
  publishing.value = true;
  try {
    const result = await confirmServicePublish(row, request.signal);
    if (!result || request.signal.aborted) return;
    rows.value = rows.value.map((item) => (item.id === result.id ? result : item));
    ElMessage.success(result.published ? '项目已上架。' : '项目已下架。');
  } catch (error) {
    if (request.signal.aborted) return;
    ElMessage.error(error.message || '状态更新失败，请重试。');
    if (error.statusCode === 404) await loadRows();
  } finally {
    if (!request.signal.aborted) publishing.value = false;
  }
}

onMounted(refresh);
onBeforeUnmount(() => {
  listRequest?.abort();
  categoryRequest?.abort();
  publishRequest?.abort();
});
</script>

<template>
  <section aria-labelledby="admin-service-list-title">
    <h1 id="admin-service-list-title" class="page-heading">项目列表</h1>
    <div class="services-panel">
      <ElForm inline class="services-filters" @submit.prevent="query">
        <ElFormItem label="业务类型">
          <ElSelect
            v-model="draftType"
            placeholder="全部类型"
            :disabled="publishing"
            @change="updateType"
          >
            <ElOption label="全部类型" value="" />
            <ElOption
              v-for="item in serviceTypes"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="所属分类">
          <ElSelect
            v-model="draftCategory"
            placeholder="全部分类"
            :disabled="publishing || Boolean(categoryError)"
            :loading="readingCategories"
            clearable
          >
            <ElOption
              v-for="item in categoryOptions"
              :key="item.id"
              :label="item.name"
              :value="item.id"
            />
          </ElSelect>
        </ElFormItem>
        <div class="filter-actions">
          <ElButton native-type="submit" type="primary" :disabled="publishing">查询</ElButton>
          <ElButton :disabled="publishing" @click="clear">重置</ElButton>
        </div>
      </ElForm>
      <ElAlert
        v-if="categoryError"
        class="services-error"
        :title="categoryError"
        type="error"
        :closable="false"
        show-icon
      />
      <div class="services-toolbar">
        <ElButton
          type="primary"
          :disabled="publishing"
          @click="router.push({ name: 'service-new' })"
          >＋ 新增项目</ElButton
        >
        <ElButton :loading="loading" :disabled="publishing" @click="refresh">刷新</ElButton>
      </div>
      <ElAlert
        v-if="listError"
        class="services-error"
        :title="listError"
        type="error"
        :closable="false"
        show-icon
      />
      <template v-else>
        <ElTable v-loading="loading" :data="rows" row-key="id" empty-text="暂无符合条件的项目">
          <ElTableColumn label="项目" min-width="158">
            <template #default="{ row }">
              <div class="service-name">
                <AdminPhoto class="service-cover" :photo="row.cover" fallback="暂无图" />
                <ElButton link type="primary" :disabled="publishing" @click="showDetails(row.id)">{{
                  row.name
                }}</ElButton>
              </div>
            </template>
          </ElTableColumn>
          <ElTableColumn prop="category_name" label="分类" min-width="100" />
          <ElTableColumn label="价格" min-width="94">
            <template #default="{ row }">¥{{ priceInYuan(row.price_cent) }}</template>
          </ElTableColumn>
          <ElTableColumn label="时长" min-width="82">
            <template #default="{ row }">{{
              row.duration_minutes === null ? '—' : row.duration_minutes + ' 分钟'
            }}</template>
          </ElTableColumn>
          <ElTableColumn prop="sort_order" label="排序" min-width="65" />
          <ElTableColumn label="状态" min-width="78">
            <template #default="{ row }"
              ><ElTag :type="row.published ? 'success' : 'info'" size="small">{{
                row.published ? '已上架' : '已下架'
              }}</ElTag></template
            >
          </ElTableColumn>
          <ElTableColumn label="操作" min-width="108" align="right">
            <template #default="{ row }">
              <ElButton
                link
                type="primary"
                :disabled="publishing"
                :aria-label="'详情 ' + row.name"
                @click="showDetails(row.id)"
                >详情</ElButton
              >
              <ElButton
                link
                type="primary"
                :disabled="publishing || loading"
                :aria-label="(row.published ? '下架 ' : '上架 ') + row.name"
                @click="publish(row)"
                >{{ row.published ? '下架' : '上架' }}</ElButton
              >
            </template>
          </ElTableColumn>
        </ElTable>
        <ElPagination
          class="services-pagination"
          background
          layout="total, sizes, prev, pager, next, jumper"
          :pager-count="5"
          :current-page="list.page"
          :page-size="list.pageSize"
          :page-sizes="[10, 20, 50]"
          :total="total"
          :page-count="pageCount"
          :disabled="publishing"
          @current-change="changePage"
          @size-change="resizePage"
        />
      </template>
    </div>
  </section>
</template>

<style scoped lang="scss">
.services-panel {
  border: 1px solid var(--brand-line);
  border-radius: 5px;
  background: var(--brand-card);
}
.services-filters,
.services-toolbar,
.services-pagination {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-small);
  padding: 10px var(--space-medium);
}
.services-filters {
  border-bottom: 1px solid var(--brand-line);
}
.services-filters .el-form-item {
  margin: 0 6px 0 0;
}
.services-filters .el-select {
  width: 134px;
}
.filter-actions {
  display: flex;
}
.services-toolbar {
  justify-content: space-between;
}
.services-error {
  margin: 0 var(--space-medium) 8px;
  width: calc(100% - 2 * var(--space-medium));
}
.services-pagination {
  justify-content: flex-end;
}
:deep(.el-table) {
  --el-table-header-bg-color: var(--brand-soft);
  --el-table-bg-color: var(--brand-card);
  --el-table-tr-bg-color: var(--brand-card);
}
.service-name {
  display: flex;
  align-items: center;
  gap: 8px;
}
.service-name .el-button {
  min-width: 0;
  height: auto;
  white-space: normal;
  text-align: left;
}
.service-cover {
  flex: none;
  width: 46px;
  height: 34px;
  border-radius: 4px;
  background: var(--brand-soft);
}
</style>
