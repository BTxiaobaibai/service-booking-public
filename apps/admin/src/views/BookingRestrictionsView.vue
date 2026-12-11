<!-- 后台预约限制：搜索当前有效的限制并核对原因后提前解除。 -->
<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import {
  bookingRestrictionSources,
  listActiveAdminRestrictions,
  releaseAdminRestriction,
} from '../api/bookings.js';

const pageSize = 20;
const maxPage = Math.floor(1_000_000 / pageSize) + 1;
const searchInput = ref('');
const keyword = ref('');
const page = ref(1);
const total = ref(0);
const rows = ref([]);
const loading = ref(false);
const listError = ref('');
const selected = ref(null);
const dialogOpen = ref(false);
const reason = ref('');
const actionError = ref('');
const submitting = ref(false);
const pageCount = computed(() => countPages(total.value));
const reasonValid = computed(() => reason.value.trim().length > 0 && reason.value.length <= 500);
let listRequest;
let releaseRequest;

// 将有效总数换算为后端允许访问的最后一页。
function countPages(count) {
  return Math.max(1, Math.min(maxPage, Math.ceil(count / pageSize)));
}

// 使用门店时区的接口时间，展示到分钟。
function formatTime(time) {
  return time.slice(0, 16).replace('T', ' ');
}

// 昵称为空时用顾客编号帮助运营核对。
function customerName(row) {
  return row.display_name?.trim() || '顾客 #' + row.user_id;
}

// 按请求快照查询；筛选变化或离开页面时取消旧请求。
async function loadPage(keepRows = false) {
  listRequest?.abort();
  const request = new AbortController();
  listRequest = request;
  loading.value = true;
  listError.value = '';
  if (!keepRows) rows.value = [];
  const query = keyword.value;
  let requestedPage = page.value;
  try {
    // 分页补查沿用同一关键词和取消信号。
    const fetchPage = (current) =>
      listActiveAdminRestrictions(
        { keyword: query, offset: (current - 1) * pageSize, limit: pageSize },
        request.signal,
      );
    let result = await fetchPage(requestedPage);
    // 总数减少导致末页失效时，回到仍可访问的最后一页。
    while (!request.signal.aborted && requestedPage > countPages(result.total)) {
      requestedPage = countPages(result.total);
      result = await fetchPage(requestedPage);
    }
    if (request.signal.aborted) return false;
    total.value = result.total;
    page.value = requestedPage;
    rows.value = result.items;
    return true;
  } catch (error) {
    if (!request.signal.aborted) listError.value = error.message || '无法读取预约限制，请重试。';
    return false;
  } finally {
    if (!request.signal.aborted) loading.value = false;
  }
}

// 输入框中的草稿只在点击搜索或按回车时生效。
function submitSearch() {
  const query = searchInput.value.trim();
  if (submitting.value || (loading.value && query === keyword.value)) return;
  searchInput.value = query;
  keyword.value = query;
  page.value = 1;
  total.value = 0;
  void loadPage();
}

// 清空搜索并重新取全部有效限制。
function clearSearch() {
  searchInput.value = '';
  submitSearch();
}

// 保留已应用的关键词和页码，主动刷新成功时给出轻提示。
async function refresh() {
  if (loading.value || submitting.value) return;
  if (await loadPage(true)) ElMessage.success('列表已刷新');
}

// 分页只改变偏移，不修改已应用的关键词。
function changePage(nextPage) {
  if (
    loading.value ||
    submitting.value ||
    nextPage === page.value ||
    nextPage < 1 ||
    nextPage > pageCount.value
  )
    return;
  page.value = nextPage;
  void loadPage();
}

// 从有效列表锁定本次核对的记录，清除上次操作的草稿和错误。
function openRelease(row) {
  if (loading.value || submitting.value || dialogOpen.value) return;
  selected.value = row;
  reason.value = '';
  actionError.value = '';
  dialogOpen.value = true;
}

// 已解除、已到期或记录不存在时，移除旧行并重新查询。
async function refreshAfterRelease(id) {
  dialogOpen.value = false;
  if (rows.value.some((row) => row.id === id)) {
    rows.value = rows.value.filter((row) => row.id !== id);
    total.value = Math.max(0, total.value - 1);
  }
  await loadPage(true);
}

