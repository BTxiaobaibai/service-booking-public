<!-- 后台工作台：查看今日预约与接单状态，设置暂停并逐条撤销。 -->
<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { RouterLink } from 'vue-router';
import { ElMessage } from 'element-plus';
import { createBookingClosure, getAdminWorkbench, revokeBookingClosure } from '../api/bookings.js';
import { bookingTimeRange } from '../utils/booking-display.js';

const stateLabels = {
  open: '正常接单',
  paused: '暂停接单',
  outside_business_hours: '非营业时段',
};
const stateTypes = { open: 'success', paused: 'warning', outside_business_hours: 'info' };
const counts = [
  { key: 'confirmed_count', label: '已预约' },
  { key: 'in_service_count', label: '服务中' },
  { key: 'completed_count', label: '已完成' },
  { key: 'cancelled_count', label: '已取消' },
];
const modes = [
  { value: 15, label: '15 分钟' },
  { value: 30, label: '30 分钟' },
  { value: 60, label: '60 分钟' },
  { value: 'today', label: '今日停止接单' },
  { value: 'custom', label: '自定义时段' },
];
const overview = ref(null);
const loading = ref(false);
const loadError = ref('');
const now = ref(Date.now());
const dialogVisible = ref(false);
const selected = ref(null);
const mode = ref(30);
const customStart = ref('');
const customEnd = ref('');
const actionError = ref('');
const submitting = ref(false);
let readRequest;
let writeRequest;
let refreshTimer;
let attempt;

const rows = computed(() =>
  (overview.value?.booking_closures ?? []).filter(
    (row) => !row.revoked_at && Date.parse(row.end_at) > now.value,
  ),
);
const stateNote = computed(() => {
  const state = overview.value?.online_booking_state;
  if (!state || loading.value || loadError.value) return '';
  if (state === 'paused') {
    const end = activePauseEnd(rows.value);
    return end ? '预计 ' + localMinute(end).replace('T', ' ') + ' 暂停结束' : '当前线上接单暂停';
  }
  const next = rows.value.find((row) => Date.parse(row.start_at) > now.value);
  return next
    ? '下一次暂停 ' + next.start_at.slice(0, 16).replace('T', ' ') + ' 开始'
    : '暂无计划暂停';
});
const draft = computed(() => buildDraft());
const preview = computed(() => {
  if (!draft.value) return '';
  if (mode.value === 'custom') return closureRange(draft.value);
  const startAt = localMinute(now.value);
  const endAt =
    mode.value === 'today'
      ? new Date(Date.parse(startAt.slice(0, 10) + 'T00:00:00Z') + 86_400_000)
          .toISOString()
          .slice(0, 16)
      : localMinute(now.value + mode.value * 60_000);
  return closureRange({ start_at: startAt, end_at: endAt });
});
const revokeNote = computed(() => {
  if (
    overview.value?.online_booking_state === 'paused' &&
    activePauseEnd(rows.value.filter((row) => row.id !== selected.value?.id))
  ) {
    return '还有其他暂停正在生效。撤销这条后，线上接单仍处于暂停。';
  }
  return '撤销后按剩余暂停和门店营业时间更新接单状态。';
});

// 预计时间与自定义输入沿用小程序的门店北京时间。
function localMinute(timestamp) {
  return new Date(timestamp + 8 * 60 * 60 * 1000).toISOString().slice(0, 16);
}

// 展示接口给出的门店日期，跨日时把结束日期一并写出。
function closureRange(row) {
  return row.start_at.slice(0, 10) + ' ' + bookingTimeRange(row);
}

// 固定时长由实际区间计算，列表中无须猜测创建方式。
function closureLabel(row) {
  if (row.closure_mode === 'today') return '今日停止接单';
  if (row.closure_mode === 'custom') return '自定义时段';
  return (
    '暂停 ' + Math.round((Date.parse(row.end_at) - Date.parse(row.start_at)) / 60_000) + ' 分钟'
  );
}

// 接单状态由服务端给出；预计结束合并连续或重叠的暂停区间。
function activePauseEnd(records) {
  let end = now.value;
  for (const row of records) {
    if (Date.parse(row.start_at) > end) break;
    end = Math.max(end, Date.parse(row.end_at));
  }
  return end > now.value ? end : null;
}

// 表单只为当前模式填入需要的接口字段，确认前复核区间。
function buildDraft() {
  if (mode.value === 'today') return { closure_mode: 'today' };
  if (mode.value !== 'custom') return { closure_mode: 'duration', duration_minutes: mode.value };
  if (!customStart.value || !customEnd.value) return null;
  const start_at = customStart.value + ':00+08:00';
  const end_at = customEnd.value + ':00+08:00';
  if (!(Date.parse(start_at) >= now.value && Date.parse(end_at) > Date.parse(start_at)))
    return null;
  return { closure_mode: 'custom', start_at, end_at };
}

