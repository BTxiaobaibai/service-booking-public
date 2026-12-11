<!-- 底部双栏选时卡：预约和改约共用日期、时段、确认与退场动效。 -->
<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import AppBottomSheet from '../common/AppBottomSheet.vue';
import AppButton from '../common/AppButton.vue';
import PageState from '../common/PageState.vue';

const props = defineProps({
  days: { type: Array, required: true },
  loadSlots: { type: Function, required: true },
  selection: { type: Object, default: null },
  message: { type: String, default: '' },
  initialDay: { type: Object, default: null },
  originalTime: { type: String, default: '' },
  submitting: { type: Boolean, default: false },
});
const emit = defineEmits(['close', 'select']);
const activeDate = ref('');
const selectedTime = ref(props.selection?.start_time || '');
const slots = ref([]);
const loading = ref(false);
const error = ref('');
const sheet = ref(null);
const closing = computed(() => sheet.value?.closing);
const selectedSlot = computed(() =>
  slots.value.find((slot) => slot.available && slot.start_time === selectedTime.value),
);
const targetTime = computed(() =>
  selectedSlot.value
    ? activeDate.value + ' ' + selectedSlot.value.start_time + '–' + selectedSlot.value.end_time
    : '',
);

let queryNumber = 0;

// 改约成功或资格失效后由详情通知共用底部卡播放退场。
function dismiss() {
  sheet.value?.dismiss();
}

// 时段失效后保留日期，重新查询当天并清除已失效的选择。
function refreshDay() {
  return loadDay(activeDate.value);
}

defineExpose({ dismiss, refreshDay });

// 离开页面时忽略未完成的时段请求。
onBeforeUnmount(() => {
  queryNumber += 1;
});

// 只查询左栏选中的当天，并丢弃切换前尚未完成的请求结果。
async function loadDay(date, keepSelection = false) {
  if (!date || closing.value) return;
  const current = ++queryNumber;
  activeDate.value = date;
  if (!keepSelection) selectedTime.value = '';
  slots.value = [];
  error.value = '';
  loading.value = true;
  try {
    const result = await props.loadSlots(date);
    if (closing.value || current !== queryNumber) return;
    slots.value = result;
    if (!selectedSlot.value) selectedTime.value = '';
  } catch (failure) {
    if (current === queryNumber) error.value = failure.message || '暂时无法加载当天时段。';
  } finally {
    if (current === queryNumber) loading.value = false;
  }
}

// 改约复用父页预查的时段，其余场景恢复之前的日期或查询第一天。
watch(
  () => props.days,
  (days) => {
    if (!days.length || days.some((day) => day.date === activeDate.value)) return;
    if (props.initialDay && days.some((day) => day.date === props.initialDay.date)) {
      activeDate.value = props.initialDay.date;
      slots.value = props.initialDay.slots;
      return;
    }
    const preferred = days.find((day) => day.date === props.selection?.date);
    void loadDay(preferred?.date ?? days[0].date, Boolean(preferred));
  },
  { immediate: true },
);

// 同日期不重复查询。请求失败时使用右栏的重试入口。
function selectDate(date) {
  if (!props.submitting && activeDate.value !== date) void loadDay(date);
}

// 只允许点击后端标记为可约的时间。
function selectTime(slot) {
  if (!closing.value && !props.submitting && slot.available) selectedTime.value = slot.start_time;
}

// 选时中多次触发仍只根据当前可约结果回传。
function confirmTime() {
  if (closing.value || loading.value || props.submitting || !selectedSlot.value) return;
  const { start_time, end_time } = selectedSlot.value;
  emit('select', { date: activeDate.value, start_time, end_time });
}
</script>

