<!-- 后台预约列表：筛选普通预约与待处理事项，并按页查看明细。 -->
<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue';
import { RouterLink } from 'vue-router';
import { ElMessage } from 'element-plus';
import { getBookingOverview, listAdminBookings } from '../api/bookings.js';
import { useAdminBookingList } from '../stores/booking-list.js';
import {
  bookingPendingLabel,
  bookingStatusLabels,
  bookingStatusTypes,
  bookingTimeRange,
  pendingBookingLabels,
} from '../utils/booking-display.js';

const view = useAdminBookingList();
const form = reactive({ date: '', status: '', pendingAction: 'all' });
const searchLabel = computed(() => {
  if (view.search?.bookingId) return '#' + view.search.bookingId;
  return view.search?.keyword ?? '';
});
const searchInput = ref(searchLabel.value);
const searchError = ref('');
const rows = ref([]);
const total = ref(0);
const pendingCount = ref(null);
const loadedAt = ref(0);
const loading = ref(false);
const loadingOverview = ref(false);
const listError = ref('');
const overviewError = ref('');
const activeQuery = computed(() => view.queries[view.mode]);
const lastPage = computed(() => pageCount(total.value, view.pageSize));
const pageSizes = [10, 20, 50, 100, 200];
let listRequest;
let overviewRequest;

// 依据接口支持的最大偏移和总数确定可访问的最后一页。
function pageCount(count, size) {
  return Math.max(1, Math.min(Math.ceil(count / size), Math.floor(1_000_000 / size) + 1));
}

// 将当前视图的已应用条件回显到表单。
function fillForm() {
  form.date = activeQuery.value.date;
  form.status = activeQuery.value.status;
  form.pendingAction = activeQuery.value.pendingAction;
}

// 获取门店当天及跨日待处理计数，后续刷新保留列表选择。
async function loadOverview() {
  const request = new AbortController();
  overviewRequest = request;
  loadingOverview.value = true;
  overviewError.value = '';
  try {
    const summary = await getBookingOverview(request.signal);
    if (request.signal.aborted) return false;
    const first = !view.storeDate;
    view.setStoreDate(summary.date);
    pendingCount.value = summary.pendingCount;
    if (first) fillForm();
    return true;
  } catch (error) {
    if (!request.signal.aborted)
      overviewError.value = error.message || '无法读取门店信息，请重试。';
    return false;
  } finally {
    if (overviewRequest === request && !request.signal.aborted) loadingOverview.value = false;
  }
}

// 按已提交条件读一页，分页时不发送其他视图的筛选项。
function fetchPage(query, mode, size, signal) {
  return listAdminBookings(
    {
      date: query.date,
      bookingId: query.bookingId,
      keyword: query.keyword,
      status: mode === 'all' ? query.status : '',
      pendingAction: mode === 'pending' ? query.pendingAction : '',
      offset: (query.page - 1) * size,
      limit: size,
    },
    signal,
  );
}

// 最新查询才可更新列表。刷新同一页时保留已有结果，切换条件时清空旧行。
async function loadPage({ keepRows = false, keepTotal = keepRows } = {}) {
  listRequest?.abort();
  const request = new AbortController();
  listRequest = request;
  const mode = view.mode;
  const query = { ...activeQuery.value, ...view.search };
  const size = view.pageSize;
  loading.value = true;
  listError.value = '';
  if (!keepRows) rows.value = [];
  if (!keepTotal) total.value = 0;
  try {
    let result = await fetchPage(query, mode, size, request.signal);
    if (request.signal.aborted) return;
    const available = pageCount(result.total, size);
    if (query.page > available) {
      query.page = available;
      result = await fetchPage(query, mode, size, request.signal);
      if (request.signal.aborted) return;
      view.queries[mode].page = available;
    }
    rows.value = result.items;
    total.value = result.total;
    loadedAt.value = Date.now();
    return true;
  } catch (error) {
    if (!request.signal.aborted) listError.value = error.message || '无法读取预约列表，请重试。';
  } finally {
    if (listRequest === request && !request.signal.aborted) loading.value = false;
  }
}

// 第一次进入先从门店接口确定当天日期，之后刷新时两项可并行。
async function refresh(showFeedback = false) {
  if (loading.value || loadingOverview.value) return;
  if (view.storeDate) {
    const [overviewLoaded, pageLoaded] = await Promise.all([
      loadOverview(),
      loadPage({ keepRows: true }),
    ]);
    if (showFeedback && overviewLoaded && pageLoaded && !overviewRequest.signal.aborted) {
      ElMessage.success('列表已刷新');
    }
  } else if ((await loadOverview()) && !overviewRequest.signal.aborted) {
    const pageLoaded = await loadPage();
    if (showFeedback && pageLoaded) ElMessage.success('列表已刷新');
  }
}

