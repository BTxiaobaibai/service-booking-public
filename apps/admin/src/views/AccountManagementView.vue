<!-- PC 账号管理：查询微信和后台账号，确认新增、授权、启停及密码重置。 -->
<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import {
  createOperator,
  listAdminUsers,
  resetAdminUserPassword,
  updateAdminUserAccess,
} from '../api/accounts.js';
import { getFieldError } from '#admin-http';
import BookingViolationDialog from '../components/BookingViolationDialog.vue';
import { useAdminSession } from '#admin-session';

const roleLabels = { admin: '管理员', operator: '运营', customer: '顾客' };
const pageSizes = [10, 20, 50];
const actions = {
  create: {
    title: '新增运营账号',
    confirm: '创建账号',
    description: '账号首次登录后须先修改临时密码。',
  },
  grant: {
    title: '授权运营',
    confirm: '确认授权',
    success: '已授予运营权限。',
    description: '账号将获得运营权限，已有会话将失效。',
    changes: { role: 'operator' },
  },
  revoke: {
    title: '撤销运营权限',
    confirm: '确认撤权',
    success: '已撤销运营权限。',
    description: '账号将失去运营权限，已有会话将失效。',
    changes: { role: 'customer' },
    danger: true,
  },
  disable: {
    title: '停用账号',
    confirm: '确认停用',
    success: '账号已停用。',
    description: '账号将无法登录，当前会话立即失效。已有预约与业务记录保留。',
    changes: { is_active: false },
    danger: true,
  },
  enable: {
    title: '启用账号',
    confirm: '确认启用',
    success: '账号已启用。',
    description: '账号可按当前角色和已设置的登录方式重新登录。',
    changes: { is_active: true },
  },
  reset: {
    title: '重置密码',
    confirm: '确认重置',
    success: '密码已重置，目标账号下次登录须先改密。',
    description: '旧密码和已有会话将失效，目标账号下次登录须先修改临时密码。',
  },
};

const session = useAdminSession();
const searchInput = ref('');
const appliedQuery = ref('');
const loginType = ref('');
const page = ref(1);
const pageSize = ref(10);
const total = ref(0);
const rows = ref([]);
const loading = ref(false);
const listError = ref('');
const searchError = ref('');
const pageCount = computed(() => countPages(total.value, pageSize.value));
let listRequest;

const dialogOpen = ref(false);
const operation = ref('create');
const target = ref(null);
const action = computed(() => actions[operation.value]);
const form = reactive({ username: '', admin_password: '', temporary_password: '' });
const fieldErrors = reactive({ username: '', admin_password: '', temporary_password: '' });
const actionError = ref('');
const submitting = ref(false);
const violationAccount = ref(null);
let actionRequest;
let feedbackToast;

// 确认框说明本次操作对目标账号以及已有会话的实际影响。
const actionDescription = computed(() => {
  let description = action.value.description;
  const account = target.value;
  if (!account) return description;
  if (operation.value === 'grant' && account.has_wechat_identity) {
    description += account.is_active
      ? '重新登录小程序后可进入运营工作台。'
      : '账号启用并重新登录后可进入小程序运营工作台。';
  }
  if (operation.value === 'revoke') {
    if (account.username) description += '撤权后无法进入 PC 后台。';
    if (account.has_wechat_identity) description += '账号启用时可继续使用顾客功能。';
  }
  return description;
});

// 限制页码在接口允许的偏移范围内，也处理空列表。
function countPages(count, size) {
  return Math.max(1, Math.min(Math.ceil(count / size), Math.floor(1_000_000 / size) + 1));
}

