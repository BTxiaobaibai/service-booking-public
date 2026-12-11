<!-- 运营工作台：汇总门店预约，按日期、状态和开始时间分组，并提供签到、待处理和接单管理。 -->
<script setup>
import { computed, ref, shallowRef, watch } from 'vue';
import {
  onHide,
  onLoad,
  onPullDownRefresh,
  onReachBottom,
  onShow,
  onUnload,
} from '@dcloudio/uni-app';
import {
  getStaffWorkbench,
  listStaffBookings,
  saveStaffClosure,
} from '../../api/staff-bookings.js';
import BookingCheckInSheet from '../../components/business/BookingCheckInSheet.vue';
import StaffBookingClosureSheet from '../../components/business/StaffBookingClosureSheet.vue';
import AppButton from '../../components/common/AppButton.vue';
import PageState from '../../components/common/PageState.vue';
import { navigateToPage } from '../../composables/page-navigation.js';
import { useStaffCheckIn } from '../../composables/useStaffCheckIn.js';
import { useWechatSession } from '../../stores/wechat-session.js';
import { bookingAttempt, isBookingDate, shiftBookingDate } from '../../utils/booking.js';
import {
  bookingStateLabel,
  groupStaffBookings,
  isBookingStaff,
  staffBookingStatus,
} from '../../utils/staff-booking.js';

defineOptions({ name: 'StaffWorkbench' });

const statuses = [
  { value: '', label: '全部状态' },
  { value: 'confirmed', label: '已预约', count: 'confirmed_count' },
  { value: 'in_service', label: '服务中', count: 'in_service_count' },
  { value: 'completed', label: '已完成', count: 'completed_count' },
  { value: 'cancelled', label: '已取消', count: 'cancelled_count' },
  { value: 'no_show', label: '已爽约', count: 'no_show_count' },
];
const pendingOptions = [
  { value: 'all', label: '全部待处理' },
  { value: 'service_outcome', label: '待结单' },
  { value: 'customer_notification', label: '待告知' },
];
const limit = 20;
const dateStepDelayMs = 180;
const session = useWechatSession();
const staffId = computed(() => (isBookingStaff(session.user) ? session.user.id : null));
const visible = ref(false);
const summary = shallowRef(null);
const rows = shallowRef([]);
const selectedDate = ref('');
const filter = ref(0);
const pendingAction = ref('');
const loading = ref('');
const error = ref('');
const summaryError = ref('');
const total = ref(0);
const offset = ref(0);
const sheet = ref(null);
const groups = computed(() => groupStaffBookings(rows.value));
const closureSheet = ref(null);
const closureOpen = ref(false);
const closureBusy = ref(false);
const closureError = ref('');
const pending = computed(() => Boolean(pendingAction.value));
const today = computed(() => selectedDate.value === summary.value?.date);
const dateLabel = computed(() => {
  const [, month, day] = selectedDate.value.split('-');
  return month ? Number(month) + '月' + Number(day) + '日' : '';
});
const hasMore = computed(() => offset.value < total.value);
let listGeneration = 0;
let summaryGeneration = 0;
let dateQueryTimer;
let afterClose;
let closureGeneration = 0;
let closureAttempt;

// 签到成功立即更新统计与当前筛选列表，留在弹层也能继续签到。
function refreshAfterSignIn() {
  void refreshWorkbench();
}
const checkIn = useStaffCheckIn(refreshAfterSignIn);

// 记录快捷入口所选的首次筛选状态。
onLoad((options) => {
  if (options?.filter === 'service') filter.value = 2;
  if (options?.filter === 'pending') pendingAction.value = 'all';
});

onShow(() => {
  visible.value = true;
  void session.refresh();
  if (staffId.value) void refreshWorkbench();
});

onHide(() => {
  visible.value = false;
  cancelDateQuery();
  listGeneration++;
  summaryGeneration++;
  loading.value = '';
  afterClose = undefined;
  checkIn.close();
  closeClosure();
});
onUnload(cancelDateQuery);