// 读取时清掉旧请求和定时刷新，只认这次工作台返回的状态。
async function loadWorkbench() {
  window.clearTimeout(refreshTimer);
  readRequest?.abort();
  const request = new AbortController();
  readRequest = request;
  loading.value = true;
  loadError.value = '';
  try {
    const data = await getAdminWorkbench(request.signal);
    if (request.signal.aborted) return false;
    now.value = Date.now();
    overview.value = data;
    return true;
  } catch (error) {
    if (!request.signal.aborted)
      loadError.value = error.message || '暂时无法读取接单状态，请重试。';
    return false;
  } finally {
    if (!request.signal.aborted) {
      loading.value = false;
      if (!loadError.value) scheduleRefresh();
    }
  }
}

// 到下一条暂停的起止边界回读，过期时不会留着旧的接单提示。
function scheduleRefresh() {
  window.clearTimeout(refreshTimer);
  const boundaries = rows.value
    .flatMap((row) => [Date.parse(row.start_at), Date.parse(row.end_at)])
    .filter((time) => time > now.value);
  if (!boundaries.length) return;
  const delay = Math.min(Math.min(...boundaries) - Date.now() + 100, 2_147_483_647);
  refreshTimer = window.setTimeout(refreshOnFocus, Math.max(0, delay));
}

// 返回后台窗口时回读；保存后的回读已经覆盖提交中的状态变化。
function refreshOnFocus() {
  if (loading.value || submitting.value) return;
  void loadWorkbench();
}

// 固定时长默认 30 分钟，自定义初值给运营留出修改时间。
function openClosure(row = null) {
  if (dialogVisible.value || loading.value || submitting.value || loadError.value) return;
  now.value = Date.now();
  selected.value = row;
  mode.value = 30;
  customStart.value = localMinute(now.value + 60 * 60_000);
  customEnd.value = localMinute(now.value + 90 * 60_000);
  actionError.value = '';
  dialogVisible.value = true;
}

// 修改草稿时清除旧错误并更新预计起止，不改变原请求的重试编号。
function editClosure() {
  now.value = Date.now();
  actionError.value = '';
}

// 同一表单内容的网络重试使用原 UUID，改动内容后生成新编号。
function requestIdFor(payload) {
  const key = JSON.stringify(payload);
  if (attempt?.key !== key) {
    const crypto = globalThis.crypto;
    let id;
    if (typeof crypto.randomUUID === 'function') {
      id = crypto.randomUUID();
    } else {
      const bytes = crypto.getRandomValues(new Uint8Array(16));
      bytes[6] = (bytes[6] & 15) | 64;
      bytes[8] = (bytes[8] & 63) | 128;
      const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
      id = [
        hex.slice(0, 8),
        hex.slice(8, 12),
        hex.slice(12, 16),
        hex.slice(16, 20),
        hex.slice(20),
      ].join('-');
    }
    attempt = { key, id };
  }
  return attempt.id;
}

// 写入后重新读取完整接单状态，撤销一条不直接将工作台状态改成正常。
async function submitClosure() {
  if (!dialogVisible.value || submitting.value) return;
  now.value = Date.now();
  const row = selected.value;
  const payload = draft.value;
  if (!row && !payload) return;
  actionError.value = '';
  submitting.value = true;
  const request = new AbortController();
  writeRequest = request;
  try {
    let result;
    if (row) {
      result = await revokeBookingClosure(row.id, request.signal);
    } else {
      result = await createBookingClosure(
        { ...payload, request_id: requestIdFor(payload) },
        request.signal,
      );
    }
    if (request.signal.aborted) return;
    if (!row) attempt = undefined;
    dialogVisible.value = false;
    const fresh = await loadWorkbench();
    if (request.signal.aborted) return;
    if (!fresh) {
      ElMessage.warning('操作已完成，接单状态待刷新');
    } else if (!row) {
      ElMessage.success(Date.parse(result.start_at) > now.value ? '已添加计划暂停' : '暂停已设置');
    } else if (!result.revoked_at) {
      ElMessage.info('该暂停已结束');
    } else if (overview.value.online_booking_state === 'paused') {
      ElMessage.success('已撤销这条暂停，当前仍暂停接单');
    } else {
      ElMessage.success('暂停已撤销');
    }
  } catch (error) {
    if (request.signal.aborted) return;
    if (row && error.code === 500027) {
      dialogVisible.value = false;
      ElMessage.warning(error.message);
      await loadWorkbench();
    } else {
      if (error.code === 500029) attempt = undefined;
      actionError.value = error.message || '暂时无法更新接单状态，请重试。';
    }
  } finally {
    if (!request.signal.aborted) {
      writeRequest = undefined;
      submitting.value = false;
    }
  }
}

