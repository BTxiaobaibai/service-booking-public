<!-- 个人资料页：单行编辑昵称和联系电话，复用本人资料保存。 -->
<script setup>
import { computed, onUnmounted, ref, watch } from 'vue';
import { onShow } from '@dcloudio/uni-app';
import ProfileAvatar from '../../components/business/ProfileAvatar.vue';
import ProfileTextDialog from '../../components/common/ProfileTextDialog.vue';
import { bookingPhoneError } from '../../utils/booking.js';
import AppButton from '../../components/common/AppButton.vue';
import PageState from '../../components/common/PageState.vue';
import { useWechatSession } from '../../stores/wechat-session.js';

defineOptions({ name: 'ProfileSettings' });

const session = useWechatSession();
const sheetClosing = ref(false);
const editorMode = ref('');
const editorClosing = ref(false);
const editorAutoFocus = ref(false);
const editorDraft = ref('');
const editorError = ref('');
const avatarPath = ref('');
const avatarChoiceCoolingDown = ref(false);
const avatarNeedsCheck = ref(false);
const feedback = ref('');
const busy = computed(() => Boolean(session.busy));
const editorIsPhone = computed(() => editorMode.value === 'phone');
let editorNicknameType = 'text';
// #ifdef MP-WEIXIN
editorNicknameType = 'nickname';
// #endif
const editorUsesWechatNickname = computed(
  () => editorMode.value === 'name' && editorNicknameType === 'nickname',
);
const sheetExitMs = 200;
const editorExitMs = 120;
const avatarChoiceCooldownMs = 600;
let avatarChoiceTimer;
let avatarChoiceOwnerId = null;
let sheetExitTimer;
let editorExitTimer;
let draftOwnerId = null;
let latestNicknameText = null;

// 进入受保护页面时检查已核验令牌，直达页面才需要读取本人身份。
onShow(() => {
  // #ifdef MP-WEIXIN
  if (session.user) session.checkCurrentExpiry();
  else session.refresh();
  // #endif
});

// 面板彻底关闭后释放临时头像和反馈。
function resetSheet() {
  avatarPath.value = '';
  avatarNeedsCheck.value = false;
  draftOwnerId = null;
  feedback.value = '';
  sheetClosing.value = false;
}

// 关闭头像预览时播放退场动画。
function closeSheet() {
  if (!avatarPath.value || busy.value || sheetClosing.value) return;
  sheetClosing.value = true;
  sheetExitTimer = setTimeout(resetSheet, sheetExitMs);
}

// 微信选择器自行打开。短暂禁用后续点击，取消没回调也可以恢复入口。
function startAvatarChoice() {
  if (!session.user || busy.value || avatarChoiceCoolingDown.value) return;
  if (avatarPath.value || editorMode.value) return;
  avatarChoiceOwnerId = session.user.id;
  avatarChoiceCoolingDown.value = true;
  avatarChoiceTimer = setTimeout(stopAvatarCooldown, avatarChoiceCooldownMs);
}

// 选择已有结果或节流时间结束时释放按钮。
function stopAvatarCooldown() {
  clearTimeout(avatarChoiceTimer);
  avatarChoiceCoolingDown.value = false;
}

// 页面销毁时清理节流和弹框退场计时。
onUnmounted(() => {
  stopAvatarCooldown();
  clearTimeout(sheetExitTimer);
  clearTimeout(editorExitTimer);
});

// 原生选择器返回临时路径后打开预览。保留主动取消和重复拉起时的原选择流程。
function onWechatAvatar(event) {
  const userId = session.user?.id;
  if (
    !userId ||
    userId !== avatarChoiceOwnerId ||
    busy.value ||
    avatarPath.value ||
    editorMode.value
  )
    return;

  const { avatarUrl, errMsg } = event.detail || {};
  if (typeof avatarUrl !== 'string' || !avatarUrl) {
    if (typeof errMsg === 'string' && /cancel/i.test(errMsg)) stopAvatarCooldown();
    else if (
      typeof errMsg === 'string' &&
      /fail/i.test(errMsg) &&
      !/already|in progress|previous|正在进行/i.test(errMsg)
    ) {
      stopAvatarCooldown();
      uni.showToast({ title: '暂时无法打开头像选择，请重试', icon: 'none', duration: 1500 });
    }
    return;
  }

  stopAvatarCooldown();
  avatarChoiceOwnerId = null;
  feedback.value = '';
  draftOwnerId = userId;
  avatarPath.value = avatarUrl;
}

