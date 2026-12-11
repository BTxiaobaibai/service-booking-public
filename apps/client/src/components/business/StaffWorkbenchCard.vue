<!-- 运营入口：概览今日预约和接单状态，并提供运营快捷操作。 -->
<script setup>
import { bookingStateLabel } from '../../utils/staff-booking.js';

defineProps({
  workbench: { type: Object, default: null },
});
const emit = defineEmits(['enter', 'check-in', 'today', 'service', 'pending']);
</script>

<template>
  <view class="workbench-card" aria-label="运营工作台快捷入口">
    <view class="workbench-card__head">
      <view class="workbench-card__heading">
        <text class="workbench-card__title">运营工作台</text>
        <button class="workbench-card__enter" @tap="emit('enter')">进入 ›</button>
      </view>
      <view v-if="workbench" class="workbench-card__status">
        <text class="workbench-card__state">{{
          bookingStateLabel(workbench.online_booking_state)
        }}</text>
        <text>今日已预约 {{ workbench.confirmed_count }}</text>
        <text>服务中 {{ workbench.in_service_count }}</text>
      </view>
    </view>
    <view class="workbench-card__actions">
      <button class="workbench-card__action" @tap="emit('check-in')">
        <view class="workbench-card__icon workbench-card__icon--key" aria-hidden="true">✓</view>
        <text>到店签到</text>
      </button>
      <button class="workbench-card__action" @tap="emit('today')">
        <view class="workbench-card__icon" aria-hidden="true">
          <view class="workbench-card__calendar" />
        </view>
        <text>今日预约</text>
      </button>
      <button class="workbench-card__action" @tap="emit('service')">
        <view class="workbench-card__icon" aria-hidden="true">
          <view class="workbench-card__clock" />
        </view>
        <text>服务中</text>
      </button>
      <button class="workbench-card__action" @tap="emit('pending')">
        <view class="workbench-card__icon workbench-card__icon--pending" aria-hidden="true">
          {{ workbench?.pending_action_count ?? '·' }}
        </view>
        <text>待处理</text>
      </button>
    </view>
  </view>
</template>

<style scoped>
.workbench-card {
  overflow: hidden;
  border: 1px solid #d8e3dc;
  border-radius: 22rpx;
  background: #fff;
}
.workbench-card__enter,
.workbench-card__action {
  min-height: 44px;
  margin: 0;
  padding: 0;
  background: transparent;
  font-family: inherit;
}
.workbench-card__enter::after,
.workbench-card__action::after {
  border: 0;
}
.workbench-card__head {
  padding: 8rpx 26rpx 18rpx;
  background: #edf3ee;
}
.workbench-card__heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.workbench-card__title {
  color: #172829;
  font-size: var(--font-size-section-title);
  font-weight: 700;
}
.workbench-card .workbench-card__enter {
  color: #14505d;
  font-size: var(--font-size-body);
}
.workbench-card__status {
  display: flex;
  flex-wrap: wrap;
  gap: 6rpx 18rpx;
  color: #506563;
  font-size: var(--font-size-caption);
}
.workbench-card__state {
  color: #285d4a;
  font-weight: 650;
}
.workbench-card__actions {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  padding: 12rpx 6rpx;
}
.workbench-card__action {
  display: flex;
  min-height: 62px;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8rpx;
  color: #243132;
  font-size: var(--font-size-caption);
  font-weight: 650;
  line-height: 1.2;
}
.workbench-card__action + .workbench-card__action {
  border-left: 1px solid #e4ebe6;
}
.workbench-card__action:active {
  background: #edf3ee;
}
.workbench-card__icon {
  display: grid;
  width: 54rpx;
  height: 54rpx;
  min-width: 26px;
  min-height: 26px;
  place-items: center;
  border-radius: 12rpx;
  background: #e9f1ed;
  color: #14505d;
}
.workbench-card__icon--pending {
  width: auto;
  min-width: 54rpx;
  padding: 0 8rpx;
  background: #f5ecda;
  color: #74491e;
  font-variant-numeric: tabular-nums;
}
.workbench-card__icon--key {
  background: #14505d;
  color: #fff;
  font-size: 16px;
}
.workbench-card__calendar,
.workbench-card__clock {
  box-sizing: border-box;
  width: 14px;
  height: 14px;
  border: 1.5px solid currentColor;
}
.workbench-card__calendar {
  border-top-width: 4px;
  border-radius: 2px;
}
.workbench-card__clock {
  position: relative;
  border-radius: 50%;
}
.workbench-card__clock::after {
  position: absolute;
  top: 2px;
  left: 5px;
  width: 3px;
  height: 5px;
  border-bottom: 1px solid currentColor;
  border-left: 1px solid currentColor;
  content: '';
}
</style>