// 按已应用的条件读取账号，取消旧请求；新增成功后定位到后台账号的末页。
async function loadAccounts(showNewest = false) {
  listRequest?.abort();
  const request = new AbortController();
  listRequest = request;
  loading.value = true;
  listError.value = '';
  const exactMatch = appliedQuery.value.startsWith('#');
  const filters = {
    userId: exactMatch ? Number(appliedQuery.value.slice(1)) : null,
    keyword: exactMatch ? '' : appliedQuery.value,
    loginType: loginType.value,
    limit: pageSize.value,
  };
  let requestedPage = page.value;
  try {
    // 同一请求内回到有效页时沿用最初的筛选和取消信号。
    const fetchPage = (current) =>
      listAdminUsers({ ...filters, offset: (current - 1) * filters.limit }, request.signal);
    let result = await fetchPage(requestedPage);
    const lastPage = countPages(result.total, filters.limit);
    if (
      !request.signal.aborted &&
      requestedPage !== lastPage &&
      (showNewest || requestedPage > lastPage)
    ) {
      requestedPage = lastPage;
      result = await fetchPage(requestedPage);
    }
    if (request.signal.aborted) return;
    page.value = requestedPage;
    total.value = result.total;
    rows.value = result.items;
  } catch (error) {
    if (!request.signal.aborted) listError.value = error.message || '读取账号列表失败，请重试。';
  } finally {
    if (!request.signal.aborted) loading.value = false;
  }
}

// 输入 #编号时做精确查询，普通数字保留为昵称；新搜索从第一页读取。
function search() {
  const query = searchInput.value.trim();
  if (submitting.value || (loading.value && query === appliedQuery.value)) return;
  searchError.value = '';
  if (query.startsWith('#') && !/^#[1-9]\d{0,9}$/.test(query)) {
    searchError.value = '请输入 # 加账号编号，例如 #208。';
    return;
  }
  if (query.startsWith('#') && Number(query.slice(1)) > 2_147_483_647) {
    searchError.value = '账号编号超出范围。';
    return;
  }
  searchInput.value = query;
  appliedQuery.value = query;
  page.value = 1;
  void loadAccounts();
}

// 登录方式切换只叠加到已应用的搜索条件。
function filterByLoginType(value) {
  if (submitting.value || value === loginType.value) return;
  loginType.value = value;
  page.value = 1;
  void loadAccounts();
}

// 清除列表的昵称、编号和登录方式条件。
function resetFilters() {
  if (submitting.value) return;
  searchInput.value = '';
  appliedQuery.value = '';
  loginType.value = '';
  searchError.value = '';
  page.value = 1;
  void loadAccounts();
}

// 选择已有页码时，继续使用当前搜索和登录方式。
function changePage(value) {
  if (
    loading.value ||
    submitting.value ||
    value === page.value ||
    value < 1 ||
    value > pageCount.value
  )
    return;
  page.value = value;
  void loadAccounts();
}

// 调整每页数量时回到第一页，保持查询条件。
function changePageSize(size) {
  if (loading.value || submitting.value || !pageSizes.includes(size) || pageSize.value === size)
    return;
  pageSize.value = size;
  page.value = 1;
  void loadAccounts();
}

// 清理弹框输入和错误，密码仅存在于当前表单。
function clearForm() {
  for (const field of Object.keys(form)) {
    form[field] = '';
    fieldErrors[field] = '';
  }
  actionError.value = '';
}

// 打开操作前锁定当前行；管理员受保护，微信独立账号不显示密码操作。
function openAction(key, account = null) {
  if (loading.value || submitting.value || dialogOpen.value || account?.role === 'admin') return;
  if (key === 'reset' && !account?.username) return;
  clearForm();
  target.value = account;
  operation.value = key;
  dialogOpen.value = true;
}

// 关闭后立即清掉密码，提交期间由调用方控制关闭。
function dismissAction() {
  dialogOpen.value = false;
  clearForm();
}

// 避免关闭动画结束时清空刚重新打开的表单。
function cleanClosedDialog() {
  if (!dialogOpen.value) clearForm();
}

// 校验密码长度和后台登录名，其他凭据与权限检查由服务端完成。
function validAction(key) {
  for (const field of Object.keys(fieldErrors)) fieldErrors[field] = '';
  actionError.value = '';
  if (key === 'create' && !/^[a-zA-Z0-9_]{3,32}$/.test(form.username.trim())) {
    fieldErrors.username = '请使用 3 至 32 位字母、数字或下划线。';
  }
  if (key === 'reset' && (!form.admin_password || [...form.admin_password].length > 128)) {
    fieldErrors.admin_password = '请输入正确长度的管理员当前密码。';
  }
  if (key === 'create' || key === 'reset') {
    const size = [...form.temporary_password].length;
    if (size < 15 || size > 128) fieldErrors.temporary_password = '请输入 15 至 128 位临时密码。';
  }
  return !Object.values(fieldErrors).some(Boolean);
}

