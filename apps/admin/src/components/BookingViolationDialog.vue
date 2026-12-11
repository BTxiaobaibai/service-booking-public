<!-- PC 预约违规弹框：查看顾客计次与限制，填写原因并确认重置。 -->
<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import {
  bookingRestrictionSources,
  getAdminUserBookingViolations,
  resetAdminUserBookingViolations,
} from '../api/bookings.js';

const props = defineProps({ account: { type: Object, required: true } });
defineEmits(['closed']);

const open = ref(true);
const step = ref('view');
const details = ref(null);
const reason = ref('');
const reasonError = ref('');
const readError = ref('');
const writeError = ref('');
const resultMessage = ref('');
const loading = ref(false);
const submitting = ref(false);
const restriction = computed(() => details.value?.items[0]);
const count = computed(() => details.value?.booking_violation_count_in_window ?? 0);
const canReset = computed(() => count.value > 0 || Boolean(restriction.value));
const customerName = computed(
  () => props.account.display_name?.trim() || props.account.username || '微信用户',
);
let readRequest;
let writeRequest;

// 查询当前计次与限制，切换页面或重新读取时废弃旧结果。
async function loadDetails() {
  readRequest?.abort();
  const request = new AbortController();
  readRequest = request;
  loading.value = true;
  details.value = null;
  readError.value = '';
  try {
    const data = await getAdminUserBookingViolations(props.account.id, request.signal);
    if (!request.signal.aborted) details.value = data;
  } catch (error) {
    if (!request.signal.aborted) {
      readError.value = error.message || '无法读取预约违规，请重试。';
    }
  } finally {
    if (!request.signal.aborted) loading.value = false;
  }
}

// 检查必填原因，再进入同一弹框的确认步骤。
function reviewReset() {
  const text = reason.value.trim();
  if (!canReset.value || loading.value || submitting.value) return;
  if (!text || [...text].length > 500) {
    reasonError.value = '请输入 1 至 500 字的重置原因。';
    return;
  }
  reason.value = text;
  writeError.value = '';
  step.value = 'confirm';
}

// 退回第一个步骤时保留原因；查看和已完成时可直接关闭。
function goBack() {
  if (submitting.value) return;
  if (step.value === 'confirm') {
    step.value = 'view';
    writeError.value = '';
  } else {
    open.value = false;
  }
}

// 只提交一次用户确认的原因，成功后以重新读取的结果展示计次与限制。
async function confirmReset() {
  if (step.value !== 'confirm' || submitting.value || !canReset.value) return;
  const request = new AbortController();
  writeRequest = request;
  submitting.value = true;
  writeError.value = '';
  try {
    const data = await resetAdminUserBookingViolations(
      props.account.id,
      reason.value,
      request.signal,
    );
    if (request.signal.aborted) return;
    resultMessage.value =
      data?.released_restriction_id != null
        ? '违规计次已重置，预约限制已解除。'
        : '违规计次已重置。';
    reason.value = '';
    step.value = 'complete';
    await loadDetails();
  } catch (error) {
    if (request.signal.aborted) return;
    if (!error.statusCode || error.statusCode >= 500 || error.statusCode === 200) {
      // 响应不明时先回读最新状态，下一次写入须由管理员重新确认。
      step.value = 'view';
      writeError.value = '暂时无法确认重置结果，请先核对当前计次和限制。';
      await loadDetails();
    } else {
      writeError.value = error.message || '重置失败，请重试。';
    }
  } finally {
    if (!request.signal.aborted) submitting.value = false;
  }
}

onMounted(loadDetails);

// 关闭弹框或离开账号管理时停止前端请求等待，避免旧结果写回。
onBeforeUnmount(() => {
  readRequest?.abort();
  writeRequest?.abort();
});
</script>