// 页面进入与浏览器回到前台时使用同一工作台查询。
onMounted(() => {
  void loadWorkbench();
  window.addEventListener('focus', refreshOnFocus);
});

// 离开页签后终止等待与定时刷新；重新进入按服务端状态显示。
onBeforeUnmount(() => {
  window.removeEventListener('focus', refreshOnFocus);
  window.clearTimeout(refreshTimer);
  readRequest?.abort();
  writeRequest?.abort();
});
</script>

<template>
  <section class="workbench" aria-labelledby="workbench-heading">
    <div class="workbench-heading">
      <h1 id="workbench-heading" class="page-heading">工作台</h1>
      <div class="workbench-tools">
        <span v-if="overview">{{ overview.date }}</span>
        <ElButton :disabled="loading || submitting" @click="loadWorkbench">刷新</ElButton>
      </div>
    </div>
    <section class="workbench-status" aria-labelledby="online-booking-heading">
      <div class="workbench-status-row">
        <div class="workbench-status-label">
          <h2 id="online-booking-heading">线上接单</h2>
          <ElTag
            v-if="overview && !loading && !loadError"
            :type="stateTypes[overview.online_booking_state]"
            disable-transitions
          >
            {{ stateLabels[overview.online_booking_state] }}
          </ElTag>
          <ElTag v-else type="info" disable-transitions>{{
            loading ? '正在读取' : '状态待刷新'
          }}</ElTag>
        </div>
        <ElButton
          type="primary"
          :disabled="!overview || !!loadError || loading || submitting"
          @click="openClosure()"
        >
          接单管理
        </ElButton>
      </div>
      <p v-if="stateNote" class="workbench-note">{{ stateNote }}</p>
    </section>

    <ElAlert
      v-if="loadError"
      class="workbench-section"
      :title="loadError"
      type="error"
      :closable="false"
      show-icon
    />

    <template v-if="overview">
      <section class="workbench-section" aria-labelledby="workbench-counts-heading">
        <h2 id="workbench-counts-heading">今日预约</h2>
        <dl class="workbench-counts">
          <div v-for="item in counts" :key="item.key">
            <dt>{{ item.label }}</dt>
            <dd>{{ overview[item.key] }}</dd>
          </div>
        </dl>
      </section>
      <section class="workbench-section" aria-labelledby="workbench-closures-heading">
        <div class="workbench-status-row">
          <h2 id="workbench-closures-heading">暂停记录</h2>
          <span class="workbench-note">{{ rows.length }} 条有效记录</span>
        </div>
        <ElTable
          class="workbench-table"
          :data="rows"
          row-key="id"
          empty-text="暂无生效中或待生效的暂停记录"
          aria-label="当前和待生效的暂停记录"
        >
          <ElTableColumn label="暂停方式" min-width="126">
            <template #default="{ row }">{{ closureLabel(row) }}</template>
          </ElTableColumn>
          <ElTableColumn label="生效时段" min-width="200">
            <template #default="{ row }">{{ closureRange(row) }}</template>
          </ElTableColumn>
          <ElTableColumn label="状态" min-width="88">
            <template #default="{ row }">
              <ElTag
                size="small"
                :type="Date.parse(row.start_at) <= now ? 'warning' : 'info'"
                disable-transitions
              >
                {{ Date.parse(row.start_at) <= now ? '生效中' : '待生效' }}
              </ElTag>
            </template>
          </ElTableColumn>
          <ElTableColumn label="操作" width="80" align="right">
            <template #default="{ row }">
              <ElButton
                link
                type="primary"
                :disabled="loading || !!loadError || submitting"
                @click="openClosure(row)"
              >
                撤销
              </ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
      </section>
    </template>

    <RouterLink class="workbench-security" :to="{ name: 'change-password' }">修改密码</RouterLink>

    <ElDialog
      v-model="dialogVisible"
      :title="selected ? '撤销这条暂停？' : '暂停线上接单'"
      width="min(500px, calc(100vw - 28px))"
      align-center
      destroy-on-close
      :close-on-click-modal="!submitting"
      :close-on-press-escape="!submitting"
      :show-close="!submitting"
    >
      <ElForm label-position="top" @submit.prevent="submitClosure">
        <template v-if="selected">
          <div class="closure-summary">
            <span>{{ closureLabel(selected) }}</span>
            <strong>{{ closureRange(selected) }}</strong>
          </div>
          <ElAlert
            class="closure-effect"
            :title="revokeNote"
            type="warning"
            :closable="false"
            show-icon
          />
        </template>
        <template v-else>
          <ElFormItem label="暂停方式">
            <ElRadioGroup
              v-model="mode"
              class="closure-options"
              :disabled="submitting"
              @change="editClosure"
            >
              <ElRadio v-for="item in modes" :key="item.value" :value="item.value" border>
                {{ item.label }}
              </ElRadio>
            </ElRadioGroup>
          </ElFormItem>
          <div v-if="mode === 'custom'" class="closure-fields">
            <ElFormItem label="开始时间">
              <ElDatePicker
                v-model="customStart"
                type="datetime"
                format="YYYY-MM-DD HH:mm"
                value-format="YYYY-MM-DDTHH:mm"
                aria-label="开始时间"
                :disabled="submitting"
                @change="editClosure"
              />
            </ElFormItem>
            <ElFormItem label="结束时间">
              <ElDatePicker
                v-model="customEnd"
                type="datetime"
                format="YYYY-MM-DD HH:mm"
                value-format="YYYY-MM-DDTHH:mm"
                aria-label="结束时间"
                :disabled="submitting"
                @change="editClosure"
              />
            </ElFormItem>
          </div>
          <div v-if="preview" class="closure-summary">
            <span>{{ mode === 'custom' ? '生效时段' : '预计生效时段' }}</span>
            <strong>{{ preview }}</strong>
          </div>
          <p v-else class="closure-error" role="alert">
            开始时间须为当前时间或之后，结束时间须晚于开始时间。
          </p>
          <ElAlert
            class="closure-effect"
            title="与暂停时段重叠的新预约和改约将被拦截。已有预约照常处理。"
            type="warning"
            :closable="false"
            show-icon
          />
        </template>
        <ElAlert
          v-if="actionError"
          class="closure-error"
          :title="actionError"
          type="error"
          :closable="false"
          show-icon
        />
        <div class="closure-actions">
          <ElButton :disabled="submitting" @click="dialogVisible = false">返回</ElButton>
          <ElButton
            type="primary"
            native-type="submit"
            :loading="submitting"
            :disabled="!selected && !draft"
          >
            {{ selected ? '确认撤销' : '确认暂停' }}
          </ElButton>
        </div>
      </ElForm>
    </ElDialog>
  </section>
