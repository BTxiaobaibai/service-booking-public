<!-- 后台预约详情：查看本单资料与操作记录，处理签到、完成服务、取消告知及标记和更正爽约。 -->
<script setup>
import { ElMessage } from 'element-plus';
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { RouterLink, useRoute } from 'vue-router';
import {
  checkInAdminBooking,
  completeAdminBooking,
  correctAdminBookingNoShow,
  getAdminBooking,
  markAdminBookingNoShow,
  saveAdminBookingCancellation,
} from '../api/bookings.js';
import BookingCancellationFields from '../components/BookingCancellationFields.vue';
import { bookingArchiveLocation } from '../utils/customer-archive-route.js';
import { useAdminSession } from '#admin-session';
import {
  bookingPendingLabel,
  bookingStatusLabels,
  bookingStatusTypes,
  bookingTimeRange,
} from '../utils/booking-display.js';

const actionLabels = {
  checkIn: '到店签到',
  complete: '完成服务',
  supplement: '补记完成',
  cancel: '取消预约',
  notify: '标记为已通知？',
  markNoShow: '确认标记爽约？',
  correctNoShow: '更正爽约',
};
const confirmLabels = {
  checkIn: '确认到店签到',
  complete: '确认完成服务',
  supplement: '确认补记完成',
  cancel: '确认取消',
  notify: '确认已通知',
  markNoShow: '确认标记爽约',
  correctNoShow: '确认更正',
};
const successMessages = {
  checkIn: '签到成功',
  complete: '服务已完成',
  supplement: '已补记完成',
  cancel: '预约已取消',
  notify: '已记录通知结果',
  markNoShow: '已标记爽约',
  correctNoShow: '爽约已更正',
};
const historyLabels = {
  submitted: '提交预约',
  checked_in: '到店签到',
  completed: '完成服务',
  rescheduled: '顾客改约',
  store_cancelled: '门店取消',
  customer_cancelled: '顾客取消',
  customer_notified: '已告知顾客',
  no_show_marked: '标记爽约',
  no_show_corrected: '更正爽约',
};

const route = useRoute();
const session = useAdminSession();
const archiveLocation = computed(() => {
  if (!session.canAccess(['admin'])) return null;
  return bookingArchiveLocation(route.query);
});
const booking = ref(null);
const loading = ref(false);
const message = ref('');
const notFound = ref(false);
const phoneVisible = ref(false);
const now = ref(Date.now());
const dialogVisible = ref(false);
const action = ref('');
const checkInCode = ref('');
const completionNote = ref('');
const cancellationReason = ref('');
const notificationStatus = ref('');
const correctedStatus = ref('');
const correctionReason = ref('');
const dialogError = ref('');
const submitting = ref(false);
const cooldownUntil = ref(0);
let readRequest;
let actionRequest;
let clock;

const startReached = computed(() => now.value >= Date.parse(booking.value?.start_at));
const endReached = computed(() => now.value >= Date.parse(booking.value?.end_at));
const canCancel = computed(() => booking.value?.status === 'confirmed' && !startReached.value);
const canMarkNoShow = computed(
  () => booking.value?.status === 'confirmed' && endReached.value && booking.value.user_id !== null,
);
const canCorrectNoShow = computed(
  () => booking.value?.status === 'no_show' && booking.value.user_id !== null,
);
const validCorrection = computed(
  () =>
    ['completed', 'cancelled'].includes(correctedStatus.value) &&
    Boolean(correctionReason.value.trim()),
);
const dangerAction = computed(() => ['cancel', 'markNoShow'].includes(action.value));
const canMarkNotified = computed(
  () =>
    booking.value?.status === 'cancelled' &&
    booking.value.customer_notification_status === 'pending',
);
const notificationLabel = computed(() => {
  if (canMarkNotified.value) return '待告知';
  if (
    booking.value?.status === 'cancelled' &&
    booking.value.customer_notification_status === 'notified'
  )
    return '已通知';
  return '';
});
const validCancellation = computed(
  () =>
    Boolean(cancellationReason.value.trim()) &&
    ['pending', 'notified'].includes(notificationStatus.value),
);
const cooldownSeconds = computed(() =>
  Math.max(0, Math.ceil((cooldownUntil.value - now.value) / 1000)),
);
const pendingLabel = computed(() =>
  booking.value ? bookingPendingLabel(booking.value, now.value) : '',
);
const maskedPhone = computed(() => {
  const phone = booking.value?.booking_phone_snapshot;
  if (!phone) return '—';
  if (!/^\d{11}$/.test(phone)) return '号码已隐藏';
  return phone.slice(0, 3) + '****' + phone.slice(-4);
});