// 撤权、退出或换账号时清掉门店数据，新运营账号重新读取。
watch(staffId, (id) => {
  cancelDateQuery();
  closeClosure();
  closureAttempt = undefined;
  listGeneration++;
  summaryGeneration++;
  loading.value = '';
  summary.value = null;
  summaryError.value = '';
  selectedDate.value = '';
  rows.value = [];
  if (id && visible.value) void refreshWorkbench();
});

// 本日取后端返回的门店日期，其余日期保持店员明确选择。
async function refreshWorkbench() {
  if (!staffId.value || !visible.value) return;
  const version = ++summaryGeneration;
  const listVersion = listGeneration;
  summaryError.value = '';
  if (!summary.value) loading.value = 'first';
  try {
    const data = await session.runProtectedRequest(getStaffWorkbench);
    if (version !== summaryGeneration || !data) return;
    summary.value = data;
    if (!selectedDate.value) selectedDate.value = data.date;
    if (dateQueryTimer === undefined && listVersion === listGeneration) await loadPage();
  } catch (failure) {
    if (version !== summaryGeneration) return;
    summaryError.value = failure?.message || '暂时无法读取工作台。';
    if (failure?.code === 200006) clearRevokedData();
  } finally {
    if (version === summaryGeneration && !summary.value) loading.value = '';
  }
}

// 筛选和刷新拉取首页；翻页沿用当前偏移，并丢弃旧筛选的回包。
async function loadPage(append = false) {
  if (
    !staffId.value ||
    !visible.value ||
    !summary.value ||
    (append && (loading.value || !hasMore.value))
  )
    return;
  const version = ++listGeneration;
  const pageOffset = append ? offset.value : 0;
  const status = statuses[filter.value].value;
  loading.value = append ? 'more' : 'first';
  error.value = '';
  try {
    const page = await session.runProtectedRequest((token) =>
      listStaffBookings(
        {
          date: pending.value ? '' : selectedDate.value,
          status: pending.value ? '' : status,
          pendingAction: pendingAction.value,
          offset: pageOffset,
          limit,
        },
        token,
      ),
    );
    if (version !== listGeneration || !page) return;
    rows.value = append
      ? [...new Map([...rows.value, ...page.items].map((row) => [row.id, row])).values()]
      : page.items;
    total.value = page.total;
    offset.value = page.items.length ? pageOffset + page.items.length : page.total;
  } catch (failure) {
    if (version !== listGeneration) return;
    error.value = failure?.message || '暂时无法读取预约。';
    if (failure?.code === 200006) {
      summaryError.value = error.value;
      clearRevokedData();
    }
  } finally {
    if (version === listGeneration) loading.value = '';
  }
}

// 接口明确拒绝运营权限时立即隐藏本页数据，同时复查本人角色。
function clearRevokedData() {
  cancelDateQuery();
  listGeneration++;
  summaryGeneration++;
  loading.value = '';
  summary.value = null;
  rows.value = [];
  checkIn.close();
  closeClosure();
  closureAttempt = undefined;
  void session.refresh();
}

// 变更筛选前清掉旧记录，防止把上一日期的数据当成当前结果。
function selectStatus(index) {
  if (!statuses[index] || (!pending.value && filter.value === index)) return;
  filter.value = index;
  pendingAction.value = '';
  resetList();
}

// 在同一列表切换待处理事项，返回时沿用普通列表原来的日期和状态。
function selectPending(action) {
  if (pendingAction.value === action) return;
  pendingAction.value = action;
  resetList();
}

// 取消尚未发出的日期查询，避免离页或切换筛选后再取旧列表。
function cancelDateQuery() {
  clearTimeout(dateQueryTimer);
  dateQueryTimer = undefined;
}

// 清除旧列表和旧回包。连续按日期箭头时只查询最后一天。
function resetList(delay = 0) {
  cancelDateQuery();
  listGeneration++;
  rows.value = [];
  offset.value = 0;
  total.value = 0;
  error.value = '';
  if (delay) {
    loading.value = 'first';
    dateQueryTimer = setTimeout(() => {
      dateQueryTimer = undefined;
      void loadPage();
    }, delay);
    return;
  }
  void loadPage();
}