// 昵称和预约电话共用单行编辑弹框。
function openEditor(mode) {
  if (busy.value || avatarPath.value || editorMode.value || !session.user) return;
  draftOwnerId = session.user.id;
  editorDraft.value = mode === 'name' ? session.user.display_name || '' : '';
  editorAutoFocus.value = true;
  editorMode.value = mode;
}

// 退出时先结束编辑，保留遮罩直至退场完成，防止点透资料行。
function closeEditor() {
  if (!editorMode.value || editorClosing.value) return;
  editorClosing.value = true;
  editorAutoFocus.value = false;
  editorExitTimer = setTimeout(resetEditor, editorExitMs);
}

// 取消或成功提交编辑，释放此页面保存的草稿。
function resetEditor() {
  draftOwnerId = null;
  latestNicknameText = null;
  editorMode.value = '';
  editorDraft.value = '';
  editorError.value = '';
  editorAutoFocus.value = false;
  editorClosing.value = false;
}

// 同一账号恢复头像预览前，核对微信临时文件仍可读取。
function restoreAvatarPreview(path, ownerId) {
  // #ifdef MP-WEIXIN
  function onChecked(readable) {
    if (session.user?.id !== ownerId || avatarPath.value !== path) return;
    if (!readable) {
      resetSheet();
      uni.showToast({ title: '头像文件已失效，请重新选择。', icon: 'none' });
      return;
    }
    avatarNeedsCheck.value = false;
  }

  try {
    uni.getFileSystemManager().access({
      path,
      success: () => onChecked(true),
      fail: () => onChecked(false),
    });
  } catch {
    onChecked(false);
  }
  // #endif
  // #ifndef MP-WEIXIN
  if (session.user?.id === ownerId && avatarPath.value === path) avatarNeedsCheck.value = false;
  // #endif
}

// 只有登录失效可暂存草稿，同一账号重新核验后才恢复。
watch([() => session.user?.id, () => session.sessionEndReason], ([userId, reason]) => {
  if (userId !== avatarChoiceOwnerId) {
    avatarChoiceOwnerId = null;
    stopAvatarCooldown();
  }
  if (draftOwnerId === null) return;
  if (userId == null && reason === 'expired') {
    if (editorUsesWechatNickname.value && latestNicknameText !== null) {
      editorDraft.value = latestNicknameText;
    }
    editorAutoFocus.value = false;
    editorError.value = '';
    feedback.value = '';
    avatarNeedsCheck.value = Boolean(avatarPath.value);
  } else if (userId !== draftOwnerId) {
    clearTimeout(sheetExitTimer);
    clearTimeout(editorExitTimer);
    resetEditor();
    resetSheet();
  } else if (avatarNeedsCheck.value) {
    restoreAvatarPreview(avatarPath.value, userId);
  }
});

// 手填使用输入事件更新草稿，微信原生昵称在表单提交时取值。
function updateEditorDraft(event) {
  if (!editorMode.value || editorClosing.value || busy.value) return;
  const value = event.detail?.value;
  if (typeof value !== 'string') return;
  if (editorUsesWechatNickname.value) {
    latestNicknameText = value;
    editorError.value = '';
  } else if (value !== editorDraft.value) {
    editorDraft.value = value;
    editorError.value = '';
  }
}

// 昵称按字符数校验，预约电话按手机号格式校验。
function validationMessage(field, value) {
  if (field === 'booking_phone') return bookingPhoneError(value);
  if (field === 'display_name' && (!value || Array.from(value).length > 50)) {
    return '请输入 1～50 个字符的昵称。';
  }
  return '';
}

// 微信昵称读取原生表单值，其他编辑读取草稿，校验后统一保存。
async function confirmEditor(event) {
  if (!editorMode.value || editorClosing.value || busy.value) return;
  const mode = editorMode.value;
  const field = editorIsPhone.value ? 'booking_phone' : 'display_name';
  if (editorUsesWechatNickname.value) {
    const submitted = event?.detail?.value?.display_name;
    // 微信清空输入时按空值提示，避免把旧昵称当成已确认的候选。
    editorDraft.value = typeof submitted === 'string' ? submitted : '';
    latestNicknameText = editorDraft.value;
  }
  const value = editorDraft.value.trim();
  editorError.value = validationMessage(field, value);
  if (!editorError.value) {
    const saved = await saveProfile(field, value);
    if (editorClosing.value || editorMode.value !== mode || !session.user) return;
    if (saved) {
      closeEditor();
      return;
    }
    editorError.value = session.message || '暂时无法保存，请重试。';
  }
}