<template>
  <ElDialog
    v-model="open"
    :title="step === 'confirm' ? '确认重置违规计次' : '预约违规'"
    width="min(484px, calc(100vw - 24px))"
    :show-close="!submitting"
    :close-on-press-escape="!submitting"
    :close-on-click-modal="false"
    @closed="$emit('closed')"
  >
    <div class="violation-customer">
      <strong>{{ customerName }}</strong>
      <span>顾客编号 #{{ account.id }}</span>
    </div>

    <p v-if="loading" class="violation-loading" role="status">正在读取预约违规…</p>
    <div v-else-if="readError" class="violation-error">
      <ElAlert :title="readError" type="error" :closable="false" show-icon />
      <ElButton :disabled="submitting" @click="loadDetails">重新读取</ElButton>
    </div>
    <dl v-else-if="details" class="violation-facts" aria-label="当前预约违规与限制">
      <div>
        <dt>统计窗口内的违规次数</dt>
        <dd>
          <strong>{{ count }}</strong> 次
        </dd>
      </div>
      <div>
        <dt>当前预约限制</dt>
        <dd>
          <ElTag size="small" :type="restriction ? 'warning' : 'info'">
            {{ restriction ? '限制预约中' : '无有效限制' }}
          </ElTag>
        </dd>
      </div>
      <template v-if="restriction">
        <div>
          <dt>限制到期时间</dt>
          <dd>{{ restriction.expires_at.slice(0, 16).replace('T', ' ') }}</dd>
        </div>
        <div>
          <dt>触发原因</dt>
          <dd>{{ bookingRestrictionSources[restriction.source_type] }}</dd>
        </div>
      </template>
    </dl>

    <ElAlert
      v-if="writeError"
      class="violation-notice"
      :title="writeError"
      type="error"
      :closable="false"
      show-icon
    />
    <ElAlert
      v-if="resultMessage"
      class="violation-notice"
      :title="resultMessage"
      type="success"
      :closable="false"
      show-icon
    />

    <ElForm
      v-if="step === 'view' && details && canReset"
      class="violation-form"
      label-position="top"
      @submit.prevent="reviewReset"
    >
      <ElFormItem label="重置原因" required :error="reasonError">
        <ElInput
          v-model="reason"
          type="textarea"
          :rows="3"
          :maxlength="500"
          show-word-limit
          placeholder="填写门店核实情况，仅供内部查看"
          @input="reasonError = ''"
        />
      </ElFormItem>
    </ElForm>

    <template v-if="step === 'confirm'">
      <ElAlert
        class="violation-notice"
        title="从本次操作时间重新计次"
        :description="
          restriction
            ? '当前预约限制将同时解除。历史预约和违规记录保留。'
            : '历史预约和违规记录保留。'
        "
        type="warning"
        :closable="false"
        show-icon
      />
      <div class="violation-review-reason">
        <span>重置原因</span>
        <p>{{ reason }}</p>
      </div>
    </template>

    <template #footer>
      <ElButton :disabled="submitting" @click="goBack">
        {{ step === 'confirm' ? '返回修改' : step === 'complete' ? '完成' : '关闭' }}
      </ElButton>
      <ElButton v-if="step === 'view' && details && canReset" type="primary" @click="reviewReset">
        继续重置
      </ElButton>
      <ElButton v-if="step === 'confirm'" type="danger" :loading="submitting" @click="confirmReset">
        确认重置
      </ElButton>
    </template>
  </ElDialog>
</template>

<style scoped lang="scss">
.violation-customer {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 10px;
  padding: 10px 12px;
  border-radius: 4px;
  background: var(--brand-soft);
}

.violation-customer strong {
  color: var(--brand-deep);
  overflow-wrap: anywhere;
}

.violation-customer span,
.violation-facts dt,
.violation-review-reason span,
.violation-loading {
  color: var(--brand-muted);
  font-size: var(--font-caption);
}

.violation-facts {
  margin-top: 8px;
}

.violation-facts > div,
.violation-review-reason {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 4px 12px;
}

.violation-facts > div {
  min-height: 36px;
  padding: 8px 0;
  border-bottom: 1px solid var(--brand-line);
}

.violation-facts dd {
  font-variant-numeric: tabular-nums;
}

.violation-facts dd strong {
  color: var(--brand-deep);
  font-size: var(--font-emphasis);
}

.violation-form,
.violation-notice,
.violation-review-reason,
.violation-error,
.violation-loading {
  margin-top: 12px;
}

.violation-form :deep(.el-form-item) {
  margin-bottom: 6px;
}

.violation-review-reason p {
  min-width: 0;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.violation-error {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
}
</style>