// 日期立即更新，仍沿用当前状态筛选。
function selectDate(value, delay = 0) {
  if (!isBookingDate(value) || value === selectedDate.value) return;
  selectedDate.value = value;
  resetList(delay);
}

// 待结单同时展示原状态和需要运营执行的操作。
function pendingBookingLabel(row) {
  if (pending.value && row.status === 'confirmed') return '已预约 · 待核实';
  if (pending.value && row.status === 'in_service') return '服务中 · 待完成';
  return staffBookingStatus(row);
}

// 离开时丢弃接单操作迟到的响应，回到工作台后重新查询。
function closeClosure() {
  closureGeneration++;
  closureOpen.value = false;
  closureBusy.value = false;
  closureError.value = '';
}

// 创建暂停沿用同一表单的重试编号，撤销前核对选中的暂停区间。
async function submitClosure(operation) {
  if (!closureOpen.value || closureBusy.value || !staffId.value) return;
  const version = closureGeneration;
  closureBusy.value = true;
  closureError.value = '';
  try {
    let requestData = operation;
    if (operation.id) {
      const choice = await uni.showModal({
        title: '撤销这段暂停？',
        content: operation.label,
        cancelText: '返回',
        confirmText: '确认撤销',
      });
      if (!choice.confirm || version !== closureGeneration) return;
    } else {
      closureAttempt = bookingAttempt(closureAttempt, operation.payload);
      requestData = { payload: { ...operation.payload, request_id: closureAttempt.requestId } };
    }
    const result = await session.runProtectedRequest((token) =>
      saveStaffClosure(token, requestData),
    );
    if (!result || version !== closureGeneration) return;
    if (!operation.id) {
      closureAttempt = undefined;
      closureSheet.value?.dismiss();
    }
    uni.showToast({ title: operation.id ? '暂停已撤销' : '暂停已设置', icon: 'success' });
    await refreshWorkbench();
  } catch (failure) {
    if (version !== closureGeneration) return;
    closureError.value = failure?.message || '暂时无法更新接单状态，请重试。';
    if (failure?.code === 200006) {
      summaryError.value = closureError.value;
      clearRevokedData();
    } else if (failure?.code === 500027) {
      await refreshWorkbench();
    }
  } finally {
    if (version === closureGeneration) closureBusy.value = false;
  }
}

// 从工作台进入运营页面，防止快速点击连续打开两页。
function openStaffPage(url) {
  if (!staffId.value) return;
  navigateToPage(url, '暂时无法打开运营页面');
}

// 列表和签到结果都使用同一个运营详情页。
function openBooking(id) {
  openStaffPage('/pages/staff/booking?id=' + id);
}

// 退出签到弹层后再导航，未能核对时查看当前日期的全部预约。
function viewAppointments(detail) {
  afterClose = detail ? () => openBooking(detail.id) : () => selectStatus(0);
  sheet.value?.dismiss();
}

// 关闭动画结束时清理本次候选，再执行按钮选择的后续动作。
function closeSheet() {
  const action = afterClose;
  afterClose = undefined;
  checkIn.close();
  action?.();
}

onReachBottom(() => {
  if (!error.value) void loadPage(true);
});
onPullDownRefresh(async () => {
  try {
    await refreshWorkbench();
  } finally {
    uni.stopPullDownRefresh();
  }
});
</script>

