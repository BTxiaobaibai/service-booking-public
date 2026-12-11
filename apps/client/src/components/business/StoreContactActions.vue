<!-- 门店联系组件：首页和详情共用拨号、复制、导航，首页以精简按钮展示。 -->
<script setup>
import { computed, onScopeDispose, ref } from 'vue';
import { formatBusinessHours } from '../../utils/format.js';
import {
  STORE_DISPLAY_DEFAULTS,
  formatStoreText,
  hasStoreCoordinates,
} from '../../utils/store-display.js';

const props = defineProps({
  store: { type: Object, required: true },
  compact: { type: Boolean, default: false },
});
const pendingAction = ref('');
const phoneNumber = computed(() => formatStoreText(props.store.phone));
const wechatContact = computed(() => formatStoreText(props.store.wechat_contact));
const address = computed(() => formatStoreText(props.store.address));
const canNavigate = computed(() => hasStoreCoordinates(props.store));
const businessHours = computed(() =>
  formatBusinessHours(props.store.open_time, props.store.close_time),
);
let disposed = false;

// 组件销毁后抑制尚未结束的平台调用提示，避免在其他页面显示旧操作结果。
onScopeDispose(() => {
  disposed = true;
});

// 识别平台明确的用户取消；取消拨号、地图或授权弹窗时不冒充系统故障。
function wasCancelled(error) {
  return /cancel/i.test(error?.errMsg || error?.message || '');
}

// 平台操作失败时提示下一步，文字信息继续可见，不分配后端错误码。
function showFailure(message, error) {
  if (!disposed && !wasCancelled(error)) uni.showToast({ title: message, icon: 'none' });
}

// 拨号前展示真实号码并确认；捕获本次号码，防止确认期间资料变化导致拨打另一号码。
async function callStorePhone() {
  const phone = phoneNumber.value;
  if (!phone || pendingAction.value) return;
  pendingAction.value = 'phone';
  try {
    const result = await uni.showModal({
      title: '联系门店',
      content: '拨打 ' + phone + '？',
      confirmText: '拨打',
    });
    if (result.confirm && !disposed) await uni.makePhoneCall({ phoneNumber: phone });
  } catch (error) {
    showFailure(
      props.compact ? '暂时无法拨号，请在门店详情查看号码' : '暂时无法拨号，可手动拨打页面上的号码',
      error,
    );
  } finally {
    pendingAction.value = '';
  }
}

// 两处复制复用同一流程；只复制原始值，成功使用平台自带反馈，失败保留可选中文字。
async function copyStoreText(value, action) {
  if (!value || pendingAction.value) return;
  pendingAction.value = action;
  try {
    await uni.setClipboardData({ data: value });
  } catch (error) {
    showFailure(
      props.compact ? '复制失败，请在门店详情查看微信号' : '复制失败，可长按选择上方文字',
      error,
    );
  } finally {
    pendingAction.value = '';
  }
}

// 使用后台维护的GCJ-02门店坐标查看位置，不请求顾客定位；能力不可用时保留地址。
async function openStoreLocation() {
  if (!canNavigate.value || pendingAction.value) return;
  pendingAction.value = 'location';
  try {
    await uni.openLocation({
      latitude: props.store.latitude,
      longitude: props.store.longitude,
      name: props.store.name,
      address: address.value,
    });
  } catch (error) {
    showFailure(
      props.compact ? '暂时无法打开地图，请在门店详情查看地址' : '暂时无法打开地图，请使用门店地址',
      error,
    );
  } finally {
    pendingAction.value = '';
  }
}
</script>