<template>
  <AppBottomSheet
    ref="sheet"
    height="66vh"
    :title="originalTime ? '选择改约时间' : '选择预约时间'"
    :busy="submitting"
    @close="emit('close')"
  >
    <text v-if="message" class="time-sheet__message" role="status">{{ message }}</text>
    <view class="time-sheet__columns">
      <scroll-view class="time-sheet__dates" scroll-y :show-scrollbar="false">
        <button
          v-for="day in days"
          :key="day.date"
          class="time-sheet__day"
          :class="{ 'time-sheet__day--active': activeDate === day.date }"
          :aria-pressed="activeDate === day.date"
          :disabled="submitting"
          @tap.stop="selectDate(day.date)"
        >
          <text>{{ day.label }}</text>
          <text class="time-sheet__weekday">{{ day.weekday }}</text>
        </button>
      </scroll-view>
      <scroll-view :key="activeDate" class="time-sheet__slots" scroll-y :show-scrollbar="false">
        <PageState
          :loading="loading"
          :error-message="error"
          :empty="!slots.length"
          empty-message="当天暂无可预约时间"
          @retry="refreshDay"
        >
          <button
            v-for="slot in slots"
            :key="slot.start_time"
            class="time-sheet__slot"
            :class="{
              'time-sheet__slot--selected': selectedTime === slot.start_time && slot.available,
            }"
            :disabled="!slot.available || submitting"
            @tap.stop="selectTime(slot)"
          >
            <text>{{ slot.start_time }}–{{ slot.end_time }}</text>
            <text v-if="!slot.available" class="time-sheet__status">
              {{ slot.unavailable_reason === 'booking_paused' ? '暂停预约' : '已约满' }}
            </text>
            <text v-else-if="selectedTime === slot.start_time" class="time-sheet__status">✓</text>
          </button>
        </PageState>
      </scroll-view>
    </view>
    <view class="time-sheet__footer">
      <view v-if="originalTime" class="time-sheet__compare">
        <view class="time-sheet__compare-row">
          <text class="time-sheet__compare-label">原时间</text>
          <text>{{ originalTime }}</text>
        </view>
        <view v-if="targetTime" class="time-sheet__compare-row">
          <text class="time-sheet__compare-label">新时间</text>
          <text>{{ targetTime }}</text>
        </view>
      </view>
      <AppButton :disabled="loading || !selectedSlot" :loading="submitting" @tap="confirmTime">
        {{ originalTime ? '确认改约' : '确认时间' }}
      </AppButton>
    </view>
  </AppBottomSheet>
</template>

<style scoped>
.time-sheet__message {
  padding: 0 36rpx 16rpx;
  color: #812e27;
}
.time-sheet__columns {
  display: flex;
  height: 0;
  min-height: 0;
  flex: 1;
  overflow: hidden;
  border-top: 1px solid var(--brand-line);
}
.time-sheet__dates,
.time-sheet__slots {
  height: 100%;
  min-width: 0;
}
.time-sheet__dates {
  width: 35%;
  flex: 0 0 auto;
  background: var(--brand-catalog-rail);
}
.time-sheet__slots {
  flex: 1;
  padding: 0 28rpx;
  background: #fff;
}
.time-sheet__day,
.time-sheet__slot {
  display: flex;
  width: 100%;
  min-height: 98rpx;
  margin: 0;
  align-items: center;
  border-radius: 0;
  background: transparent;
  color: inherit;
  font-size: var(--font-size-body);
  line-height: 1.5;
}
.time-sheet__day {
  flex-direction: column;
  justify-content: center;
  padding: 12rpx 8rpx;
}
.time-sheet__weekday,
.time-sheet__status {
  font-size: var(--font-size-caption);
}
.time-sheet__day--active {
  background: #fff;
  box-shadow: inset 6rpx 0 var(--brand-primary);
  font-weight: 650;
}
.time-sheet__slot {
  justify-content: space-between;
  gap: 10rpx;
  padding: 12rpx;
  border-bottom: 1px solid var(--brand-line);
}
.time-sheet__slot--selected {
  background: var(--brand-soft);
  font-weight: 650;
}
.time-sheet__footer {
  padding: 18rpx 28rpx calc(20rpx + env(safe-area-inset-bottom));
  border-top: 1px solid var(--brand-line);
}
.time-sheet__compare {
  display: grid;
  gap: 6rpx;
  margin-bottom: 14rpx;
  font-size: var(--font-size-caption);
}
.time-sheet__compare-row {
  display: grid;
  grid-template-columns: 100rpx minmax(0, 1fr);
  gap: 8rpx;
}
.time-sheet__compare-label {
  color: var(--brand-muted);
}
</style>