// 只提交本条限制编号与核实原因；网络失败时保留输入供重试。
async function submitRelease() {
  if (submitting.value || !dialogOpen.value || !selected.value || !reasonValid.value) return;
  const id = selected.value.id;
  const request = new AbortController();
  releaseRequest = request;
  submitting.value = true;
  actionError.value = '';
  try {
    const result = await releaseAdminRestriction(id, reason.value.trim(), request.signal);
    if (request.signal.aborted) return;
    if (result.releasedAt) {
      ElMessage.success('限制已解除');
    } else if (Date.parse(result.expiresAt) <= Date.now()) {
      ElMessage.warning('该限制已到期');
    } else {
      ElMessage.warning('该限制当前不可操作');
    }
    await refreshAfterRelease(id);
  } catch (error) {
    if (request.signal.aborted) return;
    if (error.code === 500026) {
      ElMessage.warning(error.message);
      await refreshAfterRelease(id);
    } else {
      actionError.value = error.message || '暂时无法解除限制，请重试。';
    }
  } finally {
    if (!request.signal.aborted) submitting.value = false;
  }
}

// 首次进入从服务端读取有效限制。
onMounted(() => {
  void loadPage();
});

// 离页时取消前端等待，重新进入会重新读取服务端状态。
onBeforeUnmount(() => {
  listRequest?.abort();
  releaseRequest?.abort();
});
</script>

<template>
  <section aria-labelledby="booking-restrictions-heading">
    <h1 id="booking-restrictions-heading" class="page-heading">预约限制</h1>

    <ElForm class="restriction-search" aria-label="搜索有效限制" @submit.prevent="submitSearch">
      <ElFormItem label="顾客" for="restriction-keyword">
        <ElInput
          id="restriction-keyword"
          v-model="searchInput"
          maxlength="50"
          placeholder="输入昵称或顾客编号"
          :disabled="submitting"
        />
      </ElFormItem>
      <ElButton type="primary" native-type="submit" :disabled="submitting">搜索</ElButton>
      <ElButton :disabled="submitting" @click="clearSearch">清空</ElButton>
    </ElForm>

    <div class="restriction-toolbar">
      <h2>当前生效</h2>
      <ElButton :disabled="loading || submitting" @click="refresh">刷新</ElButton>
    </div>
    <ElAlert v-if="listError" :title="listError" type="error" :closable="false" show-icon>
      <ElButton size="small" :disabled="submitting" @click="loadPage(true)">重试</ElButton>
    </ElAlert>

    <ElTable
      v-loading="loading"
      :data="rows"
      row-key="id"
      class="restriction-table"
      aria-label="当前有效的预约限制"
    >
      <ElTableColumn label="顾客昵称" min-width="122">
        <template #default="{ row }">{{ customerName(row) }}</template>
      </ElTableColumn>
      <ElTableColumn label="顾客编号" prop="user_id" min-width="86" />
      <ElTableColumn label="联系电话" min-width="110">
        <template #default="{ row }">{{ row.booking_phone_masked || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="限制来源" min-width="94">
        <template #default="{ row }">
          <ElTag size="small" :type="row.source_type === 'late_cancel' ? 'warning' : 'primary'">
            {{ bookingRestrictionSources[row.source_type] }}
          </ElTag>
        </template>
      </ElTableColumn>
      <ElTableColumn label="到期时间" min-width="156">
        <template #default="{ row }">{{ formatTime(row.expires_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作" min-width="88" align="right">
        <template #default="{ row }">
          <ElButton
            link
            type="primary"
            :aria-label="'提前解除顾客 ' + row.user_id + ' 的预约限制'"
            :disabled="loading || submitting"
            @click="openRelease(row)"
          >
            提前解除
          </ElButton>
        </template>
      </ElTableColumn>
      <template #empty>
        <span v-if="loading">正在加载预约限制…</span>
        <span v-else-if="listError">暂时无法读取列表</span>
        <span v-else>{{ keyword ? '未找到符合条件的有效限制' : '当前没有生效的预约限制' }}</span>
      </template>
    </ElTable>

    <div class="restriction-pagination">
      <span>共 {{ total }} 条</span>
      <span>{{ pageSize }} 条/页</span>
      <ElPagination
        :current-page="page"
        :page-size="pageSize"
        :page-count="pageCount"
        :disabled="loading || submitting"
        layout="prev, pager, next, jumper"
        background
        @update:current-page="changePage"
      />
    </div>

    <ElDialog
      v-model="dialogOpen"
      title="提前解除预约限制"
      width="min(460px, calc(100vw - 32px))"
      align-center
      destroy-on-close
      :close-on-click-modal="!submitting"
      :close-on-press-escape="!submitting"
      :show-close="!submitting"
    >
      <template v-if="selected">
        <div class="restriction-summary">
          <strong>{{ customerName(selected) }}</strong>
          <span v-if="selected.display_name?.trim()">顾客 #{{ selected.user_id }}</span>
          <dl>
            <div>
              <dt>联系电话</dt>
              <dd>{{ selected.booking_phone_masked || '—' }}</dd>
            </div>
            <div>
              <dt>限制来源</dt>
              <dd>{{ bookingRestrictionSources[selected.source_type] }}</dd>
            </div>
            <div>
              <dt>到期时间</dt>
              <dd>{{ formatTime(selected.expires_at) }}</dd>
            </div>
          </dl>
        </div>
        <ElAlert
          class="restriction-effect"
          title="解除后，顾客可重新预约，原违规次数保留。"
          type="warning"
          :closable="false"
          show-icon
        />
        <ElForm label-position="top" class="restriction-confirm" @submit.prevent="submitRelease">
          <ElFormItem label="解除原因" for="restriction-reason" required>
            <ElInput
              id="restriction-reason"
              v-model="reason"
              type="textarea"
              :rows="3"
              maxlength="500"
              show-word-limit
              placeholder="填写解除依据，仅门店可见"
              :disabled="submitting"
            />
          </ElFormItem>
          <ElAlert
            v-if="actionError"
            :title="actionError"
            type="error"
            :closable="false"
            show-icon
          />
          <div class="restriction-actions">
            <ElButton :disabled="submitting" @click="dialogOpen = false">返回</ElButton>
            <ElButton
              type="primary"
              native-type="submit"
              :disabled="!reasonValid"
              :loading="submitting"
            >
              确认解除
            </ElButton>
          </div>
        </ElForm>
      </template>
    </ElDialog>
  </section>
