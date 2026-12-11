<!-- 提前解除限制页：查询有效限制、核对顾客并解除指定记录。 -->
<script setup>
import { computed, nextTick, ref, shallowRef, watch } from 'vue';
import { onHide, onShow, onUnload } from '@dcloudio/uni-app';
import {
  listActiveBookingRestrictions,
  releaseStaffBookingRestriction,
} from '../../api/staff-bookings.js';
import StaffBookingReasonField from '../../components/business/StaffBookingReasonField.vue';
import AppBottomSheet from '../../components/common/AppBottomSheet.vue';
import AppButton from '../../components/common/AppButton.vue';
import PageState from '../../components/common/PageState.vue';
import { useWechatSession } from '../../stores/wechat-session.js';
import { formatBookingZoneTime } from '../../utils/booking.js';
import { isBookingStaff } from '../../utils/staff-booking.js';

defineOptions({ name: 'StaffBookingRestrictions' });

const session = useWechatSession();
const staffId = computed(() => (isBookingStaff(session.user) ? session.user.id : null));
const denied = ref(false);
const limit = 20;
const rows = shallowRef([]);
const selected = shallowRef(null);
const editorSheet = ref(null);
const confirming = ref(false);
const keyboardHeight = ref(0);
const offset = ref(0);
const total = ref(0);
const loading = ref(false);
const saving = ref(false);
const loaded = ref(false);
const listError = ref('');
const actionError = ref('');
const reason = ref('');
const keyword = ref('');
const appliedKeyword = ref('');
const hasMore = computed(() => offset.value < total.value);
let queryVersion = 0;
let visible = false;
let listeningForKeyboard = false;

// 显示页面时核验当前账号。首次恢复角色后的读取由账号监听触发。
onShow(async () => {
  visible = true;
  denied.value = false;
  listenForKeyboard();
  const version = queryVersion;
  await session.refresh();
  if (visible && version === queryVersion && staffId.value && !selected.value) void loadPage();
});

// 离开页面后丢弃迟到的读写回包，避免界面或提示被旧状态修改。
function leavePage() {
  visible = false;
  queryVersion++;
  loading.value = false;
  saving.value = false;
  clearEditor();
  if (listeningForKeyboard) {
    uni.offKeyboardHeightChange(handleKeyboardChange);
    listeningForKeyboard = false;
  }
}

onHide(leavePage);
onUnload(leavePage);

// 换号与撤权时清除旧顾客信息和查询条件。
function clearPage() {
  queryVersion++;
  rows.value = [];
  offset.value = 0;
  total.value = 0;
  loading.value = false;
  saving.value = false;
  loaded.value = false;
  listError.value = '';
  clearEditor();
  keyword.value = '';
  appliedKeyword.value = '';
}

watch(staffId, (id) => {
  clearPage();
  denied.value = false;
  if (visible && id) void loadPage();
});

// 服务端已拒绝当前运营权限时，先清掉本页数据再复核会话。
function denyAccess() {
  clearPage();
  denied.value = true;
  void session.refresh();
}

// 昵称为空时用账号编号核对限制归属。
function customer(row) {
  return row.display_name?.trim() || '顾客 #' + row.user_id;
}

// 显示触发限制的违规类别。
function source(row) {
  return row.source_type === 'late_cancel' ? '临期取消' : '爽约';
}

// 到期时间统一按门店时区展示。
function expiry(row) {
  return formatBookingZoneTime(Date.parse(row.expires_at));
}

// 保留已经加载的页，更换搜索条件或解除后从第一页重读。
async function loadPage(append = false) {
  if (
    !visible ||
    !staffId.value ||
    denied.value ||
    selected.value ||
    (append && (loading.value || !hasMore.value))
  )
    return;

  const version = ++queryVersion;
  const pageOffset = append ? offset.value : 0;
  loading.value = true;
  listError.value = '';
  if (!append) {
    rows.value = [];
    offset.value = 0;
    total.value = 0;
    loaded.value = false;
  }
  try {
    const result = await session.runProtectedRequest((token) =>
      listActiveBookingRestrictions(
        { offset: pageOffset, limit, keyword: appliedKeyword.value },
        token,
      ),
    );
    if (version !== queryVersion) return;
    if (!result) {
      listError.value = '请确认登录状态后重试。';
      return;
    }
    rows.value = append
      ? [...new Map([...rows.value, ...result.items].map((row) => [row.id, row])).values()]
      : result.items;
    offset.value = result.items.length ? pageOffset + result.items.length : result.total;
    total.value = result.total;
    loaded.value = true;
  } catch (failure) {
    if (version !== queryVersion) return;
    if (failure?.code === 200006) denyAccess();
    else listError.value = failure?.message || '暂时无法查询限制，请重试。';
  } finally {
    if (version === queryVersion) loading.value = false;
  }
}