</template>

<style scoped lang="scss">
.workbench-heading,
.workbench-tools,
.workbench-status-row,
.workbench-status-label,
.workbench-counts,
.closure-fields,
.closure-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-small);
}
.workbench-heading,
.workbench-status-row {
  justify-content: space-between;
}
.workbench-heading {
  margin-bottom: var(--space-medium);
}
.workbench-heading h1 {
  margin: 0;
}
.workbench-tools,
.workbench-note,
.closure-summary span {
  color: var(--brand-muted);
  font-size: var(--font-caption);
}
.workbench-status {
  padding: var(--space-small) var(--space-medium);
  border: 1px solid var(--brand-line);
  border-radius: 6px;
  background: var(--brand-card);
}
.workbench h2 {
  margin: 0;
  color: var(--brand-deep);
  font-size: var(--font-emphasis);
}
.workbench-status .workbench-note {
  margin: 4px 0;
}
.workbench-section {
  margin: var(--space-medium) 0 0;
}
.workbench-counts {
  margin: 4px 0 0;
  padding: var(--space-small) 0;
  border-bottom: 1px solid var(--brand-line);
}
.workbench-counts div {
  display: flex;
  flex: 1;
  flex-direction: column-reverse;
}
.workbench-counts dt {
  color: var(--brand-muted);
  font-size: var(--font-caption);
}
.workbench-counts dd {
  margin: 0;
  color: var(--brand-deep);
  font-size: var(--font-section);
  font-weight: 600;
}
.workbench-table {
  margin-top: var(--space-small);
  --el-table-header-bg-color: var(--brand-soft);
  --el-table-tr-bg-color: var(--brand-card);
  --el-table-border-color: var(--brand-line);
  --el-table-bg-color: var(--brand-card);
}
.workbench-security {
  display: inline-block;
  margin-top: var(--space-medium);
  color: var(--brand-primary);
  font-size: var(--font-caption);
}
.closure-options {
  gap: 6px;
}
.closure-options .el-radio {
  margin: 0;
}
.closure-fields > .el-form-item {
  flex: 1 1 180px;
  min-width: 0;
}
.closure-fields :deep(.el-date-editor) {
  width: 100%;
}
.closure-summary {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: var(--space-small) var(--space-medium);
  border-radius: 5px;
  background: var(--brand-soft);
}
.closure-effect {
  margin-top: var(--space-small);
  --el-color-warning: #77501d;
  --el-color-warning-light-9: #f7eedc;
}
.closure-error {
  margin: var(--space-small) 0 0;
  color: var(--el-color-danger);
}
.closure-actions {
  justify-content: flex-end;
  margin-top: var(--space-medium);
}
.closure-actions .el-button + .el-button {
  margin-left: 0;
}
</style>