// 将后端公开的错误放在当前弹框，便于更正后再提交。
function showActionError(error, key) {
  for (const field of Object.keys(fieldErrors)) {
    fieldErrors[field] = getFieldError(
      error,
      key === 'create' && field === 'temporary_password' ? 'password' : field,
    );
  }
  if (error.code === 200005 && key === 'reset')
    fieldErrors.admin_password = '管理员当前密码不正确。';
  if (error.code === 200014) fieldErrors.username = error.message;
  if (error.code === 200011 || error.code === 200012)
    fieldErrors.temporary_password = error.message;
  if (Object.values(fieldErrors).some(Boolean)) return;
  const message = error.message || '操作未完成，请稍后重试。';
  actionError.value = error.retryAfter
    ? message + ' 可在 ' + error.retryAfter + ' 秒后重试。'
    : message;
}

// 连续处理多笔账号时只展示最近一次操作结果。
function showFeedback(message, type = 'success') {
  feedbackToast?.close();
  feedbackToast = ElMessage({ message, type });
}

// 只提交本次确认的修改，成功后重取列表，失败保留弹框供用户处理。
async function submitAction() {
  const key = operation.value;
  const account = target.value;
  if (submitting.value || !dialogOpen.value || (key !== 'create' && !account) || !validAction(key))
    return;
  const request = new AbortController();
  actionRequest = request;
  submitting.value = true;
  try {
    if (key === 'create') {
      const created = await createOperator(
        form.username.trim(),
        form.temporary_password,
        request.signal,
      );
      if (request.signal.aborted) return;
      searchInput.value = '';
      appliedQuery.value = '';
      loginType.value = 'password';
      searchError.value = '';
      page.value = 1;
      showFeedback('已创建运营账号 #' + created.id + '。');
    } else if (key === 'reset') {
      await resetAdminUserPassword(
        account.id,
        form.admin_password,
        form.temporary_password,
        request.signal,
      );
    } else {
      await updateAdminUserAccess(account.id, actions[key].changes, request.signal);
    }

    if (request.signal.aborted) return;
    if (key !== 'create') showFeedback(actions[key].success);
    dismissAction();
    await loadAccounts(key === 'create');
  } catch (error) {
    if (request.signal.aborted) return;
    if ([200013, 200015, 200016, 200017].includes(error.code)) {
      showFeedback(error.message, 'warning');
      dismissAction();
      await loadAccounts();
      return;
    }
    showActionError(error, key);
  } finally {
    if (!request.signal.aborted) submitting.value = false;
  }
}

onMounted(loadAccounts);
// 路由离开后取消在途请求，避免回写旧页面或留存密码。
// 锁定工作区时清除新建和重置表单中的密码。
watch(
  () => session.reauthRequired,
  (required) => {
    if (!required) return;
    form.admin_password = '';
    form.temporary_password = '';
  },
);

onBeforeUnmount(() => {
  listRequest?.abort();
  actionRequest?.abort();
  feedbackToast?.close();
  clearForm();
});
</script>