// 切换视图恢复该视图已经应用的筛选条件和页码。
function changeMode(mode) {
  if (mode === view.mode || !view.storeDate) return;
  view.mode = mode;
  fillForm();
  void loadPage();
}

// 顶部搜索从全部预约查起。以 # 开头时复用已有的预约编号精确查询。
function submitSearch() {
  if (!view.storeDate) return;
  const input = searchInput.value.trim();
  searchError.value = '';
  if (!input) {
    view.clearSearch();
    searchInput.value = '';
    void loadPage();
    return;
  }
  if ([...input].length > 50) {
    searchError.value = '请输入 50 字以内的搜索内容';
    return;
  }
  if (input.startsWith('#')) {
    const digits = input.slice(1).trim();
    const bookingId = Number(digits);
    if (!/^[0-9]+$/.test(digits) || bookingId < 1 || bookingId > 2_147_483_647) {
      searchError.value = '请输入有效的预约编号，例如 #1042';
      return;
    }
    view.applySearch({ bookingId });
  } else {
    view.applySearch({ keyword: input });
  }
  searchInput.value = searchLabel.value;
  fillForm();
  void loadPage();
}

// 下方查询在已提交的搜索结果中筛选。关键词框清空时，改用纯筛选。
function applyFilters() {
  if (!view.storeDate) return;
  if (view.search && !searchInput.value.trim()) view.clearSearch();
  view.queries[view.mode] = { ...form, page: 1 };
  void loadPage();
}

// 只重置下方筛选。正在搜索时回到全部日期，普通列表默认回到门店今天。
function resetFilters() {
  if (!view.storeDate) return;
  view.resetFilters();
  fillForm();
  void loadPage();
}

// 更改每页条数后按新偏移从头查询。
function changePageSize(size) {
  if (loading.value || size === view.pageSize) return;
  view.setPageSize(size);
  void loadPage({ keepTotal: true });
}

// 分页组件只请求有效的页码，加载中或相同页码不重复请求。
function changePage(page) {
  if (loading.value || page === activeQuery.value.page || page < 1 || page > lastPage.value) return;
  activeQuery.value.page = page;
  void loadPage({ keepTotal: true });
}

// 进入页面恢复当前筛选，离开页面中止在途读取。
onMounted(() => {
  fillForm();
  void refresh();
});
onBeforeUnmount(() => {
  overviewRequest?.abort();
  listRequest?.abort();
});
</script>

