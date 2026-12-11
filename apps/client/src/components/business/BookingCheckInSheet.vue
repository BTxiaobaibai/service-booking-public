<!-- 到店签到卡：公共底部弹层内输入六位码，并核对或单选对应的预约。 -->
<script setup>
import { computed, ref, watch } from 'vue';
import { formatBookingListTime } from '../../utils/booking.js';
import AppBottomSheet from '../common/AppBottomSheet.vue';
import AppButton from '../common/AppButton.vue';
import CheckInCodeInput from './CheckInCodeInput.vue';

const props = defineProps({
  booking: { type: Object, default: null },
  candidates: { type: Array, default: null },
  result: { type: Object, default: null },
  busy: { type: String, default: '' },
  error: { type: String, default: '' },
  retryAfter: { type: Number, default: 0 },
});
const emit = defineEmits(['close', 'edit', 'lookup', 'confirm', 'appointments', 'restart']);
const sheet = ref(null);
const code = ref('');
const selectedId = ref(null);
const keyboardHeight = ref(0);
const closing = computed(() => sheet.value?.closing);
const selected = computed(
  () =>
    props.booking ||
    (props.candidates?.length === 1
      ? props.candidates[0]
      : props.candidates?.find((row) => row.id === selectedId.value)),
);
const canSubmit = computed(
  () =>
    !props.busy &&
    !closing.value &&
    (props.result ||
      (/^[0-9]{6}$/.test(code.value) &&
        (selected.value || (!props.candidates?.length && !props.retryAfter)))),
);
const actionText = computed(() => {
  if (props.result) return '继续签到';
  if (props.booking || props.candidates?.length) return '确认签到';
  return props.retryAfter ? String(props.retryAfter) + ' 秒后重试' : '查找预约';
});

// 新候选或修改输入时清掉旧选择，多笔时仍需店员手动选中。
watch(
  () => props.candidates,
  () => {
    selectedId.value = null;
  },
);

// 使用公共动画收起签到卡。
function dismiss() {
  sheet.value?.dismiss();
}

// 输入变化会让上一次查码结果失效。
function edit(value) {
  code.value = value;
  selectedId.value = null;
  emit('edit');
}

// 查询或确认只由相应按钮触发，签完可以继续接待下一位。
function submit() {
  if (!canSubmit.value) return;
  if (props.result) {
    edit('');
    emit('restart');
    return;
  }
  uni.hideKeyboard?.();
  if (selected.value) emit('confirm', selected.value, code.value);
  else emit('lookup', code.value);
}

// 单选组变化时只记录候选编号，正式确认由底部按钮执行。
function selectCandidate(event) {
  if (!props.busy) selectedId.value = Number(event.detail.value);
}

// 键盘确认键只用于首次查找，选单后仍需点确认。
function keyboardConfirm() {
  if (!props.booking && !props.candidates?.length) submit();
}

// 使用完整日期与时段，帮助店员核对相同开始时间的候选。
function rangeLabel(booking) {
  const time = formatBookingListTime(booking.start_at, booking.end_at);
  return time.date + ' ' + time.range;
}

// 关闭动画继续使用收键盘前的高度，忽略随后收到的高度变化。
function updateKeyboardHeight(height) {
  if (!closing.value) keyboardHeight.value = height;
}

defineExpose({ dismiss });
</script>

