<!-- 注销说明和确认页：先查注销资格，确认后才获取微信临时码并提交。 -->
<script setup>
import { computed, ref, watch } from 'vue';
// #ifdef MP-WEIXIN
import { onHide, onShow, onUnload } from '@dcloudio/uni-app';
import { RequestError } from '../../api/request.js';
import { checkWechatAccountClosure, getWechatLoginCode } from '../../api/wechat-auth.js';
import AppButton from '../../components/common/AppButton.vue';
import { useWechatSession } from '../../stores/wechat-session.js';
// #endif

const sections = [
  {
    id: 'personal-data',
    title: '删除个人资料',
    summary: '清除登录信息、昵称、头像和预约电话。',
    detail: '历史预约中的电话、个人备注和签到码也会清除。头像解绑后，相关文件会清理。',
  },
  {
    id: 'service-history',
    title: '保留服务记录',
    summary: '服务记录将与账号解除关联。',
    detail: '门店保留项目、时间、金额和结果，用于核对及统计。',
  },
  {
    id: 'restriction',
    title: '未到期的预约限制',
    summary: '重新登录后，仍按原时间解除。',
    detail: '仅保留核对同一微信身份所需的标识和原截止时间，标识到期后清理。',
  },
  {
    id: 'open-appointments',
    title: '待处理的预约',
    summary: '先处理预约，或等服务结束满 7 天。',
    detail: '未开始的可在「我的预约」按规则取消，已开始的请联系门店。',
  },
];
const expandedIds = ref([]);

// 每条单独展开，摘要始终可见。
function toggleSection(id) {
  expandedIds.value = expandedIds.value.includes(id)
    ? expandedIds.value.filter((item) => item !== id)
    : [...expandedIds.value, id];
}

// #ifdef MP-WEIXIN
const session = useWechatSession();
const acknowledged = ref(false);
const inProgress = ref('');
const errorMessage = ref('');
const isBusy = computed(() => Boolean(session.busy || inProgress.value));
const blockingBookingCode = 200021;
const dangerColor = '#a03630';
let pageVisible = false;

// 会话更换时，上一位用户的勾选与错误提示失效。
watch(
  () => session.user?.id,
  () => {
    acknowledged.value = false;
    errorMessage.value = '';
  },
);

// 回到页面后保留阅读与勾选状态，下次点击仍读取服务端实时资格。
onShow(() => {
  pageVisible = true;
  if (!session.user && session.hasSession) void session.refresh();
});

// 离开注销页后忽略尚未发出的写请求，已发出的请求仍由会话层收尾。
function hidePage() {
  pageVisible = false;
}
onHide(hidePage);
onUnload(hidePage);

// 记录注销说明是否读过，账户切换后需要重新勾选。
function updateConsent(event) {
  acknowledged.value = event.detail.value.includes('closure-consent');
}

// 注销中的原生弹框共用会话占用状态，避免快捷登录覆盖当前选择。
async function chooseAction(options) {
  session.accountConfirmOpen = true;
  try {
    const answer = await uni.showModal({ cancelText: '暂不注销', ...options });
    return pageVisible && answer.confirm;
  } finally {
    session.accountConfirmOpen = false;
  }
}

// 无论预检或提交发现未结预约，都留在当前页或跳转已有预约列表。
async function showOpenAppointments() {
  const viewBookings = await chooseAction({
    title: '暂时无法注销',
    content:
      '你还有未结单的预约。未开始可在「我的预约」按规则取消，已开始请联系门店。服务结束满 7 天仍未结单，可继续注销。',
    confirmText: '查看预约',
    confirmColor: '#14505d',
  });
  if (viewBookings) uni.navigateTo({ url: '/pages/profile/appointments' });
}

// 用现有快捷登录入口核验本人，登录成功后由用户重新勾选并发起注销。
async function signIn() {
  errorMessage.value = '';
  if (!(await session.continueSignIn()) && pageVisible) {
    errorMessage.value = session.message || '微信登录未完成，请重试。';
  }
}

// 注销已完成后才返回「我的」，跳转失败时保留明确的注销结果。
async function returnAfterClosure() {
  try {
    await uni.switchTab({ url: '/pages/profile/index' });
  } catch {
    if (pageVisible) errorMessage.value = '账号已注销，请返回「我的」。';
  }
}