<template>
  <section class="account-page">
    <h1 class="page-heading">账号管理</h1>

    <ElForm class="account-filters" label-position="top" @submit.prevent="search">
      <ElFormItem label="账号搜索" :error="searchError" class="account-search">
        <ElInput
          v-model="searchInput"
          placeholder="昵称或 #账号编号"
          maxlength="50"
          clearable
          autocomplete="off"
          :disabled="submitting"
          @input="searchError = ''"
        />
      </ElFormItem>
      <ElFormItem label="登录方式" class="login-type">
        <ElSelect
          :model-value="loginType"
          placeholder="全部"
          :disabled="submitting"
          @update:model-value="filterByLoginType"
        >
          <ElOption label="全部" value="" />
          <ElOption label="微信账号" value="wechat" />
          <ElOption label="后台账号" value="password" />
        </ElSelect>
      </ElFormItem>
      <div class="filter-actions">
        <ElButton native-type="submit" type="primary" :disabled="submitting">搜索</ElButton>
        <ElButton :disabled="submitting" @click="resetFilters">重置</ElButton>
      </div>
    </ElForm>

    <div class="account-toolbar">
      <ElButton
        type="primary"
        plain
        :disabled="loading || submitting"
        @click="openAction('create')"
      >
        ＋ 新增运营账号
      </ElButton>
    </div>

    <div v-if="listError" class="list-error">
      <ElAlert :title="listError" type="error" show-icon :closable="false" />
      <ElButton :disabled="loading || submitting" @click="loadAccounts()">重新加载</ElButton>
    </div>
    <ElTable v-else v-loading="loading" :data="rows" row-key="id" class="account-table">
      <ElTableColumn label="编号" width="78">
        <template #default="{ row }">#{{ row.id }}</template>
      </ElTableColumn>
      <ElTableColumn label="昵称" prop="display_name" min-width="96" show-overflow-tooltip>
        <template #default="{ row }">{{ row.display_name?.trim() || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="后台登录名" prop="username" min-width="116" show-overflow-tooltip>
        <template #default="{ row }">{{ row.username || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="登录方式" min-width="104">
        <template #default="{ row }">
          <div class="login-tags">
            <ElTag v-if="row.has_wechat_identity" size="small">微信</ElTag>
            <ElTag v-if="row.username" size="small" type="info">后台</ElTag>
            <span v-if="!row.has_wechat_identity && !row.username" class="muted">—</span>
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="角色" width="80">
        <template #default="{ row }">
          <ElTag size="small" :type="row.role === 'customer' ? 'info' : 'primary'">
            {{ roleLabels[row.role] }}
          </ElTag>
        </template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="84">
        <template #default="{ row }">
          <ElTag size="small" :type="row.is_active ? 'success' : 'danger'">
            {{ row.is_active ? '已启用' : '已停用' }}
          </ElTag>
        </template>
      </ElTableColumn>
      <ElTableColumn label="改密状态" width="90">
        <template #default="{ row }">
          <ElTag v-if="row.username && row.must_change_password" size="small" type="warning">
            待改密
          </ElTag>
          <span v-else class="muted">{{ row.username ? '无需改密' : '—' }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="操作" align="right" min-width="224">
        <template #default="{ row }">
          <span v-if="row.role === 'admin'" class="muted">管理员保护</span>
          <div v-else class="row-actions">
            <ElButton
              v-if="row.has_wechat_identity"
              type="primary"
              link
              :disabled="loading || submitting"
              @click="violationAccount = row"
            >
              预约违规
            </ElButton>
            <ElButton
              type="primary"
              link
              :disabled="loading || submitting"
              @click="openAction(row.role === 'operator' ? 'revoke' : 'grant', row)"
            >
              {{ row.role === 'operator' ? '撤销运营' : '授权运营' }}
            </ElButton>
            <ElButton
              :type="row.is_active ? 'danger' : 'primary'"
              link
              :disabled="loading || submitting"
              @click="openAction(row.is_active ? 'disable' : 'enable', row)"
            >
              {{ row.is_active ? '停用' : '启用' }}
            </ElButton>
            <ElButton
              v-if="row.username"
              type="primary"
              link
              :disabled="loading || submitting"
              @click="openAction('reset', row)"
            >
              重置密码
            </ElButton>
          </div>
        </template>
      </ElTableColumn>
      <template #empty>
        <span class="muted">{{ loading ? '正在加载账号…' : '没有符合条件的账号' }}</span>
      </template>
    </ElTable>

    <div v-if="!listError" class="account-pagination">
      <ElPagination
        background
        small
        layout="total, sizes, prev, pager, next, jumper"
        :total="total"
        :page-count="pageCount"
        :current-page="page"
        :page-size="pageSize"
        :page-sizes="pageSizes"
        :pager-count="5"
        :disabled="loading || submitting"
        @update:current-page="changePage"
        @update:page-size="changePageSize"
      />
    </div>

    <BookingViolationDialog
      v-if="violationAccount"
      :account="violationAccount"
      @closed="violationAccount = null"
    />

    <ElDialog
      v-model="dialogOpen"
      :title="action.title"
      width="min(460px, calc(100vw - 24px))"
      :show-close="!submitting"
      :close-on-press-escape="!submitting"
      :close-on-click-modal="false"
      @closed="cleanClosedDialog"
    >
      <div v-if="target" class="account-target">
        <span class="muted">操作账号</span>
        <strong>
          #{{ target.id
          }}<template v-if="target.display_name"> · {{ target.display_name }}</template>
          <template v-if="target.username"> · {{ target.username }}</template>
        </strong>
      </div>
      <p class="dialog-description">{{ actionDescription }}</p>
      <ElForm
        id="account-action-form"
        label-position="top"
        class="dialog-fields"
        :disabled="submitting"
        @submit.prevent="submitAction"
      >
        <ElFormItem v-if="operation === 'create'" label="后台登录名" :error="fieldErrors.username">
          <ElInput
            v-model="form.username"
            maxlength="32"
            placeholder="如 front_desk_2"
            autocomplete="off"
          />
          <span class="form-hint">3 至 32 位字母、数字或下划线</span>
        </ElFormItem>
        <ElFormItem
          v-if="operation === 'reset'"
          label="管理员当前密码"
          :error="fieldErrors.admin_password"
        >
          <ElInput
            v-model="form.admin_password"
            type="password"
            maxlength="128"
            autocomplete="current-password"
            placeholder="请输入管理员当前密码"
          />
        </ElFormItem>
        <ElFormItem
          v-if="operation === 'create' || operation === 'reset'"
          label="临时密码"
          :error="fieldErrors.temporary_password"
        >
          <ElInput
            v-model="form.temporary_password"
            type="password"
            maxlength="128"
            autocomplete="new-password"
            placeholder="请输入临时密码"
            show-password
          />
          <span class="form-hint">15 至 128 个字符</span>
        </ElFormItem>
        <ElAlert v-if="actionError" :title="actionError" type="error" show-icon :closable="false" />
      </ElForm>
      <template #footer>
        <ElButton :disabled="submitting" @click="dismissAction">取消</ElButton>
        <ElButton
          native-type="submit"
          form="account-action-form"
          :type="action.danger ? 'danger' : 'primary'"
          :loading="submitting"
        >
          {{ action.confirm }}
        </ElButton>
      </template>
    </ElDialog>
  </section>