</template>

<style scoped lang="scss">
.restriction-search,
.restriction-toolbar,
.restriction-pagination,
.restriction-actions,
.restriction-summary dl {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-small);
}
.restriction-search .el-form-item {
  margin: 0;
}
.restriction-search .el-input {
  width: min(236px, 46vw);
}
.restriction-search .el-button + .el-button,
.restriction-actions .el-button + .el-button {
  margin-left: 0;
}
.restriction-toolbar {
  justify-content: space-between;
  margin: var(--space-medium) 0 var(--space-small);
}
.restriction-toolbar h2 {
  margin: 0;
  color: var(--brand-deep);
  font-size: var(--font-emphasis);
}
.restriction-table {
  --el-table-header-bg-color: #edf2ee;
  --el-table-tr-bg-color: var(--brand-card);
  --el-table-border-color: var(--brand-line);
  --el-table-bg-color: var(--brand-card);
}
.restriction-pagination {
  justify-content: flex-end;
  margin-top: var(--space-medium);
  color: var(--brand-muted);
  font-size: var(--font-caption);
}
.restriction-pagination :deep(.el-pagination) {
  flex-wrap: wrap;
  row-gap: var(--space-small);
}
.restriction-summary {
  margin-bottom: var(--space-small);
  padding: var(--space-small) var(--space-medium);
  border-radius: 6px;
  background: var(--brand-soft);
  overflow-wrap: anywhere;
}
.restriction-summary span {
  margin-left: var(--space-small);
  color: var(--brand-muted);
}
.restriction-summary dl {
  align-items: flex-start;
  gap: var(--space-small) var(--space-large);
  margin: var(--space-small) 0 0;
}
.restriction-summary dt {
  color: var(--brand-muted);
  font-size: var(--font-caption);
}
.restriction-summary dd {
  margin: 0;
}
.restriction-effect {
  --el-color-warning: #77501d;
  --el-color-warning-light-9: #f7eedc;
}
.restriction-confirm,
.restriction-actions {
  margin-top: var(--space-medium);
}
.restriction-actions {
  justify-content: flex-end;
}
</style>