// 头像预览确认后使用与相册上传相同的保存逻辑。
async function saveAvatar() {
  if (busy.value || sheetClosing.value || !avatarPath.value) return;
  feedback.value = '';
  if (await saveProfile('avatar', avatarPath.value)) closeSheet();
  else if (session.user) feedback.value = session.message || '暂时无法保存，请重试。';
}

// 保存成功后会话同步已更新的资料，并显示统一反馈。
async function saveProfile(field, value) {
  if (!(await session.saveProfile(field, value))) return false;
  uni.showToast({ title: field === 'avatar' ? '头像已更新' : '已保存', icon: 'success' });
  return true;
}
</script>

<template>
  <view class="page-shell settings">
    <PageState
      :loading="!session.user && (session.busy === 'check' || session.busy === 'login')"
      :error-message="!session.user && session.hasSession ? session.message : ''"
      :empty="!session.user"
      :empty-message="session.message || '请返回「我的」登录后查看个人资料。'"
      @retry="session.refresh()"
    >
      <view v-if="session.user" class="settings__body">
        <view class="settings__panel" aria-label="个人资料">
          <button
            class="settings__row settings__row--avatar"
            open-type="chooseAvatar"
            :disabled="avatarChoiceCoolingDown || busy || Boolean(avatarPath || editorMode)"
            hover-class="settings__row--pressed"
            hover-stop-propagation
            @tap="startAvatarChoice"
            @chooseavatar="onWechatAvatar"
          >
            <text class="settings__label">头像</text>
            <view class="settings__avatar"><ProfileAvatar :avatar="session.user.avatar" /></view>
            <text class="settings__chevron" aria-hidden="true">›</text>
          </button>
          <button
            class="settings__row"
            hover-class="settings__row--pressed"
            hover-stop-propagation
            @tap.stop="openEditor('name')"
          >
            <text class="settings__label">昵称</text>
            <text class="settings__value">{{ session.user.display_name || '未设置' }}</text>
            <text class="settings__chevron" aria-hidden="true">›</text>
          </button>
          <button
            class="settings__row"
            hover-class="settings__row--pressed"
            hover-stop-propagation
            @tap.stop="openEditor('phone')"
          >
            <text class="settings__label">预约联系电话</text>
            <text class="settings__value">{{ session.user.booking_phone_masked || '未设置' }}</text>
            <text class="settings__chevron" aria-hidden="true">›</text>
          </button>
        </view>
        <text class="settings__note">新号码用于之后的预约，已有预约保留原号码。</text>

        <view
          v-if="avatarPath && !avatarNeedsCheck"
          class="settings__overlay"
          :class="{ 'settings__overlay--closing': sheetClosing }"
        >
          <view class="settings__backdrop" aria-hidden="true" @tap.stop="closeSheet" />
          <view class="settings__sheet" role="dialog" aria-modal="true" aria-label="确认新头像">
            <view class="settings__sheet-head">
              <text class="settings__title">确认新头像</text>
              <button
                class="settings__close"
                :disabled="busy"
                hover-class="settings__row--pressed"
                @tap.stop="closeSheet"
              >
                取消
              </button>
            </view>

            <view class="settings__preview"><ProfileAvatar :local-path="avatarPath" /></view>
            <text v-if="feedback" class="settings__feedback" role="alert">{{ feedback }}</text>
            <button
              class="settings__save"
              :class="{ 'settings__save--disabled': busy }"
              :disabled="busy"
              :loading="busy"
              hover-class="settings__confirm--pressed"
              @tap.stop="saveAvatar"
            >
              保存头像
            </button>
          </view>
        </view>

        <ProfileTextDialog
          v-if="editorMode"
          :label="editorIsPhone ? '预约联系电话' : '昵称'"
          :placeholder="editorIsPhone ? '输入 11 位手机号' : '输入昵称'"
          :type="editorIsPhone ? 'tel' : editorNicknameType"
          :draft="editorDraft"
          :error="editorError"
          :busy="busy"
          :closing="editorClosing"
          :auto-focus="editorAutoFocus"
          @close="closeEditor"
          @change="updateEditorDraft"
          @confirm="confirmEditor"
        />
      </view>
    </PageState>
    <!-- #ifdef MP-WEIXIN -->
    <view
      v-if="
        !session.user &&
        !session.hasSession &&
        !session.busy &&
        session.sessionEndReason !== 'unavailable'
      "
      class="settings__access"
    >
      <AppButton @tap="session.continueSignIn()">微信一键登录</AppButton>
    </view>
    <!-- #endif -->
  </view>
</template>

<style scoped>
.settings {
  padding-top: 28rpx;
}