</template>

<style scoped lang="scss">
.account-page {
  min-width: 0;
}

.account-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 8px 12px;
}

.account-filters :deep(.el-form-item) {
  margin: 0 0 8px;
}

.account-search {
  flex: 0 1 280px;
  min-width: 0;
}

.login-type {
  width: 136px;
}

.filter-actions {
  display: flex;
  padding-top: 28px;
}

.account-toolbar {
  margin: 6px 0 8px;
}

.account-table {
  --el-table-bg-color: var(--brand-card);
  --el-table-tr-bg-color: var(--brand-card);
  --el-table-border-color: var(--brand-line);
  --el-table-header-bg-color: #eff3f0;
  --el-table-header-text-color: var(--brand-deep);
}

.row-actions,
.login-tags {
  display: flex;
  align-items: center;
  gap: 5px;
}

.row-actions {
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 10px;
}

.row-actions .el-button {
  margin-left: 0;
}

.muted {
  color: var(--brand-muted);
}

.account-pagination {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
  overflow-x: auto;
}

.list-error {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
}

.account-target {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 6px 12px;
  margin-bottom: 10px;
  padding: 8px 10px;
  border-radius: 4px;
  background: var(--brand-soft);
  overflow-wrap: anywhere;
}

.dialog-description,
.form-hint {
  color: var(--brand-muted);
  font-size: var(--font-caption);
}

.dialog-fields {
  margin-top: 12px;
}

.dialog-fields:empty {
  margin-top: 0;
}

.form-hint {
  line-height: 1.4;
  margin-top: 4px;
}

@media (max-width: 600px) {
  .account-search {
    flex-basis: 100%;
  }

  .account-pagination {
    justify-content: flex-start;
  }
}
</style>