// 切换预约编号或重新查询时，清除旧详情并中止在途读取。
async function loadBooking() {
  readRequest?.abort();
  const id = Number(route.params.bookingId);
  booking.value = null;
  phoneVisible.value = false;
  message.value = '';
  notFound.value = !Number.isSafeInteger(id) || id <= 0;
  if (notFound.value) {
    loading.value = false;
    return;
  }

  const currentRequest = new AbortController();
  readRequest = currentRequest;
  loading.value = true;
  try {
    const result = await getAdminBooking(id, currentRequest.signal);
    if (currentRequest.signal.aborted) return;
    now.value = Date.now();
    booking.value = result;
  } catch (error) {
    if (currentRequest.signal.aborted) return;
    notFound.value = error.statusCode === 404;
    message.value = error.message || '暂时无法读取预约详情，请重试。';
  } finally {
    if (!currentRequest.signal.aborted) loading.value = false;
  }
}

// 复制本单快照号码，浏览器限制剪贴板时保留可选中的号码供手动复制。
async function copyBookingPhone() {
  const phone = booking.value?.booking_phone_snapshot;
  if (!phone) return;
  try {
    await navigator.clipboard.writeText(phone);
    ElMessage.success('号码已复制');
  } catch {
    ElMessage.info('请选中号码后手动复制');
  }
}

// 打开本次操作弹框，清除上一次输入与报错。
function openAction(nextAction) {
  if (submitting.value) return;
  now.value = Date.now();
  if (nextAction === 'cancel' && !canCancel.value) return;
  if (nextAction === 'markNoShow' && !canMarkNoShow.value) return;
  if (nextAction === 'correctNoShow' && !canCorrectNoShow.value) return;
  action.value = nextAction;
  checkInCode.value = '';
  completionNote.value = '';
  cancellationReason.value = '';
  notificationStatus.value = '';
  correctedStatus.value = '';
  correctionReason.value = '';
  dialogError.value = '';
  dialogVisible.value = true;
}

// 按接口类型提交本单操作，成功后使用返回详情更新同一页面。
async function submitAction() {
  if (submitting.value || !dialogVisible.value || !booking.value) return;
  const currentAction = action.value;
  const id = booking.value.id;
  const note = completionNote.value.trim();
  dialogError.value = '';
  if (currentAction === 'checkIn') {
    if (cooldownSeconds.value > 0) return;
    if (!/^\d{6}$/.test(checkInCode.value)) {
      dialogError.value = '请输入六位数字签到码。';
      return;
    }
  }
  if (currentAction === 'supplement' && !note) {
    dialogError.value = '请填写完成备注。';
    return;
  }
  if (currentAction === 'cancel') {
    if (!validCancellation.value) return;
    now.value = Date.now();
    if (!canCancel.value) {
      ElMessage.warning('这笔预约已到开始时间，无法在线取消。');
      dialogVisible.value = false;
      void loadBooking();
      return;
    }
  }
  if (currentAction === 'notify' && !canMarkNotified.value) return;
  if (currentAction === 'markNoShow') {
    now.value = Date.now();
    if (!canMarkNoShow.value) {
      ElMessage.warning('当前预约无法标记爽约，正在刷新详情。');
      dialogVisible.value = false;
      void loadBooking();
      return;
    }
  }
  if (currentAction === 'correctNoShow' && (!canCorrectNoShow.value || !validCorrection.value))
    return;

  const currentRequest = new AbortController();
  actionRequest = currentRequest;
  submitting.value = true;
  try {
    let result;
    if (currentAction === 'checkIn') {
      result = await checkInAdminBooking(id, checkInCode.value, currentRequest.signal);
    } else if (currentAction === 'cancel' || currentAction === 'notify') {
      const payload = { customer_notification_status: 'notified' };
      if (currentAction === 'cancel') {
        payload.customer_notification_status = notificationStatus.value;
        payload.cancellation_reason = cancellationReason.value.trim();
      }
      result = await saveAdminBookingCancellation(id, payload, currentRequest.signal);
    } else if (currentAction === 'markNoShow') {
      result = await markAdminBookingNoShow(id, currentRequest.signal);
    } else if (currentAction === 'correctNoShow') {
      result = await correctAdminBookingNoShow(
        id,
        correctedStatus.value,
        correctionReason.value.trim(),
        currentRequest.signal,
      );
    } else {
      result = await completeAdminBooking(
        id,
        currentAction === 'supplement' ? note : '',
        currentRequest.signal,
      );
    }
    if (currentRequest.signal.aborted) return;
    now.value = Date.now();
    booking.value = result;
    dialogVisible.value = false;
    ElMessage.success(successMessages[currentAction]);
  } catch (error) {
    if (currentRequest.signal.aborted) return;
    if (error.statusCode === 409 || error.statusCode === 404) {
      ElMessage.warning(error.message);
      dialogVisible.value = false;
      void loadBooking();
      return;
    }
    if (currentAction === 'checkIn' && error.code === 500018) {
      now.value = Date.now();
      cooldownUntil.value = now.value + (error.retryAfter || 60) * 1000;
      return;
    }
    dialogError.value = error.message || '操作未获确认，请重试或返回查看详情。';
  } finally {
    if (!currentRequest.signal.aborted) {
      actionRequest = undefined;
      submitting.value = false;
    }
  }
}