<template>
  <view class="page-shell staff-workbench">
    <PageState
      v-if="!staffId || !summary"
      :loading="Boolean(loading || session.busy)"
      :error-message="summaryError"
      :empty="true"
      empty-message="请使用具有运营权限的微信账号。"
      @retry="refreshWorkbench"
    />
    <template v-else>
      <view class="staff-workbench__hero">
        <view>
          <text class="staff-workbench__heading">门店预约</text>
          <text class="staff-workbench__state">{{
            bookingStateLabel(summary.online_booking_state)
          }}</text>
        </view>
        <view class="staff-workbench__hero-actions">
          <button class="staff-workbench__manage" @tap="closureOpen = true">接单管理</button>
          <button class="staff-workbench__manage" @tap="openStaffPage('/pages/staff/restrictions')">
            提前解除限制
          </button>
          <AppButton @tap="checkIn.open()">到店签到</AppButton>
        </view>
      </view>
      <text class="staff-workbench__stats-label">今日统计</text>
      <view class="staff-workbench__stats" aria-label="今日预约统计">
        <button
          v-for="(status, index) in statuses.slice(1, 6)"
          :key="status.value"
          class="staff-workbench__stat"
          @tap="selectStatus(index + 1)"
        >
          <text>{{ summary[status.count] }}</text>
          <text>{{ status.label }}</text>
        </button>
      </view>
      <button class="staff-workbench__pending" @tap="selectPending('all')">
        <text>待处理 {{ summary.pending_action_count }} 笔</text><text aria-hidden="true">›</text>
      </button>

      <view class="staff-workbench__filters">
        <view class="staff-workbench__filter-title">
          <text>{{ pending ? '待处理' : today ? '今日预约' : '预约列表' }}</text>
          <view class="staff-workbench__filter-actions">
            <button v-if="pending" @tap="selectPending('')">返回预约列表</button>
            <button @tap="refreshWorkbench">刷新</button>
          </view>
        </view>
        <view v-if="pending" class="staff-workbench__pending-options">
          <button
            v-for="option in pendingOptions"
            :key="option.value"
            class="staff-workbench__picker"
            :class="{ 'staff-workbench__picker--selected': pendingAction === option.value }"
            @tap="selectPending(option.value)"
          >
            {{ option.label }}
          </button>
        </view>
        <view v-else class="staff-workbench__filter-options">
          <view class="staff-workbench__date-controls">
            <button
              class="staff-workbench__date-button"
              aria-label="上一天"
              @tap="selectDate(shiftBookingDate(selectedDate, -1), dateStepDelayMs)"
            >
              ‹
            </button>
            <picker
              class="staff-workbench__date-field"
              mode="date"
              :value="selectedDate"
              :aria-label="'选择预约日期 ' + selectedDate"
              @change="selectDate($event.detail.value)"
            >
              <view class="staff-workbench__picker staff-workbench__date-picker">
                {{ dateLabel }}
              </view>
            </picker>
            <button
              class="staff-workbench__date-button"
              aria-label="下一天"
              @tap="selectDate(shiftBookingDate(selectedDate, 1), dateStepDelayMs)"
            >
              ›
            </button>
            <button
              class="staff-workbench__date-button staff-workbench__date-today"
              @tap="selectDate(summary.date)"
            >
              今天
            </button>
          </view>
          <picker
            class="staff-workbench__status-field"
            :range="statuses"
            range-key="label"
            :value="filter"
            @change="selectStatus(Number($event.detail.value))"
          >
            <view class="staff-workbench__picker">{{ statuses[filter].label }} ▾</view>
          </picker>
        </view>
      </view>
      <text v-if="summaryError" class="staff-workbench__error" role="alert">{{
        summaryError
      }}</text>

      <PageState
        :loading="loading === 'first' && !rows.length"
        :error-message="rows.length ? '' : error"
        :empty="!rows.length"
        :empty-message="pending ? '当前没有待处理预约' : '当前筛选下没有预约'"
        @retry="loadPage()"
      >
        <view v-for="group in groups" :key="group.key" class="staff-workbench__group">
          <view class="staff-workbench__time">
            <text v-if="pending" class="staff-workbench__date">{{ group.date }}</text>
            <text>{{ group.time }}</text>
            <text v-if="group.rows.length > 1" class="staff-workbench__count"
              >{{ group.rows.length }} 笔</text
            >
          </view>
          <button
            v-for="row in group.rows"
            :key="row.id"
            class="staff-workbench__row"
            @tap="openBooking(row.id)"
          >
            <view class="staff-workbench__row-content">
              <text class="staff-workbench__project">{{ row.service_name_snapshot }}</text>
              <text class="staff-workbench__end">
                至
                {{
                  row.end_at.slice(0, 10) === group.date
                    ? row.end_at.slice(11, 16)
                    : row.end_at.slice(0, 16).replace('T', ' ')
                }}
              </text>
            </view>
            <text class="staff-workbench__pill" :class="'staff-workbench__pill--' + row.status">
              {{ pendingBookingLabel(row) }}
            </text>
            <text class="staff-workbench__chevron" aria-hidden="true">›</text>
          </button>
        </view>
        <view v-if="hasMore || error" class="staff-workbench__more">
          <text v-if="error" role="alert">{{ error }}</text>
          <AppButton :loading="loading === 'more'" @tap="loadPage(true)">加载更多</AppButton>
        </view>
      </PageState>
    </template>
    <StaffBookingClosureSheet
      v-if="closureOpen && summary"
      ref="closureSheet"
      :workbench="summary"
      :busy="closureBusy"
      :error="closureError"
      @close="closeClosure"
      @edit="closureError = ''"
      @submit="submitClosure"
    />
    <BookingCheckInSheet
      v-if="checkIn.state.open"
      ref="sheet"
      :candidates="checkIn.state.candidates"
      :result="checkIn.state.result"
      :error="checkIn.state.error"
      :busy="checkIn.state.busy"
      :retry-after="checkIn.state.retryAfter"
      @close="closeSheet"
      @edit="checkIn.clearCandidates"
      @lookup="checkIn.lookup"
      @confirm="checkIn.confirm"
      @appointments="viewAppointments"
      @restart="checkIn.restart"
    />
  </view>