// 页面自然滚动，切换内容时回到顶部避免停在旧列表的滚动位置。
function scrollToTop() {
  void nextTick(() => {
    if (visible) uni.pageScrollTo({ scrollTop: 0, duration: 0 });
  });
}

// 点击搜索或键盘搜索后重查第一页。
function applySearch(value = keyword.value) {
  const next = value.trim();
  if (selected.value || (loading.value && next === appliedKeyword.value)) return;
  keyword.value = next;
  appliedKeyword.value = next;
  uni.hideKeyboard?.();
  scrollToTop();
  void loadPage();
}

// 用系统事件补齐手动收起键盘的高度回报，退页时只移除本页监听。
function listenForKeyboard() {
  if (
    listeningForKeyboard ||
    typeof uni.onKeyboardHeightChange !== 'function' ||
    typeof uni.offKeyboardHeightChange !== 'function'
  )
    return;
  uni.onKeyboardHeightChange(handleKeyboardChange);
  listeningForKeyboard = true;
}

// 系统事件只补齐收起，抬升高度由原因输入框上报。
function handleKeyboardChange(event) {
  if (event?.height === 0) updateKeyboardHeight(0);
}

// 只在原因卡打开期间响应高度变化，避免搜索框的回报残留。
function updateKeyboardHeight(height) {
  if (!visible || !selected.value || confirming.value || editorSheet.value?.closing) return;
  if (Number.isFinite(height) && height >= 0) keyboardHeight.value = height;
}

// 等列表稳定后才打开原因卡，列表和搜索保留在背景。
function selectRow(row) {
  if (!visible || loading.value || saving.value || selected.value) return;
  uni.hideKeyboard?.();
  keyboardHeight.value = 0;
  selected.value = row;
}

// 保留当前输入，清除上次提交的错误提示。
function editReason(value) {
  reason.value = value;
  actionError.value = '';
}

// 取消或完成后收掉原因卡，下一条重新填写。
function clearEditor() {
  keyboardHeight.value = 0;
  confirming.value = false;
  selected.value = null;
  reason.value = '';
  actionError.value = '';
}

// 解除完成或记录不存在时，按原搜索条件重新查询。
function reloadAfterRelease() {
  clearEditor();
  saving.value = false;
  scrollToTop();
  void loadPage();
}

// 以上一步核对的限制编号提交，过期或别人已操作时刷新列表。
async function confirmRelease(value) {
  const row = selected.value;
  if (
    !row ||
    saving.value ||
    editorSheet.value?.closing ||
    !visible ||
    !staffId.value ||
    denied.value
  )
    return;
  const version = queryVersion;
  reason.value = value;
  saving.value = true;
  actionError.value = '';
  try {
    uni.hideKeyboard?.();
    keyboardHeight.value = 0;
    confirming.value = true;
    // 等原因卡卸载再显示原生确认框，避免两层弹框同时出现。
    await nextTick();
    if (version !== queryVersion) return;
    const choice = await uni.showModal({
      title: '确认提前解除？',
      content: customer(row) + '可重新预约，已有违规次数保留。',
      cancelText: '返回修改',
      confirmText: '确认解除',
    });
    if (!choice.confirm || version !== queryVersion) return;
    const result = await session.runProtectedRequest((token) =>
      releaseStaffBookingRestriction(row.id, value.trim(), token),
    );
    if (!result || version !== queryVersion) return;
    uni.showToast({
      title: result.released_at ? '限制已解除' : '该限制已到期或当前不可操作',
      icon: result.released_at ? 'success' : 'none',
      duration: 1500,
    });
    reloadAfterRelease();
  } catch (failure) {
    if (version !== queryVersion) return;
    const message = failure?.message || '暂时无法解除限制，请重试。';
    if (failure?.code === 200006) denyAccess();
    else if (failure?.code === 500026) {
      uni.showToast({ title: message, icon: 'none' });
      reloadAfterRelease();
    } else {
      actionError.value = message;
    }
  } finally {
    if (version === queryVersion) {
      saving.value = false;
      confirming.value = false;
    }
  }
}
</script>