<template>
  <view v-if="compact" class="store-contact__quick" aria-label="联系门店">
    <button
      class="store-contact__quick-action"
      :class="{
        'store-contact__quick-action--disabled': !phoneNumber,
        'store-contact__quick-action--active': pendingAction === 'phone',
      }"
      hover-class="store-contact__quick-action--pressed"
      :disabled="!phoneNumber || pendingAction === 'phone'"
      :aria-disabled="!phoneNumber || Boolean(pendingAction)"
      :loading="pendingAction === 'phone'"
      @tap="callStorePhone"
    >
      <view class="store-contact__icon store-contact__icon--phone" aria-hidden="true" />
      <text>{{ phoneNumber ? '拨打电话' : '暂无电话' }}</text>
    </button>
    <button
      class="store-contact__quick-action"
      :class="{
        'store-contact__quick-action--disabled': !canNavigate,
        'store-contact__quick-action--active': pendingAction === 'location',
      }"
      hover-class="store-contact__quick-action--pressed"
      :disabled="!canNavigate || pendingAction === 'location'"
      :aria-disabled="!canNavigate || Boolean(pendingAction)"
      :loading="pendingAction === 'location'"
      @tap="openStoreLocation"
    >
      <view class="store-contact__icon store-contact__icon--location" aria-hidden="true" />
      <text>{{ canNavigate ? '地图导航' : '导航未配置' }}</text>
    </button>
    <button
      class="store-contact__quick-action"
      :class="{
        'store-contact__quick-action--disabled': !wechatContact,
        'store-contact__quick-action--active': pendingAction === 'wechat',
      }"
      hover-class="store-contact__quick-action--pressed"
      :disabled="!wechatContact || pendingAction === 'wechat'"
      :aria-disabled="!wechatContact || Boolean(pendingAction)"
      :loading="pendingAction === 'wechat'"
      @tap="copyStoreText(wechatContact, 'wechat')"
    >
      <view class="store-contact__icon store-contact__icon--wechat" aria-hidden="true" />
      <text>{{ wechatContact ? '微信联系' : '暂无微信' }}</text>
    </button>
  </view>

  <view v-else class="store-contact" aria-label="门店信息">
    <view class="store-contact__row">
      <view class="store-contact__row-icon" aria-hidden="true">
        <view class="store-contact__icon store-contact__icon--location" />
      </view>
      <view class="store-contact__information">
        <text class="store-contact__label">门店地址</text>
        <text class="store-contact__value" selectable>
          {{ address || STORE_DISPLAY_DEFAULTS.address }}
        </text>
        <text v-if="!canNavigate" class="store-contact__hint">门店位置待完善，暂无法导航</text>
      </view>
      <view class="store-contact__actions">
        <button
          class="store-contact__text-action store-contact__text-action--quiet"
          :class="{ 'store-contact__text-action--disabled': !address }"
          :disabled="!address || Boolean(pendingAction)"
          :loading="pendingAction === 'address'"
          aria-label="复制地址"
          @tap="copyStoreText(address, 'address')"
        >
          复制
        </button>
        <button
          class="store-contact__text-action"
          :class="{ 'store-contact__text-action--disabled': !canNavigate }"
          :disabled="!canNavigate || Boolean(pendingAction)"
          :loading="pendingAction === 'location'"
          aria-label="地图导航"
          @tap="openStoreLocation"
        >
          导航 <text aria-hidden="true">›</text>
        </button>
      </view>
    </view>
    <view class="store-contact__row">
      <view class="store-contact__row-icon" aria-hidden="true">
        <view class="store-contact__icon store-contact__icon--clock" />
      </view>
      <view class="store-contact__information">
        <text class="store-contact__label">营业时间</text>
        <text class="store-contact__value">{{ businessHours }}</text>
      </view>
    </view>
    <view class="store-contact__row">
      <view class="store-contact__row-icon" aria-hidden="true">
        <view class="store-contact__icon store-contact__icon--phone" />
      </view>
      <view class="store-contact__information">
        <text class="store-contact__label">联系电话</text>
        <text class="store-contact__value" selectable>
          {{ phoneNumber || STORE_DISPLAY_DEFAULTS.phone }}
        </text>
      </view>
      <button
        class="store-contact__text-action"
        :class="{ 'store-contact__text-action--disabled': !phoneNumber }"
        :disabled="!phoneNumber || Boolean(pendingAction)"
        :loading="pendingAction === 'phone'"
        @tap="callStorePhone"
      >
        拨打 <text aria-hidden="true">›</text>
      </button>
    </view>
    <view class="store-contact__row">
      <view class="store-contact__row-icon" aria-hidden="true">
        <view class="store-contact__icon store-contact__icon--wechat" />
      </view>
      <view class="store-contact__information">
        <text class="store-contact__label">门店微信</text>
        <text class="store-contact__value" selectable>
          {{ wechatContact || STORE_DISPLAY_DEFAULTS.wechat_contact }}
        </text>
      </view>
      <button
        class="store-contact__text-action"
        :class="{ 'store-contact__text-action--disabled': !wechatContact }"
        :disabled="!wechatContact || Boolean(pendingAction)"
        :loading="pendingAction === 'wechat'"
        aria-label="复制微信号"
        @tap="copyStoreText(wechatContact, 'wechat')"
      >
        复制 <text aria-hidden="true">›</text>
      </button>
    </view>
  </view>