// 用完成备注区分普通完成和补记，旧历史仍可按事件显示。
function historyLabel(event) {
  if (event.event_type === 'completed' && booking.value.completion_note) return '补记完成';
  return historyLabels[event.event_type] || '预约状态更新';
}

// 重新登录后，签到码需重新输入；其他操作的草稿继续保留。
watch(
  () => session.reauthRequired,
  (required) => {
    if (required) checkInCode.value = '';
  },
);

// 页签切换到另一笔预约时，只保留新预约的界面和请求。
watch(
  () => route.params.bookingId,
  () => {
    actionRequest?.abort();
    actionRequest = undefined;
    submitting.value = false;
    dialogVisible.value = false;
    cooldownUntil.value = 0;
    void loadBooking();
  },
  { immediate: true },
);

// 停留在详情时及时切换可用操作，离开后清理计时器与请求。
onMounted(() => {
  clock = window.setInterval(() => {
    now.value = Date.now();
  }, 1000);
});
onBeforeUnmount(() => {
  window.clearInterval(clock);
  readRequest?.abort();
  actionRequest?.abort();
});
</script>

<template>
  <section aria-labelledby="booking-detail-heading">
    <header class="booking-detail-heading">
      <h1 id="booking-detail-heading" class="page-heading">预约详情</h1>
      <RouterLink
        v-slot="{ href, navigate }"
        :to="archiveLocation || { name: 'booking-list' }"
        custom
      >
        <ElButton tag="a" :href="href" @click="navigate">
          {{ archiveLocation ? '返回顾客档案' : '返回列表' }}
        </ElButton>
      </RouterLink>
    </header>
    <div
      v-if="loading"
      v-loading="loading"
      class="detail-loading"
      element-loading-text="正在加载预约详情…"
      role="status"
      aria-label="正在加载预约详情"
    />
    <ElEmpty v-else-if="notFound" description="暂无这笔预约。" :image-size="64" />
    <ElAlert v-else-if="message" :title="message" type="error" :closable="false" show-icon>
      <ElButton size="small" @click="loadBooking">重试</ElButton>
    </ElAlert>
    <template v-else-if="booking">
      <div class="detail-summary">
        <div class="detail-summary-main">
          <p>预约 #{{ booking.id }}</p>
          <div class="detail-summary-title">
            <h2>{{ booking.service_name_snapshot }}</h2>
            <ElTag :type="bookingStatusTypes[booking.status]" effect="light" disable-transitions>
              {{ bookingStatusLabels[booking.status] }}
            </ElTag>
          </div>
        </div>
        <div
          v-if="booking.status === 'confirmed' || booking.status === 'in_service'"
          class="detail-actions"
        >
          <div v-if="booking.status === 'confirmed'" class="detail-action-buttons">
            <ElButton v-if="canCancel" type="danger" plain @click="openAction('cancel')">
              取消预约
            </ElButton>
            <ElButton v-if="canMarkNoShow" type="danger" plain @click="openAction('markNoShow')">
              标记爽约
            </ElButton>
            <ElButton v-if="!endReached" type="primary" @click="openAction('checkIn')">
              到店签到
            </ElButton>
            <ElButton
              v-if="startReached"
              :type="endReached ? 'primary' : 'default'"
              @click="openAction('supplement')"
            >
              补记完成
            </ElButton>
          </div>
          <ElButton v-else type="primary" :disabled="!startReached" @click="openAction('complete')">
            完成服务
          </ElButton>
          <p v-if="booking.status === 'in_service' && !startReached">
            {{ booking.start_at.slice(0, 16).replace('T', ' ') }} 起可完成服务
          </p>
          <p v-else-if="booking.status === 'confirmed' && endReached">预约时段已结束</p>
        </div>
        <ElButton v-else-if="canMarkNotified" type="primary" @click="openAction('notify')">
          标记已通知
        </ElButton>
        <ElButton v-else-if="canCorrectNoShow" type="primary" @click="openAction('correctNoShow')">
          更正爽约
        </ElButton>
      </div>
      <ElAlert
        v-if="canMarkNotified"
        class="notification-alert"
        title="待告知顾客"
        description="联系到顾客并确认对方知悉后，再标记已通知。"
        type="warning"
        :closable="false"
        show-icon
      />

      <div class="detail-columns">
        <section class="detail-info" aria-labelledby="booking-info-heading">
          <h3 id="booking-info-heading">预约资料</h3>
          <ElDescriptions class="detail-fields" :column="1" :label-width="108" border>
            <ElDescriptionsItem label="预约时段">
              {{ booking.start_at.slice(0, 10) }} {{ bookingTimeRange(booking) }}
            </ElDescriptionsItem>
            <ElDescriptionsItem label="预约联系电话">
              <span class="detail-phone">
                <span :class="{ 'copyable-phone': phoneVisible }">
                  {{ phoneVisible ? booking.booking_phone_snapshot : maskedPhone }}
                </span>
                <ElButton
                  v-if="booking.booking_phone_snapshot"
                  link
                  type="primary"
                  :aria-pressed="phoneVisible"
                  @click="phoneVisible = !phoneVisible"
                >
                  {{ phoneVisible ? '隐藏号码' : '查看号码' }}
                </ElButton>
                <ElButton v-if="phoneVisible" link type="primary" @click="copyBookingPhone">
                  复制号码
                </ElButton>
              </span>
            </ElDescriptionsItem>
            <ElDescriptionsItem label="到店备注">{{ booking.note || '—' }}</ElDescriptionsItem>
            <ElDescriptionsItem v-if="booking.completion_note" label="完成备注">
              {{ booking.completion_note }}
            </ElDescriptionsItem>
            <ElDescriptionsItem v-if="booking.cancellation_reason" label="取消原因">
              {{ booking.cancellation_reason }}
            </ElDescriptionsItem>
            <ElDescriptionsItem v-if="notificationLabel" label="告知结果">
              <ElTag :type="canMarkNotified ? 'warning' : 'success'" effect="light">
                {{ notificationLabel }}
              </ElTag>
            </ElDescriptionsItem>
            <ElDescriptionsItem v-if="pendingLabel && !canMarkNotified" label="处理提示">
              {{ pendingLabel }}
            </ElDescriptionsItem>
          </ElDescriptions>
        </section>

        <section class="detail-history" aria-labelledby="booking-history-heading">
          <h3 id="booking-history-heading">操作记录</h3>
          <ElTimeline v-if="booking.status_history.length">
            <ElTimelineItem
              v-for="(event, index) in booking.status_history"
              :key="event.event_type + '-' + index"
              :timestamp="event.occurred_at.slice(0, 16).replace('T', ' ')"
              placement="bottom"
              :type="index === booking.status_history.length - 1 ? 'primary' : 'info'"
              :hollow="index !== booking.status_history.length - 1"
            >
              {{ historyLabel(event) }}
              <template v-if="event.event_type === 'no_show_corrected'">
                <p v-if="bookingStatusLabels[event.corrected_status]" class="history-result">
                  更正为「{{ bookingStatusLabels[event.corrected_status] }}」
                </p>
                <p v-if="event.correction_reason" class="history-reason">
                  <span>仅门店可见</span>{{ event.correction_reason }}
                </p>
              </template>
            </ElTimelineItem>
          </ElTimeline>
          <p v-else class="detail-history-empty">暂无操作记录。</p>
        </section>
      </div>

      <ElDialog
        v-model="dialogVisible"
        :title="actionLabels[action]"
        width="min(460px, calc(100vw - 32px))"
        align-center
        destroy-on-close
        :close-on-click-modal="!submitting"
        :close-on-press-escape="!submitting"
        :show-close="!submitting"
      >
        <div class="action-booking">
          <strong>{{ booking.service_name_snapshot }}</strong>
          <span>预约 #{{ booking.id }}</span>
          <span v-if="['cancel', 'notify', 'markNoShow', 'correctNoShow'].includes(action)">
            {{ booking.start_at.slice(0, 10) }} {{ bookingTimeRange(booking) }}
          </span>
        </div>
        <ElForm label-position="top" @submit.prevent="submitAction">
          <ElFormItem v-if="action === 'checkIn'" label="六位签到码" for="booking-check-in-code">
            <ElInput
              id="booking-check-in-code"
              v-model="checkInCode"
              inputmode="numeric"
              autocomplete="off"
              maxlength="6"
              placeholder="输入顾客出示的签到码"
              :disabled="submitting || cooldownSeconds > 0"
            />
          </ElFormItem>
          <ElFormItem
            v-else-if="action === 'supplement'"
            label="完成备注（必填）"
            for="booking-completion-note"
          >
            <ElInput
              id="booking-completion-note"
              v-model="completionNote"
              type="textarea"
              :rows="3"
              maxlength="500"
              show-word-limit
              placeholder="说明实际完成情况，仅门店可见"
              :disabled="submitting"
            />
          </ElFormItem>
          <BookingCancellationFields
            v-else-if="action === 'cancel'"
            v-model:reason="cancellationReason"
            v-model:notification-status="notificationStatus"
            :phone="booking.booking_phone_snapshot"
            :disabled="submitting"
            @copy-phone="copyBookingPhone"
          />
          <p v-else-if="action === 'notify'" class="completion-prompt">
            请确认顾客已经知道本次预约已取消。
          </p>
          <template v-else-if="action === 'markNoShow'">
            <p class="completion-prompt">请先核实顾客确实未到店。</p>
            <ElAlert
              title="标记后计入预约违规次数，可能触发预约限制。"
              type="warning"
              :closable="false"
              show-icon
            />
          </template>
          <template v-else-if="action === 'correctNoShow'">
            <ElFormItem label="实际结果" required>
              <ElRadioGroup v-model="correctedStatus" :disabled="submitting">
                <ElRadio value="completed">已完成</ElRadio>
                <ElRadio value="cancelled">已取消</ElRadio>
              </ElRadioGroup>
            </ElFormItem>
            <ElFormItem label="核实原因" for="booking-correction-reason" required>
              <ElInput
                id="booking-correction-reason"
                v-model="correctionReason"
                type="textarea"
                :rows="3"
                maxlength="500"
                show-word-limit
                placeholder="填写核实依据，仅门店可见"
                :disabled="submitting"
              />
            </ElFormItem>
            <p class="correction-hint">更正后，这次爽约退出违规计次。</p>
          </template>
          <p v-else class="completion-prompt">请核对顾客的本次服务已实际完成。</p>
          <ElAlert
            v-if="action === 'checkIn' && cooldownSeconds > 0"
            :title="'尝试次数过多，请在 ' + cooldownSeconds + ' 秒后重试。'"
            type="warning"
            :closable="false"
            show-icon
          />
          <ElAlert
            v-else-if="dialogError"
            :title="dialogError"
            type="error"
            :closable="false"
            show-icon
          />
          <div class="action-footer">
            <ElButton :disabled="submitting" @click="dialogVisible = false">
              {{ ['checkIn', 'complete', 'supplement'].includes(action) ? '取消' : '返回' }}
            </ElButton>
            <ElButton
              :type="dangerAction ? 'danger' : 'primary'"
              :color="dangerAction ? '#a33933' : undefined"
              native-type="submit"
              :loading="submitting"
              :disabled="
                (action === 'checkIn' && cooldownSeconds > 0) ||
                (action === 'cancel' && !validCancellation) ||
                (action === 'correctNoShow' && !validCorrection)
              "
            >
              {{ confirmLabels[action] }}
            </ElButton>
          </div>
        </ElForm>
      </ElDialog>
    </template>
  </section>