<template>
  <view class="page-shell page-shell--flush restriction">
    <PageState
      v-if="!staffId || denied"
      :loading="Boolean(session.busy) && !denied"
      :empty="true"
      empty-message="请使用具有运营权限的微信账号。"
    />
    <template v-else>
      <view class="restriction__search">
        <input
          v-model="keyword"
          class="restriction__search-input"
          placeholder="搜索昵称或顾客编号"
          aria-label="搜索昵称或顾客编号"
          confirm-type="search"
          :maxlength="50"
          :disabled="Boolean(selected)"
          @confirm="applySearch($event.detail.value)"
        />
        <button
          v-if="keyword || appliedKeyword"
          class="restriction__search-button"
          @tap.stop="applySearch('')"
        >
          清空
        </button>
        <button
          class="restriction__search-button restriction__search-button--primary"
          @tap.stop="applySearch()"
        >
          搜索
        </button>
      </view>
      <PageState
        :loading="loading && !loaded"
        :error-message="rows.length ? '' : listError"
        :empty="loaded && !rows.length"
        :empty-message="appliedKeyword ? '未找到匹配的有效预约限制。' : '当前没有有效的预约限制。'"
        @retry="loadPage()"
      >
        <view class="restriction__content">
          <button
            v-for="row in rows"
            :key="row.id"
            class="restriction__row"
            :disabled="loading"
            @tap.stop="selectRow(row)"
          >
            <view class="restriction__information">
              <view class="restriction__identity">
                <text class="restriction__name">{{ customer(row) }}</text>
                <text v-if="row.booking_phone_masked" class="restriction__meta">
                  {{ row.booking_phone_masked }}
                </text>
              </view>
              <text class="restriction__meta">{{ source(row) }} · {{ expiry(row) }} 到期</text>
            </view>
            <text aria-hidden="true" class="restriction__arrow">›</text>
          </button>
          <text v-if="listError" class="restriction__error" role="alert">{{ listError }}</text>
          <AppButton
            v-if="hasMore || listError"
            class="restriction__more"
            :loading="loading"
            @tap="loadPage(true)"
          >
            {{ listError ? '重试' : '加载更多' }}
          </AppButton>
        </view>
      </PageState>
    </template>
    <AppBottomSheet
      v-if="staffId && !denied && selected && !confirming"
      ref="editorSheet"
      title="填写解除原因"
      close-label="×"
      :busy="saving"
      :bottom-inset="keyboardHeight"
      fit-keyboard
      @close="clearEditor"
    >
      <view class="restriction__sheet-customer">
        <text class="restriction__name">
          {{ customer(selected)
          }}{{ selected.display_name?.trim() ? ' · 顾客 #' + selected.user_id : '' }}
        </text>
        <text class="restriction__meta">{{ source(selected) }} · {{ expiry(selected) }} 到期</text>
      </view>
      <StaffBookingReasonField
        :model-value="reason"
        label="解除原因"
        :busy="saving"
        :ready="!editorSheet?.closing"
        :error="actionError"
        show-cancel
        @update:model-value="editReason"
        @cancel="editorSheet?.dismiss()"
        @keyboard="updateKeyboardHeight"
        @confirm="confirmRelease"
      />
    </AppBottomSheet>
  </view>
</template>

<style scoped>
.restriction {
  background: #faf8f2;
}
.restriction__content {
  padding: 16rpx 32rpx;
  font-size: var(--font-size-body);
}
.restriction__row {
  display: flex;
  width: 100%;
  min-height: 60px;
  align-items: center;
  justify-content: space-between;
  gap: 12rpx;
  margin: 0;
  padding: 14rpx 0;
  border-bottom: 1px solid var(--brand-line);
  border-radius: 0;
  background: transparent;
  color: inherit;
  font-size: var(--font-size-body);
  line-height: 1.5;
  text-align: left;
}
.restriction__row::after,
.restriction__search-button::after {
  border: 0;
}
.restriction__information {
  min-width: 0;
}
.restriction__identity {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4rpx 16rpx;
}
.restriction__name,
.restriction__meta,
.restriction__error {
  display: block;
  overflow-wrap: anywhere;
}
.restriction__name {
  font-weight: 650;
}
.restriction__meta {
  color: var(--brand-muted);
}
.restriction__meta {
  font-size: var(--font-size-caption);
}
.restriction__arrow {
  flex-shrink: 0;
  color: var(--brand-primary);
}
.restriction__sheet-customer {
  margin: 0 32rpx 10rpx;
  padding: 0 0 16rpx;
  border-bottom: 1px solid var(--brand-line);
}
.restriction__error,
.restriction__more {
  margin-top: 16rpx;
}
.restriction__error {
  color: #8b352e;
}
.restriction__search {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 8rpx;
  padding: 22rpx 32rpx 6rpx;
}
.restriction__search-input,
.restriction__search-button {
  box-sizing: border-box;
  min-height: 44px;
  border: 1px solid var(--brand-button-outline);
  border-radius: var(--radius-button);
  background: #fffefa;
  font-size: var(--font-size-caption);
}
.restriction__search-input {
  flex: 1;
  min-width: 0;
  padding: 0 14rpx;
}
.restriction__search-button {
  flex-shrink: 0;
  min-width: 44px;
  margin: 0;
  padding: 0 12rpx;
  color: var(--brand-primary);
  line-height: 42px;
}
.restriction__search-button--primary {
  background: var(--brand-primary);
  color: #fff;
}
</style>