</template>

<style scoped>
.store-contact__quick {
  display: flex;
  gap: 12rpx;
}

/* 操作间的防重由事件处理函数检查，原生按钮样式只随自己的状态变化。 */
.store-contact__quick .store-contact__quick-action {
  display: flex;
  min-width: 0;
  min-height: 44px;
  flex: 1;
  align-items: center;
  justify-content: center;
  gap: 8rpx;
  margin: 0;
  padding: 4rpx;
  border: 1px solid rgba(232, 240, 234, 0.18);
  border-radius: var(--radius-button);
  background: rgba(255, 255, 255, 0.06);
  color: #fff6e7;
  font-size: var(--font-size-caption);
  line-height: 1.4;
}

.store-contact__quick .store-contact__quick-action--pressed,
.store-contact__quick .store-contact__quick-action--active {
  background-color: rgba(255, 255, 255, 0.16);
}

.store-contact__quick .store-contact__quick-action.store-contact__quick-action--disabled {
  background-color: transparent;
  color: #acbfbf;
}

.store-contact__icon {
  position: relative;
  display: block;
  flex-shrink: 0;
  border: 1px solid currentColor;
}

.store-contact__icon--phone {
  width: 16rpx;
  height: 25rpx;
  border-radius: 4rpx;
}
.store-contact__icon--phone::after {
  position: absolute;
  right: 3rpx;
  bottom: 3rpx;
  left: 3rpx;
  height: 1px;
  background: currentColor;
  content: '';
}

.store-contact__icon--location {
  width: 20rpx;
  height: 20rpx;
  border-radius: 50% 50% 50% 0;
  transform: translateY(-2rpx) rotate(-45deg);
}
.store-contact__icon--location::after {
  position: absolute;
  inset: 5rpx;
  border-radius: 50%;
  background: currentColor;
  content: '';
}

.store-contact__icon--wechat {
  width: 23rpx;
  height: 19rpx;
  border-radius: 7rpx;
}
.store-contact__icon--wechat::after {
  position: absolute;
  bottom: -5rpx;
  left: 2rpx;
  width: 5rpx;
  height: 5rpx;
  border-left: 1px solid currentColor;
  transform: skewY(-38deg) rotate(25deg);
  content: '';
}

.store-contact__icon--clock {
  width: 24rpx;
  height: 24rpx;
  border-radius: 50%;
}
.store-contact__icon--clock::after {
  position: absolute;
  top: 4rpx;
  left: 9rpx;
  width: 5rpx;
  height: 8rpx;
  border-bottom: 1px solid currentColor;
  border-left: 1px solid currentColor;
  content: '';
}
.store-contact {
  border-top: 1px solid var(--brand-line);
}
.store-contact__row {
  display: flex;
  min-height: 52px;
  align-items: center;
  gap: 16rpx;
  padding: 8rpx 0;
}
.store-contact__row + .store-contact__row {
  border-top: 1px solid var(--brand-line);
}
.store-contact__row-icon {
  display: grid;
  width: 54rpx;
  height: 54rpx;
  flex: 0 0 auto;
  place-items: center;
  border-radius: 14rpx;
  background: var(--brand-soft);
  color: var(--brand-primary);
}
.store-contact__information {
  flex: 1;
  min-width: 0;
}
.store-contact__label {
  display: block;
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
  line-height: 1.4;
}
.store-contact__value {
  display: block;
  margin-top: 4rpx;
  color: var(--brand-text);
  font-size: var(--font-size-body);
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.store-contact__actions {
  display: flex;
  flex: 0 0 auto;
}
.store-contact .store-contact__text-action {
  display: flex;
  min-width: 44px;
  min-height: 44px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: flex-end;
  gap: 5rpx;
  margin: 0;
  padding: 0;
  background: transparent;
  color: var(--brand-primary);
  font-size: var(--font-size-body);
  font-weight: 600;
  line-height: 1.4;
  white-space: nowrap;
}
.store-contact .store-contact__text-action--quiet,
.store-contact .store-contact__text-action--disabled {
  color: var(--brand-muted);
}
.store-contact .store-contact__text-action--disabled {
  opacity: 0.7;
}
.store-contact__hint {
  display: block;
  margin-top: 4rpx;
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
  line-height: 1.4;
}
</style>
