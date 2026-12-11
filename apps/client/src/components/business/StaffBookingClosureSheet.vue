<!-- 运营接单管理底部卡：选择暂停区间、确认新暂停并逐条撤销。 -->
<script setup>
import { computed, ref, watch } from 'vue';
import { bookingDates, formatBookingZoneTime } from '../../utils/booking.js';
import AppBottomSheet from '../common/AppBottomSheet.vue';
import AppButton from '../common/AppButton.vue';

const props = defineProps({
  workbench: { type: Object, required: true },
  busy: Boolean,
  error: { type: String, default: '' },
});
const emit = defineEmits(['close', 'edit', 'submit']);
const options = [
  { value: 15, label: '15 分钟' },
  { value: 30, label: '30 分钟' },
  { value: 60, label: '60 分钟' },
  { value: 'today', label: '今日停止' },
  { value: 'custom', label: '自定义' },
];
const sheet = ref(null);
const selection = ref('');
const startDate = ref(props.workbench.date);
const endDate = ref(props.workbench.date);
const startTime = ref('');
const endTime = ref('');
const now = ref(Date.now());
const inputError = ref('');
const timePattern = /^(?:[01]\d|2[0-3]):[0-5]\d$/;
const activeClosures = computed(() =>
  props.workbench.booking_closures.filter(
    (row) => !row.revoked_at && Date.parse(row.end_at) > now.value,
  ),
);
const customRange = computed(() => ({
  start_at: startDate.value + 'T' + startTime.value + ':00+08:00',
  end_at: endDate.value + 'T' + endTime.value + ':00+08:00',
}));
const customReady = computed(
  () => timePattern.test(startTime.value) && timePattern.test(endTime.value),
);
const preview = computed(() => {
  if (!selection.value) return '';
  if (selection.value === 'custom') {
    return customReady.value ? rangeLabel(customRange.value) : '';
  }
  const begin = formatBookingZoneTime(now.value);
  const end =
    selection.value === 'today'
      ? bookingDates(1, now.value)[1].date + ' 00:00'
      : formatBookingZoneTime(now.value + selection.value * 60_000);
  return begin + ' 至 ' + end;
});

// 后端返回门店当地的带时区时间，呈现时保留区间的原日期与时刻。
function rangeLabel(row) {
  return [row.start_at, row.end_at].map((time) => time.slice(0, 16).replace('T', ' ')).join(' 至 ');
}

// 开始日期变更时，让结束日期至少落在同一天。
function changeStartDate(event) {
  startDate.value = event.detail.value;
  if (endDate.value < startDate.value) endDate.value = startDate.value;
}

// 输入变更后更新预计区间，并清掉上一次提交的提示。
function updatePreview() {
  now.value = Date.now();
  inputError.value = '';
  emit('edit');
}
watch([selection, startDate, endDate, startTime, endTime], updatePreview);

// 只提交当前模式所需的字段，自定义按门店北京时间传带时区的值。
function submit() {
  if (!selection.value || props.busy) return;
  updatePreview();
  const mode = selection.value;
  if (mode === 'custom') {
    const { start_at, end_at } = customRange.value;
    if (
      !customReady.value ||
      Date.parse(start_at) < now.value ||
      Date.parse(end_at) <= Date.parse(start_at)
    ) {
      inputError.value = '请选择有效的暂停开始和结束时间。';
      return;
    }
    emit('submit', { payload: { closure_mode: 'custom', start_at, end_at } });
  } else if (mode === 'today') {
    emit('submit', { payload: { closure_mode: 'today' } });
  } else {
    emit('submit', { payload: { closure_mode: 'duration', duration_minutes: mode } });
  }
}

// 暂停成功后由父页触发公共底部卡退场。
function dismiss() {
  sheet.value?.dismiss();
}
defineExpose({ dismiss });
</script>

