<!-- PC 操作日志：按北京时间、事件类型和结果查询已有安全日志摘要。 -->
<script setup>
import { onMounted, reactive, ref } from 'vue';
import { listAuditLogs } from '../api/audit.js';
import { useAdminPage } from '../utils/use-admin-page.js';

// 进入或重置时取北京时间今天，并收起日常登录和退出成功记录。
function defaultFilters() {
  const date = new Date(Date.now() + 8 * 60 * 60 * 1000).toISOString().slice(0, 10);
  return { date, category: '', result: '', include_session_successes: false };
}

const draft = reactive(defaultFilters());
const filters = ref({ ...draft });
const page = ref(1);
const pageSize = ref(10);
const { rows, total, loading, error, load } = useAdminPage();
const categories = [
  { value: '', label: '全部' },
  { value: 'login', label: '登录' },
  { value: 'account', label: '账号与权限' },
  { value: 'booking', label: '预约与接单' },
];
const outcomes = [
  { value: '', label: '全部' },
  { value: 'success', label: '成功' },
  { value: 'denied', label: '未通过' },
  { value: 'throttled', label: '已限流' },
];
const outcomeTypes = { success: 'success', denied: 'danger', throttled: 'warning' };
const actions = {
  login: '后台登录',
  logout: '退出后台',
  wechat_login: '微信登录',
  wechat_logout: '退出微信登录',
  token_check: '检查登录凭证',
  create_user: '新增账号',
  update_access: '更新账号权限或状态',
  change_password: '修改密码',
  reset_password: '重置密码',
  reset_password_verify: '校验重置密码权限',
  recover_admin: '恢复管理员密码',
  initialize_admin: '初始化管理员',
  account_closure: '注销账号',
  booking_checked_in: '到店签到',
  booking_completed: '完成服务',
  booking_store_cancelled: '门店取消预约',
  booking_customer_notified: '记录顾客已通知',
  booking_no_show_marked: '标记爽约',
  booking_no_show_corrected: '更正爽约',
  booking_restriction_released: '提前解除预约限制',
  booking_violations_reset: '重置预约违规计次',
  booking_closure_created: '暂停接单',
  booking_closure_revoked: '撤销接单暂停',
  booking_customer_cancelled: '顾客取消预约',
  booking_rescheduled: '顾客改约',
};

// 日志原始记录中的预约类目标通常是顾客编号，暂停动作例外。
function targetLabel(row) {
  if (row.target_id === null) return '—';
  if (row.action.startsWith('booking_closure_')) return '暂停记录 #' + row.target_id;
  return (row.category === 'booking' ? '顾客 #' : '账号 #') + row.target_id;
}

// 翻页使用已应用条件，不使用尚未提交的表单草稿。
function loadLogs() {
  return load((signal) =>
    listAuditLogs(
      { ...filters.value, offset: (page.value - 1) * pageSize.value, limit: pageSize.value },
      signal,
    ),
  );
}

// 查询或重置从第一页开始并保留当前每页条数设置。
function searchLogs(reset = false) {
  if (reset) Object.assign(draft, defaultFilters());
  filters.value = { ...draft };
  page.value = 1;
  void loadLogs();
}

// 移动到选择的页，忽略组件发出的重复值。
function changePage(value) {
  if (page.value === value) return;
  page.value = value;
  void loadLogs();
}

// 每页条数改变后重新计算偏移，从第一页加载。
function changePageSize(value) {
  if (pageSize.value === value) return;
  pageSize.value = value;
  page.value = 1;
  void loadLogs();
}

onMounted(loadLogs);
</script>

<template>
  <section aria-labelledby="audit-heading">
    <h1 id="audit-heading" class="page-heading">操作日志</h1>
    <ElForm class="audit-filters" label-position="top" @submit.prevent="searchLogs()">
      <ElFormItem label="日期">
        <ElDatePicker
          v-model="draft.date"
          type="date"
          value-format="YYYY-MM-DD"
          placeholder="近 7 天"
        />
      </ElFormItem>
      <ElFormItem label="事件类型">
        <ElSelect v-model="draft.category" class="audit-select">
          <ElOption v-for="option in categories" :key="option.value" v-bind="option" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="结果">
        <ElSelect v-model="draft.result" class="audit-select">
          <ElOption v-for="option in outcomes" :key="option.value" v-bind="option" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="显示登录和退出成功记录">
        <ElSwitch v-model="draft.include_session_successes" />
      </ElFormItem>
      <div class="query-buttons">
        <ElButton type="primary" native-type="submit">查询</ElButton>
        <ElButton @click="searchLogs(true)">重置</ElButton>
      </div>
    </ElForm>
    <ElAlert v-if="error" :title="error" type="error" :closable="false">
      <ElButton link type="primary" @click="loadLogs">重试</ElButton>
    </ElAlert>
    <ElTable v-else v-loading="loading" :data="rows" empty-text="近 7 天没有匹配的操作记录">
      <ElTableColumn label="时间（北京时间）" min-width="172">
        <template #default="{ row }">{{ row.occurred_at.slice(0, 19).replace('T', ' ') }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作" min-width="164">
        <template #default="{ row }">{{ actions[row.action] || row.action }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作人" min-width="100">
        <template #default="{ row }">{{
          row.actor_user_id === null ? '—' : '#' + row.actor_user_id
        }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作对象" min-width="128">
        <template #default="{ row }">{{ targetLabel(row) }}</template>
      </ElTableColumn>
      <ElTableColumn label="结果" width="104">
        <template #default="{ row }">
          <ElTag :type="outcomeTypes[row.result]" effect="light">
            {{ outcomes.find((option) => option.value === row.result)?.label }}
          </ElTag>
        </template>
      </ElTableColumn>
    </ElTable>
    <div v-if="!error" class="audit-pagination">
      <ElPagination
        aria-label="操作日志分页"
        size="small"
        background
        layout="total, sizes, prev, pager, next"
        :current-page="page"
        :page-size="pageSize"
        :page-sizes="[5, 10, 20]"
        :total="total"
        :disabled="loading"
        @update:current-page="changePage"
        @update:page-size="changePageSize"
      />
    </div>
  </section>
</template>

<style scoped lang="scss">
.audit-filters,
.query-buttons,
.audit-pagination {
  display: flex;
}
.audit-filters {
  flex-wrap: wrap;
  align-items: end;
  gap: 10px;
  margin-bottom: 16px;
}
.el-form-item {
  margin-bottom: 0;
}
.audit-select {
  width: 142px;
}
.audit-pagination {
  justify-content: flex-end;
  margin-top: 12px;
  overflow-x: auto;
}
</style>