</template>

<style scoped>
.staff-workbench {
  padding: 0 24rpx 40rpx;
  background: #faf8f2;
}
.staff-workbench button::after {
  border: 0;
}
.staff-workbench__hero {
  display: flex;
  flex-direction: column;
  gap: 18rpx;
  margin: 0 -24rpx;
  padding: 26rpx 24rpx;
  background: #edf3ee;
}
.staff-workbench__hero-actions,
.staff-workbench__filter-actions {
  display: flex;
  align-items: center;
  gap: 10rpx;
}
.staff-workbench__hero-actions {
  flex-wrap: wrap;
  justify-content: flex-end;
}
.staff-workbench__hero-actions :deep(.app-button),
.staff-workbench__manage {
  min-height: 44px;
  padding: 0 18rpx;
  white-space: nowrap;
}
.staff-workbench__manage {
  display: grid;
  place-items: center;
  margin: 0;
  border: 1px solid var(--brand-button-outline);
  border-radius: var(--radius-button);
  background: #fff;
  color: #14505d;
  font-size: var(--font-size-body);
}
.staff-workbench__heading,
.staff-workbench__state {
  display: block;
}
.staff-workbench__heading {
  color: #172829;
  font-size: var(--font-size-page-title);
  font-weight: 700;
}
.staff-workbench__state {
  margin-top: 8rpx;
  color: #285d4a;
  font-size: var(--font-size-body);
}
.staff-workbench__stats-label {
  display: block;
  margin-top: 16rpx;
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
}
.staff-workbench__stats {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  padding: 14rpx 0;
  border-bottom: 1px solid #dbe6df;
}
.staff-workbench__stat {
  display: grid;
  width: 100%;
  min-height: 48px;
  align-content: center;
  gap: 4rpx;
  margin: 0;
  padding: 0;
  background: transparent;
  color: #51615e;
  font-size: var(--font-size-caption);
  line-height: 1.15;
}
.staff-workbench__stat text:first-child {
  color: #1b2b2a;
  font-size: var(--font-size-emphasis);
  font-weight: 700;
}
.staff-workbench__pending,
.staff-workbench__filter-title,
.staff-workbench__filter-options {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
}
.staff-workbench__pending {
  width: 100%;
  min-height: 44px;
  margin: 14rpx 0 0;
  padding: 0 20rpx;
  border-radius: 12rpx;
  background: #f5ecda;
  color: #74491e;
  font-size: var(--font-size-body);
}
.staff-workbench__filters {
  margin: 10rpx 0 20rpx;
}
.staff-workbench__filter-title {
  font-size: var(--font-size-section-title);
  font-weight: 700;
}
.staff-workbench__filter-title button {
  min-width: 44px;
  min-height: 44px;
  margin: 0;
  padding: 0;
  background: transparent;
  color: #14505d;
  font-size: var(--font-size-caption);
}
.staff-workbench__pending-options {
  display: flex;
  flex-wrap: wrap;
  gap: 10rpx;
}
.staff-workbench__pending-options button {
  margin: 0;
}
.staff-workbench__pending-options .staff-workbench__picker--selected {
  border-color: #a7c5c7;
  background: #e7f0ef;
  color: #14505d;
  font-weight: 650;
}
.staff-workbench__date-controls {
  display: flex;
  min-width: 190px;
  flex: 1 1 auto;
  align-items: center;
  gap: 6rpx;
}
.staff-workbench__filter-options {
  flex-wrap: wrap;
  justify-content: flex-end;
}
.staff-workbench__date-field {
  flex: 1 0 auto;
}
.staff-workbench__status-field {
  width: 94px;
  flex: 0 0 auto;
}
.staff-workbench__status-field .staff-workbench__picker {
  box-sizing: border-box;
  min-height: 38px;
  padding: 0 12rpx;
  white-space: nowrap;
}
.staff-workbench__date-button {
  display: grid;
  min-width: 34px;
  min-height: 38px;
  place-items: center;
  margin: 0;
  padding: 0 5px;
  border: 1px solid var(--brand-button-outline);
  border-radius: var(--radius-button);
  background: #fff;
  color: var(--brand-primary);
  font-size: var(--font-size-section-title);
  line-height: 1;
}
.staff-workbench__date-today {
  min-width: 42px;
  font-size: var(--font-size-caption);
}
.staff-workbench__picker.staff-workbench__date-picker {
  min-width: 65px;
  min-height: 38px;
  padding: 0 12rpx;
  white-space: nowrap;
}
.staff-workbench__picker {
  display: flex;
  min-height: 44px;
  align-items: center;
  justify-content: center;
  padding: 0 22rpx;
  border: 1px solid #dbe6df;
  border-radius: 12rpx;
  background: #fff;
  color: #243434;
  font-size: var(--font-size-body);
}
.staff-workbench__group + .staff-workbench__group {
  margin-top: 22rpx;
}
.staff-workbench__time {
  display: flex;
  align-items: center;
  gap: 12rpx;
  margin-bottom: 12rpx;
  color: #14505d;
  font-size: var(--font-size-section-title);
  font-variant-numeric: tabular-nums;
  font-weight: 700;
}
.staff-workbench__time::after {
  min-width: 10px;
  flex: 1;
  border-top: 1px solid #cbd7d0;
  content: '';
}
.staff-workbench__count,
.staff-workbench__date {
  color: #506563;
  font-size: var(--font-size-caption);
  font-weight: 400;
}
.staff-workbench__row {
  display: grid;
  width: 100%;
  min-height: 52px;
  grid-template-columns: minmax(0, 1fr) auto auto;
  align-items: center;
  gap: 12rpx;
  margin: 0;
  padding: 10rpx 24rpx;
  border-radius: 12rpx;
  background: #fff;
  text-align: left;
}
.staff-workbench__row + .staff-workbench__row {
  margin-top: 10rpx;
}
.staff-workbench__row:active {
  background: #edf3ee;
}
.staff-workbench__project,
.staff-workbench__end {
  display: block;
  line-height: 1.3;
}
.staff-workbench__project {
  overflow-wrap: anywhere;
  color: #172829;
  font-size: var(--font-size-body);
  font-weight: 700;
}
.staff-workbench__end,
.staff-workbench__chevron {
  color: #506563;
}
.staff-workbench__end {
  margin-top: 4rpx;
  font-size: var(--font-size-caption);
}
.staff-workbench__pill {
  padding: 4rpx 10rpx;
  border-radius: 8rpx;
  background: #edf0ee;
  color: #50615b;
  font-size: var(--font-size-caption);
  line-height: 1.3;
  white-space: nowrap;
}
.staff-workbench__pill--confirmed {
  background: #e6f1f3;
  color: #185768;
}
.staff-workbench__pill--in_service {
  background: #e3f0e4;
  color: #275c43;
}
.staff-workbench__error,
.staff-workbench__more {
  display: grid;
  gap: 14rpx;
  margin: 20rpx 0;
  color: #8b352e;
  font-size: var(--font-size-caption);
}
</style>