<template>
  <AppBottomSheet ref="sheet" title="接单管理" :busy="busy" @close="emit('close')">
    <scroll-view scroll-y class="closure-sheet__body">
      <view class="closure-sheet__content">
        <text class="closure-sheet__heading">设置暂停</text>
        <view class="closure-sheet__options">
          <button
            v-for="option in options"
            :key="option.value"
            class="closure-sheet__choice"
            :class="{ 'closure-sheet__choice--selected': selection === option.value }"
            :disabled="busy"
            @tap="selection = option.value"
          >
            {{ option.label }}
          </button>
        </view>
        <view v-if="selection === 'custom'" class="closure-sheet__fields">
          <view class="closure-sheet__field">
            <text>开始</text>
            <picker
              mode="date"
              :value="startDate"
              :start="workbench.date"
              :disabled="busy"
              @change="changeStartDate"
            >
              <view class="closure-sheet__picker">{{ startDate }}</view>
            </picker>
            <picker
              mode="time"
              :value="startTime || '09:00'"
              :disabled="busy"
              @change="startTime = $event.detail.value"
            >
              <view class="closure-sheet__picker">{{ startTime || '选时间' }}</view>
            </picker>
          </view>
          <view class="closure-sheet__field">
            <text>结束</text>
            <picker
              mode="date"
              :value="endDate"
              :start="startDate"
              :disabled="busy"
              @change="endDate = $event.detail.value"
            >
              <view class="closure-sheet__picker">{{ endDate }}</view>
            </picker>
            <picker
              mode="time"
              :value="endTime || '10:00'"
              :disabled="busy"
              @change="endTime = $event.detail.value"
            >
              <view class="closure-sheet__picker">{{ endTime || '选时间' }}</view>
            </picker>
          </view>
        </view>
        <view v-if="selection" class="closure-sheet__preview">
          <text v-if="preview">预计 {{ preview }}</text>
          <text>暂停期间的已有预约照常处理。</text>
        </view>
        <text class="closure-sheet__heading">已设置的暂停</text>
        <text v-if="!activeClosures.length" class="closure-sheet__muted">暂无暂停记录</text>
        <view v-for="row in activeClosures" :key="row.id" class="closure-sheet__record">
          <text>{{ rangeLabel(row) }}</text>
          <button
            class="closure-sheet__revoke"
            :disabled="busy"
            @tap="emit('submit', { id: row.id, label: rangeLabel(row) })"
          >
            撤销
          </button>
        </view>
      </view>
    </scroll-view>
    <view class="closure-sheet__footer">
      <text v-if="inputError || error" class="closure-sheet__error" role="alert">{{
        inputError || error
      }}</text>
      <AppButton :disabled="!selection" :loading="busy" @tap="submit">确认暂停</AppButton>
    </view>
  </AppBottomSheet>
</template>

<style scoped>
.closure-sheet__body {
  min-height: 0;
  max-height: 53vh;
}
.closure-sheet__content {
  display: grid;
  gap: 16rpx;
  padding: 0 28rpx 12rpx;
}
.closure-sheet__heading {
  color: #172829;
  font-size: var(--font-size-section-title);
  font-weight: 650;
}
.closure-sheet__options {
  display: flex;
  flex-wrap: wrap;
  gap: 10rpx;
}
.closure-sheet__choice,
.closure-sheet__revoke,
.closure-sheet__picker {
  display: flex;
  min-height: 44px;
  align-items: center;
  justify-content: center;
  margin: 0;
  padding: 0 16rpx;
  border: 1px solid var(--brand-button-outline);
  border-radius: 12rpx;
  background: #fff;
  color: #14505d;
  font-size: var(--font-size-caption);
}
.closure-sheet__choice::after,
.closure-sheet__revoke::after {
  border: 0;
}
.closure-sheet__choice--selected {
  border-color: #a7c5c7;
  background: #e7f0ef;
  font-weight: 650;
}
.closure-sheet__fields,
.closure-sheet__preview,
.closure-sheet__footer {
  display: grid;
  gap: 10rpx;
}
.closure-sheet__field,
.closure-sheet__record {
  display: flex;
  align-items: center;
  gap: 12rpx;
  font-size: var(--font-size-body);
}
.closure-sheet__record {
  justify-content: space-between;
  padding-top: 10rpx;
  border-top: 1px solid #dbe6df;
}
.closure-sheet__revoke {
  flex-shrink: 0;
}
.closure-sheet__preview,
.closure-sheet__muted {
  color: #506563;
  font-size: var(--font-size-caption);
}
.closure-sheet__preview {
  padding: 12rpx 16rpx;
  border-radius: 12rpx;
  background: #edf3ee;
}
.closure-sheet__footer {
  flex-shrink: 0;
  padding: 12rpx 28rpx max(20rpx, env(safe-area-inset-bottom, 0px));
}
.closure-sheet__error {
  color: #9e352d;
  font-size: var(--font-size-body);
}
</style>