// 未勾选时只询问同意。已勾选后才预查，再走红字确认、微信重验和注销。
async function continueClosure() {
  const ownerId = session.user?.id;
  if (!ownerId || isBusy.value || session.accountConfirmOpen) return;

  errorMessage.value = '';
  try {
    if (!acknowledged.value) {
      inProgress.value = 'consenting';
      const agreed = await chooseAction({
        title: '请先同意注销说明',
        content: '请阅读并同意注销条件及资料处理方式。同意后，请再次点击「继续注销」。',
        cancelText: '拒绝',
        confirmText: '同意',
        confirmColor: '#14505d',
      });
      if (agreed && session.user?.id === ownerId) acknowledged.value = true;
      return;
    }

    inProgress.value = 'checking';
    const eligibility = await session.runProtectedRequest(checkWechatAccountClosure);
    if (!eligibility || !pageVisible || session.user?.id !== ownerId) return;

    inProgress.value = 'confirming';
    const confirmed = await chooseAction({
      title: '确认注销账号？',
      content: '注销后，原账号及预约历史无法恢复。所有设备将退出登录。',
      confirmText: '确认注销',
      confirmColor: dangerColor,
    });
    if (!confirmed || session.user?.id !== ownerId || session.checkCurrentExpiry()) return;

    inProgress.value = 'verifying';
    const code = await getWechatLoginCode();
    if (!pageVisible || session.user?.id !== ownerId) return;
    inProgress.value = 'submitting';
    if ((await session.closeAccount(code, ownerId)) && pageVisible) {
      await returnAfterClosure();
    }
  } catch (error) {
    if (!pageVisible || session.user?.id !== ownerId) return;
    if (
      error instanceof RequestError &&
      error.statusCode === 409 &&
      error.code === blockingBookingCode
    ) {
      try {
        await showOpenAppointments();
      } catch {
        errorMessage.value = '你还有未结单的预约，请前往「我的预约」查看。';
      }
    } else if (inProgress.value === 'verifying') {
      errorMessage.value = '暂时无法验证当前微信身份，请重试。';
    } else if (
      inProgress.value === 'submitting' &&
      error instanceof RequestError &&
      error.statusCode === null
    ) {
      errorMessage.value = '暂时无法确认注销结果，请重新检查后再试。';
    } else {
      errorMessage.value =
        error instanceof RequestError ? error.message : '暂时无法继续注销，请重试。';
    }
  } finally {
    inProgress.value = '';
  }
}
// #endif
</script>

<template>
  <view class="closure">
    <scroll-view class="closure__scroll" scroll-y :show-scrollbar="false">
      <view class="page-shell closure__content">
        <view class="closure__warning">
          <image
            class="closure__warning-icon"
            src="/static/icons/warning-outline.png"
            mode="aspectFit"
            aria-hidden="true"
          />
          <text class="closure__heading">注销后，原账号无法恢复</text>
        </view>
        <text class="closure__intro">
          所有设备将退出登录。再次登录会创建新账号，原预约历史也无法恢复。
        </text>

        <view class="closure__list">
          <view v-for="section in sections" :key="section.id" class="closure__item">
            <button
              class="closure__row"
              hover-class="closure__row--hover"
              :aria-expanded="expandedIds.includes(section.id)"
              @tap="toggleSection(section.id)"
            >
              <view class="closure__copy">
                <text class="closure__label">{{ section.title }}</text>
                <text class="closure__summary">{{ section.summary }}</text>
              </view>
              <view
                class="closure__chevron"
                :class="{ 'closure__chevron--open': expandedIds.includes(section.id) }"
                aria-hidden="true"
              />
            </button>
            <text v-if="expandedIds.includes(section.id)" class="closure__detail">
              {{ section.detail }}
            </text>
          </view>
        </view>
      </view>
    </scroll-view>

    <view class="closure__footer">
      <view class="closure__actions">
        <!-- #ifdef MP-WEIXIN -->
        <text v-if="errorMessage" class="closure__error" role="alert">{{ errorMessage }}</text>
        <template v-if="session.user">
          <checkbox-group @change="updateConsent">
            <label class="closure__consent">
              <checkbox
                class="closure__checkbox"
                value="closure-consent"
                :checked="acknowledged"
                :disabled="isBusy"
                color="#14505d"
              />
              <text>我已了解注销条件及资料处理方式</text>
            </label>
          </checkbox-group>
          <button
            class="closure__continue"
            :class="{ 'closure__continue--disabled': isBusy }"
            :disabled="isBusy"
            :aria-busy="Boolean(inProgress)"
            hover-class="closure__continue--hover"
            @tap="continueClosure"
          >
            {{
              inProgress === 'submitting'
                ? '正在注销…'
                : inProgress === 'checking'
                  ? '正在核对…'
                  : '继续注销'
            }}
          </button>
        </template>
        <AppButton v-else :loading="Boolean(session.busy)" @tap="signIn">
          {{ session.hasSession ? '重新读取本人资料' : '微信登录后继续' }}
        </AppButton>
        <!-- #endif -->
        <!-- #ifndef MP-WEIXIN -->
        <text class="closure__summary">请在微信小程序中登录并注销账号。</text>
        <!-- #endif -->
      </view>
    </view>
  </view>