<template>
  <AppBottomSheet
    ref="sheet"
    title="到店签到"
    close-label="×"
    :busy="Boolean(busy)"
    :bottom-inset="keyboardHeight"
    @close="emit('close')"
  >
    <scroll-view class="sign-in-sheet__scroll" scroll-y :show-scrollbar="false">
      <view class="sign-in-sheet__body">
        <view v-if="result" class="sign-in-sheet__success" role="status">
          <text class="sign-in-sheet__title">签到成功</text>
          <text class="sign-in-sheet__line"
            >{{ result.service_name_snapshot }} · {{ rangeLabel(result) }}</text
          >
        </view>
        <template v-else>
          <view v-if="booking" class="sign-in-sheet__preview">
            <text class="sign-in-sheet__title">{{ booking.service_name_snapshot }}</text>
            <text class="sign-in-sheet__line">{{ rangeLabel(booking) }}</text>
          </view>
          <text class="sign-in-sheet__hint">输入顾客出示的六位签到码</text>
          <CheckInCodeInput
            :model-value="code"
            :disabled="Boolean(busy)"
            @update:model-value="edit"
            @keyboard="updateKeyboardHeight"
            @confirm="keyboardConfirm"
          />
          <template v-if="candidates?.length">
            <text class="sign-in-sheet__hint">
              {{
                candidates.length > 1
                  ? '找到 ' + candidates.length + ' 笔预约，请核对后选择'
                  : '请核对预约信息'
              }}
            </text>
            <radio-group
              v-if="candidates.length > 1"
              aria-label="匹配的预约"
              @change="selectCandidate"
            >
              <label
                v-for="row in candidates"
                :key="row.id"
                class="sign-in-sheet__candidate"
                :class="{ 'sign-in-sheet__candidate--selected': selectedId === row.id }"
              >
                <view>
                  <text class="sign-in-sheet__title">{{ row.service_name_snapshot }}</text>
                  <text class="sign-in-sheet__line">{{ rangeLabel(row) }}</text>
                  <text
                    >电话尾号 {{ row.booking_phone_snapshot_last_four || '未设置' }} · 预约
                    {{ row.id }}</text
                  >
                </view>
                <radio
                  :value="String(row.id)"
                  :checked="selectedId === row.id"
                  :disabled="Boolean(busy)"
                  color="#14505d"
                />
              </label>
            </radio-group>
            <view v-else class="sign-in-sheet__preview">
              <text class="sign-in-sheet__title">{{ candidates[0].service_name_snapshot }}</text>
              <text class="sign-in-sheet__line">{{ rangeLabel(candidates[0]) }}</text>
              <text
                >电话尾号 {{ candidates[0].booking_phone_snapshot_last_four || '未设置' }} · 预约
                {{ candidates[0].id }}</text
              >
            </view>
          </template>
          <text v-if="error" class="sign-in-sheet__error" role="alert">{{ error }}</text>
        </template>
        <button
          v-if="!booking && (result || (candidates && candidates.length !== 1))"
          class="sign-in-sheet__link"
          :disabled="Boolean(busy) || closing"
          @tap="emit('appointments', result)"
        >
          查看预约 ›
        </button>
      </view>
    </scroll-view>
    <view class="sign-in-sheet__footer">
      <button class="sign-in-sheet__back" :disabled="Boolean(busy) || closing" @tap="dismiss">
        {{ result ? '完成' : '返回' }}
      </button>
      <AppButton :disabled="!canSubmit" :loading="Boolean(busy)" @tap="submit">
        {{ actionText }}
      </AppButton>
    </view>
  </AppBottomSheet>
</template>

<style scoped>
.sign-in-sheet__scroll {
  min-height: 0;
  flex: 0 1 auto;
  overflow: hidden;
}
.sign-in-sheet__body {
  display: grid;
  gap: 16rpx;
  padding: 0 28rpx 20rpx;
}
.sign-in-sheet__hint,
.sign-in-sheet__error {
  font-size: var(--font-size-body);
}
.sign-in-sheet__hint {
  color: #4e6665;
}
.sign-in-sheet__error {
  color: #8b352e;
}
.sign-in-sheet__preview,
.sign-in-sheet__success,
.sign-in-sheet__candidate {
  padding: 16rpx 18rpx;
  border: 1px solid #dbe6df;
  border-radius: 14rpx;
  background: #fff;
  font-size: var(--font-size-caption);
}
.sign-in-sheet__line,
.sign-in-sheet__title {
  display: block;
}
.sign-in-sheet__title {
  margin-bottom: 4rpx;
  color: #1c2929;
  font-size: var(--font-size-body);
  font-weight: 700;
}
.sign-in-sheet__candidate {
  display: flex;
  min-height: 58px;
  align-items: center;
  justify-content: space-between;
  gap: 12rpx;
}
.sign-in-sheet__candidate + .sign-in-sheet__candidate {
  margin-top: 12rpx;
}
.sign-in-sheet__candidate--selected,
.sign-in-sheet__success {
  border-color: #85aea1;
  background: #eaf3ee;
}
.sign-in-sheet__link {
  min-height: 44px;
  justify-self: start;
  margin: 0;
  padding: 0 6rpx;
  background: transparent;
  color: #14505d;
  font-size: var(--font-size-body);
}
.sign-in-sheet__link::after,
.sign-in-sheet__back::after {
  border: 0;
}
.sign-in-sheet__footer {
  display: grid;
  flex: none;
  grid-template-columns: minmax(80px, 1fr) 2fr;
  align-items: stretch;
  gap: 14rpx;
  padding: 18rpx 28rpx max(18rpx, env(safe-area-inset-bottom));
  border-top: 1px solid #dbe6df;
  background: #faf8f2;
}
.sign-in-sheet__back {
  display: grid;
  width: 100%;
  min-height: 44px;
  place-items: center;
  margin: 0;
  padding: 0;
  border: 1px solid #cbd9d5;
  border-radius: 12rpx;
  background: #fff;
  color: #263436;
  font-size: var(--font-size-body);
}
</style>