<template>
  <section aria-labelledby="booking-list-heading">
    <header class="list-heading">
      <h1 id="booking-list-heading" class="page-heading">预约列表</h1>
    </header>

    <ElForm
      v-show="view.searchVisible"
      id="booking-search"
      class="booking-search"
      aria-label="预约搜索"
      @submit.prevent="submitSearch"
    >
      <ElFormItem class="booking-search-field" :error="searchError">
        <ElInput
          v-model="searchInput"
          aria-label="搜索预约"
          placeholder="项目名称、顾客昵称或 #预约编号"
          :disabled="!view.storeDate"
          clearable
          @input="searchError = ''"
        />
      </ElFormItem>
      <ElButton type="primary" native-type="submit" :disabled="!view.storeDate">搜索</ElButton>
    </ElForm>

    <ElForm
      class="booking-filters"
      label-position="top"
      aria-label="预约筛选"
      @submit.prevent="applyFilters"
    >
      <ElFormItem class="booking-filter booking-date-filter" label="预约日期">
        <div class="booking-date-field">
          <ElDatePicker
            v-model="form.date"
            aria-label="预约日期"
            type="date"
            format="YYYY/MM/DD"
            value-format="YYYY-MM-DD"
            placeholder="全部日期"
            placement="bottom-start"
            popper-class="booking-date-popper"
            :clearable="false"
            :disabled="!view.storeDate"
          />
          <ElButton
            aria-label="全部日期"
            :aria-pressed="!form.date"
            :type="form.date ? undefined : 'primary'"
            :plain="!form.date"
            :disabled="!view.storeDate"
            @click="form.date = ''"
          >
            全部
          </ElButton>
          <ElButton
            link
            type="primary"
            :disabled="!view.storeDate"
            @click="form.date = view.storeDate"
          >
            今天
          </ElButton>
        </div>
      </ElFormItem>
      <ElFormItem v-if="view.mode === 'all'" class="booking-filter" label="预约状态">
        <ElSelect
          v-model="form.status"
          aria-label="预约状态"
          placeholder="全部状态"
          :disabled="!view.storeDate"
        >
          <ElOption label="全部状态" value="" />
          <ElOption
            v-for="(label, value) in bookingStatusLabels"
            :key="value"
            :label="label"
            :value="value"
          />
        </ElSelect>
      </ElFormItem>
      <ElFormItem v-else class="booking-filter" label="处理事项">
        <ElSelect v-model="form.pendingAction" aria-label="处理事项" :disabled="!view.storeDate">
          <ElOption
            v-for="(label, value) in pendingBookingLabels"
            :key="value"
            :label="label"
            :value="value"
          />
        </ElSelect>
      </ElFormItem>
      <div class="filter-actions">
        <ElButton type="primary" native-type="submit" :disabled="!view.storeDate">查询</ElButton>
        <ElButton :disabled="!view.storeDate" @click="resetFilters">重置</ElButton>
      </div>
    </ElForm>

    <div class="list-toolbar">
      <nav class="list-modes" aria-label="预约列表视图">
        <ElButton
          :type="view.mode === 'all' ? 'primary' : undefined"
          :plain="view.mode === 'all'"
          :aria-pressed="view.mode === 'all'"
          :disabled="!view.storeDate"
          @click="changeMode('all')"
        >
          全部预约
        </ElButton>
        <ElButton
          :type="view.mode === 'pending' ? 'primary' : undefined"
          :plain="view.mode === 'pending'"
          :aria-pressed="view.mode === 'pending'"
          :disabled="!view.storeDate"
          @click="changeMode('pending')"
        >
          待处理
          <ElTag
            v-if="pendingCount !== null"
            class="pending-count"
            type="warning"
            size="small"
            round
            disable-transitions
            >{{ pendingCount }}</ElTag
          >
        </ElButton>
      </nav>
      <div class="list-tools">
        <ElButton
          aria-controls="booking-search"
          :aria-expanded="view.searchVisible"
          @click="view.searchVisible = !view.searchVisible"
        >
          {{ view.searchVisible ? '隐藏搜索' : '显示搜索' }}
        </ElButton>
        <ElButton :loading="loading || loadingOverview" @click="refresh(true)">刷新</ElButton>
      </div>
    </div>

    <ElAlert
      v-if="overviewError"
      class="list-notice"
      :title="overviewError"
      type="error"
      :closable="false"
      show-icon
    >
      <ElButton size="small" :disabled="loading || loadingOverview" @click="refresh()"
        >重试</ElButton
      >
    </ElAlert>
    <template v-if="view.storeDate">
      <p class="list-scope" aria-live="polite">
        {{ activeQuery.date || '全部日期' }}
        <template v-if="searchLabel"> · 搜索「{{ searchLabel }}」 </template>
      </p>
      <ElAlert
        v-if="listError"
        class="list-notice"
        :title="listError"
        type="error"
        :closable="false"
        show-icon
      >
        <ElButton size="small" @click="loadPage({ keepRows: true })">重试</ElButton>
      </ElAlert>
      <div
        v-if="rows.length || loading"
        v-loading="loading"
        class="booking-results"
        element-loading-text="正在加载预约…"
        :aria-busy="loading"
      >
        <div v-if="rows.length" class="booking-table-scroll">
          <ElTable class="booking-table" :data="rows" row-key="id" aria-label="预约列表">
            <ElTableColumn label="预约时段" min-width="150">
              <template #default="{ row }">
                <span class="booking-date">{{ row.start_at.slice(0, 10) }}</span>
                <span class="booking-time">{{ bookingTimeRange(row) }}</span>
              </template>
            </ElTableColumn>
            <ElTableColumn prop="service_name_snapshot" label="服务项目" min-width="116" />
            <ElTableColumn label="预约编号" min-width="92">
              <template #default="{ row }">#{{ row.id }}</template>
            </ElTableColumn>
            <ElTableColumn label="预约状态" min-width="145">
              <template #default="{ row }">
                <ElTag :type="bookingStatusTypes[row.status]" effect="light" disable-transitions>
                  {{ bookingStatusLabels[row.status] }}
                </ElTag>
              </template>
            </ElTableColumn>
            <ElTableColumn label="处理提示" min-width="95">
              <template #default="{ row }">
                <span
                  :class="{
                    'task-label': bookingPendingLabel(row, loadedAt, view.mode === 'pending'),
                  }"
                >
                  {{
                    bookingPendingLabel(row, loadedAt, view.mode === 'pending') ||
                    (row.status === 'cancelled' && row.customer_notification_status === 'notified'
                      ? '已通知'
                      : '—')
                  }}
                </span>
              </template>
            </ElTableColumn>
            <ElTableColumn label="操作" min-width="72" align="right">
              <template #default="{ row }">
                <RouterLink
                  v-slot="{ href, navigate }"
                  :to="{ name: 'booking-detail', params: { bookingId: row.id } }"
                  custom
                >
                  <ElLink
                    :href="href"
                    :aria-label="'查看预约 ' + row.id"
                    type="primary"
                    @click="navigate"
                    >详情</ElLink
                  >
                </RouterLink>
              </template>
            </ElTableColumn>
          </ElTable>
        </div>
      </div>
      <ElEmpty
        v-else-if="!listError"
        :image-size="56"
        :description="
          view.mode === 'pending' && activeQuery.pendingAction === 'customer_notification'
            ? '暂无符合条件的待告知预约'
            : '暂无符合条件的预约'
        "
        class="list-empty"
        role="status"
      >
        <ElButton text type="primary" @click="resetFilters">重置筛选</ElButton>
      </ElEmpty>
      <ElPagination
        v-if="!loading || total > 0"
        class="booking-pagination"
        aria-label="预约分页"
        size="small"
        background
        layout="total, sizes, prev, pager, next, jumper"
        :pager-count="5"
        :total="total"
        :page-count="lastPage"
        :current-page="activeQuery.page"
        :page-size="view.pageSize"
        :page-sizes="pageSizes"
        :disabled="loading"
        @update:current-page="changePage"
        @update:page-size="changePageSize"
      />
    </template>
    <p v-else-if="loadingOverview" class="list-scope" role="status">正在读取门店日期…</p>
  </section>