</template>

<style scoped lang="scss">
.booking-detail-heading,
.detail-summary,
.detail-summary-title,
.detail-action-buttons,
.detail-columns,
.detail-phone,
.action-booking,
.action-footer {
  display: flex;
  gap: var(--space-small);
}
.booking-detail-heading,
.detail-summary,
.action-booking {
  justify-content: space-between;
  align-items: center;
}
.booking-detail-heading {
  margin-bottom: var(--space-medium);
}
.booking-detail-heading .page-heading,
.detail-summary h2,
.detail-summary p {
  margin: 0;
}
.booking-detail-heading .el-button {
  text-decoration: none;
}
.detail-summary {
  gap: var(--space-medium);
  padding: var(--space-medium);
  border: 1px solid var(--brand-line);
  border-radius: 8px;
  background: var(--brand-card);
}
.detail-summary-main,
.detail-info,
.detail-history {
  min-width: 0;
}
.detail-summary-title {
  align-items: center;
  flex-wrap: wrap;
  margin-top: 4px;
}
.detail-summary h2 {
  color: var(--brand-deep);
  font-size: var(--font-section);
  overflow-wrap: anywhere;
}
.detail-summary p,
.detail-history-empty {
  color: var(--brand-muted);
  font-size: var(--font-caption);
}
.detail-actions {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: var(--space-small);
  flex-shrink: 0;
}
.detail-action-buttons {
  justify-content: flex-end;
  flex-wrap: wrap;
}
.detail-action-buttons .el-button + .el-button,
.action-footer .el-button + .el-button {
  margin-left: 0;
}
.detail-columns {
  gap: var(--space-large);
  margin-top: var(--space-large);
}
.detail-columns h3 {
  margin: 0 0 var(--space-medium);
  color: var(--brand-deep);
  font-size: var(--font-emphasis);
}
.detail-info {
  flex: 3;
}
.detail-history {
  flex: 2;
  padding-left: var(--space-large);
  border-left: 1px solid var(--brand-line);
}
.detail-history :deep(.el-timeline) {
  padding-left: 4px;
}
.detail-fields :deep(.el-descriptions__body) {
  background: transparent;
}
.detail-fields
  :deep(.el-descriptions__body .el-descriptions__table.is-bordered .el-descriptions__cell) {
  padding: var(--space-medium) 0;
  border: 0;
  border-bottom: 1px solid var(--brand-line);
  background: transparent;
}
.detail-fields :deep(.el-descriptions__label.is-bordered-label) {
  padding-right: var(--space-small);
  color: var(--brand-muted);
  font-weight: 400;
}
.detail-fields :deep(.el-descriptions__content) {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.detail-phone {
  align-items: center;
  flex-wrap: wrap;
}
.copyable-phone {
  user-select: all;
}
.notification-alert {
  margin-top: var(--space-small);
}
.detail-loading {
  min-height: 140px;
}
.action-booking {
  flex-wrap: wrap;
  margin-bottom: var(--space-medium);
  padding: var(--space-small) var(--space-medium);
  border-radius: 6px;
  background: var(--brand-soft);
  overflow-wrap: anywhere;
}
.action-booking span {
  color: var(--brand-muted);
  font-size: var(--font-caption);
}
.completion-prompt {
  margin: 0 0 var(--space-medium);
}
.correction-hint,
.history-reason span {
  color: var(--brand-muted);
  font-size: var(--font-caption);
}
.correction-hint {
  margin: 0;
}
.history-result,
.history-reason {
  margin: 4px 0 0;
}
.history-reason {
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
.history-reason span {
  display: block;
}
.action-footer {
  justify-content: flex-end;
  flex-wrap: wrap;
  margin-top: var(--space-medium);
}

@media (max-width: 740px) {
  .detail-columns,
  .detail-summary {
    flex-direction: column;
    align-items: stretch;
  }
  .detail-history {
    padding-top: var(--space-medium);
    padding-left: 0;
    border-top: 1px solid var(--brand-line);
    border-left: 0;
  }
}
</style>