</template>

<style scoped>
.closure {
  display: flex;
  height: calc(100vh - var(--window-top, 0px));
  flex-direction: column;
  background: var(--brand-catalog-bg);
  color: #171d1e;
}

.closure__scroll {
  height: 0;
  flex: 1;
}

.closure__content {
  padding-top: 30rpx;
  padding-bottom: 32rpx;
}

.closure__heading,
.closure__intro,
.closure__label,
.closure__summary,
.closure__detail,
.closure__error {
  display: block;
  overflow-wrap: anywhere;
}

.closure__warning {
  display: flex;
  align-items: center;
  gap: 12rpx;
}

.closure__warning-icon {
  width: 36rpx;
  height: 36rpx;
  flex: none;
}

.closure__heading {
  min-width: 0;
  font-size: var(--font-size-emphasis);
  font-weight: 600;
  line-height: 1.4;
}

.closure__intro,
.closure__summary,
.closure__detail {
  color: #475353;
  font-size: var(--font-size-body);
  line-height: 1.6;
}

.closure__intro {
  margin: 10rpx 0 28rpx;
}

.closure__list {
  overflow: hidden;
  border-radius: var(--radius-card);
  background: #fffefa;
}

.closure__item + .closure__item {
  border-top: 1px solid var(--brand-line);
}

.closure__row {
  display: flex;
  width: 100%;
  min-height: 46px;
  align-items: center;
  justify-content: space-between;
  gap: 20rpx;
  margin: 0;
  padding: 22rpx 26rpx;
  border-radius: 0;
  background: transparent;
  color: #171d1e;
  font-family: inherit;
  font-size: var(--font-size-body);
  line-height: 1.5;
  text-align: left;
}

.closure__row--hover {
  background: var(--brand-soft);
}

.closure__copy {
  min-width: 0;
}

.closure__label {
  margin-bottom: 4rpx;
  font-weight: 600;
  line-height: 1.4;
}

.closure__chevron {
  width: 12rpx;
  height: 12rpx;
  flex: 0 0 12rpx;
  margin-right: 4rpx;
  transform: translateY(-2rpx) rotate(45deg);
  border-right: 1.5px solid var(--brand-primary);
  border-bottom: 1.5px solid var(--brand-primary);
}

.closure__chevron--open {
  transform: translateY(2rpx) rotate(225deg);
}

.closure__detail {
  padding: 0 26rpx 20rpx;
}

.closure__footer {
  flex: none;
  padding: 12rpx 0 calc(14rpx + env(safe-area-inset-bottom));
  border-top: 1px solid var(--brand-line);
}

.closure__actions {
  width: 100%;
  max-width: 600px;
  margin: 0 auto;
  padding: 0 var(--page-gutter);
}

.closure__consent {
  display: flex;
  min-height: 44px;
  align-items: center;
  gap: 8rpx;
  color: #171d1e;
  font-size: var(--font-size-body);
  line-height: 1.45;
}

.closure__checkbox {
  flex: none;
}

.closure__error {
  margin-bottom: 10rpx;
  color: #8f3029;
  font-size: var(--font-size-caption);
}

.closure__continue {
  display: flex;
  min-height: 44px;
  align-items: center;
  justify-content: center;
  margin: 0;
  padding: 12rpx;
  border-radius: var(--radius-button);
  background: #a03630;
  color: #fff;
  font-family: inherit;
  font-size: var(--font-size-body);
  font-weight: 600;
  line-height: 1.4;
}

.closure__continue--hover {
  opacity: 0.85;
}

.closure__continue.closure__continue--disabled {
  background: var(--brand-danger-disabled-background);
  color: var(--brand-danger-disabled-text);
  box-shadow: inset 0 0 0 1px var(--brand-danger-disabled-outline);
}
</style>