</template>

<style scoped lang="scss">
.list-heading {
  display: flex;
  margin-bottom: var(--space-medium);
}
.list-heading .page-heading {
  margin: 0;
}
.list-modes,
.list-tools,
.booking-filters,
.filter-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-small);
}
.list-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-small);
  padding-block: var(--space-small);
  border-bottom: 1px solid var(--brand-line);
}
.list-tools {
  margin-left: auto;
}
.list-toolbar .el-button + .el-button,
.filter-actions .el-button + .el-button {
  margin-left: 0;
}
.pending-count {
  margin-left: 5px;
  --el-tag-text-color: #69451c;
}
.booking-search {
  display: flex;
  align-items: flex-start;
  gap: var(--space-small);
  max-width: 460px;
  margin-bottom: var(--space-medium);
}
.booking-search-field {
  flex: 1;
  min-width: 0;
  margin: 0;
}
.booking-filters {
  align-items: flex-end;
  gap: var(--space-small) var(--space-medium);
  padding-bottom: 4px;
}
.booking-filter {
  width: 165px;
  max-width: 100%;
  margin: 0;
}
.booking-filter :deep(.el-form-item__label) {
  margin-bottom: 5px;
  color: var(--brand-muted);
  font-size: var(--font-caption);
}
.booking-date-filter {
  width: 264px;
}
.booking-date-field {
  display: flex;
  align-items: center;
  gap: var(--space-small);
  width: 100%;
}
.booking-date-field :deep(.el-date-editor) {
  flex: 1;
  min-width: 0;
}
.booking-date-field .el-button + .el-button {
  margin-left: 0;
}
:global(.booking-date-popper .el-date-picker) {
  max-width: calc(100vw - 24px);
}
:global(.booking-date-popper .el-date-picker .el-picker-panel__content) {
  width: auto;
}
.list-scope {
  overflow-wrap: anywhere;
  margin: var(--space-small) 0;
  color: var(--brand-muted);
  font-size: var(--font-caption);
}
.list-notice {
  margin: var(--space-small) 0;
}
.list-notice :deep(.el-alert__description) {
  margin-top: var(--space-small);
}
.booking-results {
  min-height: 108px;
}
.booking-table-scroll {
  overflow-x: auto;
}
.booking-table {
  min-width: 670px;
  --el-table-header-bg-color: #f1f4f1;
  --el-table-header-text-color: var(--brand-text);
  --el-table-tr-bg-color: var(--brand-card);
  --el-table-border-color: var(--brand-line);
}
.booking-date {
  display: block;
  color: var(--brand-muted);
  font-size: var(--font-caption);
}
.booking-time,
.page-number {
  font-variant-numeric: tabular-nums;
}
.task-label {
  color: #815419;
}
.list-empty {
  padding: var(--space-large) 0;
}
.booking-pagination {
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: var(--space-small);
  margin-top: var(--space-small);
}
.booking-pagination :deep(.el-pagination__sizes),
.booking-pagination :deep(.el-pagination__total) {
  margin: 0;
}
.booking-pagination :deep(.el-pagination__jump) {
  margin-left: 0;
}
</style>