.settings__access {
  width: 240rpx;
  margin: -12rpx auto 0;
}

.settings__panel {
  overflow: hidden;
  border: 1px solid var(--brand-line);
  border-radius: var(--radius-card);
  background: #fff;
}

.settings__row {
  position: relative;
  display: flex;
  width: 100%;
  min-height: 48px;
  align-items: center;
  gap: 16rpx;
  margin: 0;
  padding: 16rpx 26rpx;
  border-radius: 0;
  background: transparent;
  color: var(--brand-text);
  font-size: var(--font-size-body);
  text-align: left;
  line-height: 1.5;
}

.settings__row + .settings__row::before {
  position: absolute;
  top: 0;
  right: 26rpx;
  left: 26rpx;
  border-top: 1px solid var(--brand-line);
  content: '';
}

.settings__row--pressed {
  background: var(--brand-soft);
}

.settings__row--avatar {
  min-height: 64px;
}

.settings__label,
.settings__chevron {
  flex-shrink: 0;
}

.settings__avatar {
  width: 84rpx;
  height: 84rpx;
  flex-shrink: 0;
  margin-left: auto;
}

.settings__value {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  color: var(--brand-muted);
  text-align: right;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.settings__chevron {
  color: var(--brand-muted);
  font-size: var(--font-size-section-title);
  line-height: 1;
}

.settings__note,
.settings__feedback {
  display: block;
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
  line-height: 1.65;
}

.settings__note {
  margin: 20rpx 8rpx 0;
}

.settings__overlay {
  position: fixed;
  z-index: 20;
  inset: 0;
  display: flex;
  align-items: flex-end;
  justify-content: center;
}

.settings__backdrop {
  position: absolute;
  inset: 0;
  background: rgba(9, 47, 59, 0.38);
  animation: settings-mask-in 150ms ease-out both;
}

.settings__sheet {
  position: relative;
  width: 100%;
  max-width: 600px;
  max-height: 78%;
  overflow-y: auto;
  padding: 18rpx 32rpx calc(30rpx + env(safe-area-inset-bottom));
  border-radius: 32rpx 32rpx 0 0;
  background: var(--brand-catalog-bg);
  animation: settings-sheet-in 300ms ease-out both;
}

.settings__overlay--closing .settings__backdrop {
  animation: settings-mask-in 200ms ease-in reverse both;
}

.settings__overlay--closing .settings__sheet {
  pointer-events: none;
  animation: settings-sheet-out 200ms ease-in both;
}

@keyframes settings-mask-in {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}

@keyframes settings-sheet-in {
  from {
    transform: translateY(100%);
  }
  to {
    transform: none;
  }
}

@keyframes settings-sheet-out {
  from {
    transform: none;
  }
  to {
    transform: translateY(100%);
  }
}

@media (prefers-reduced-motion: reduce) {
  .settings__backdrop,
  .settings__sheet,
  .settings__overlay--closing .settings__backdrop,
  .settings__overlay--closing .settings__sheet {
    animation: none;
  }
}

.settings__sheet-head {
  display: flex;
  min-height: 48px;
  align-items: center;
  justify-content: space-between;
  gap: 20rpx;
  margin-bottom: 10rpx;
}

.settings__title {
  color: var(--brand-deep);
  font-size: var(--font-size-emphasis);
  font-weight: 600;
}

.settings__close {
  display: flex;
  flex-shrink: 0;
  min-height: 44px;
  align-items: center;
  justify-content: center;
  margin: 0;
  padding: 12rpx;
  background: transparent;
  color: var(--brand-muted);
  font-size: var(--font-size-body);
  line-height: 1.5;
}

.settings__preview {
  width: 168rpx;
  height: 168rpx;
  margin: 18rpx auto 30rpx;
}

.settings__save.settings__confirm--pressed {
  opacity: 0.8;
}

.settings__feedback {
  margin-top: 16rpx;
  color: #a04445;
}

.settings__save {
  display: flex;
  min-height: 44px;
  align-items: center;
  justify-content: center;
  margin: 24rpx 0 0;
  padding: 18rpx 28rpx;
  border-radius: var(--radius-button);
  background: var(--brand-primary);
  color: #fff;
  font-size: var(--font-size-body);
  line-height: 1.5;
}

.settings__save.settings__save--disabled {
  background: var(--brand-disabled);
  color: var(--brand-disabled-text);
  box-shadow: inset 0 0 0 1px var(--brand-button-outline);
}

.settings__row,
.settings__close,
.settings__sheet,
.settings__save {
  box-sizing: border-box;
}
</style>
