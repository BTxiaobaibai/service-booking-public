// 运营签到会话：共享查码、确认、防重及错误处理，预约详情可直接签到。
import { onBeforeUnmount, reactive, watch } from 'vue';
import { checkInStaffBooking, lookupStaffCheckIn } from '../api/staff-bookings.js';
import { useWechatSession } from '../stores/wechat-session.js';
import { isBookingStaff } from '../utils/staff-booking.js';

export function useStaffCheckIn(onSigned) {
  const session = useWechatSession();
  const state = reactive({
    open: false,
    booking: null,
    candidates: null,
    result: null,
    error: '',
    busy: '',
    retryAfter: 0,
  });
  let generation = 0;
  let retryUntil = 0;
  let timer;

  // 关闭卡片时废弃尚未返回的界面操作，不取消已送到后端的写请求。
  function close() {
    generation++;
    stopRetryTimer();
    Object.assign(state, {
      open: false,
      booking: null,
      candidates: null,
      result: null,
      error: '',
      busy: '',
    });
  }

  // 只有打开查码卡时才需要持续更新剩余秒数。
  function stopRetryTimer() {
    globalThis.clearInterval(timer);
    timer = undefined;
  }

  // 用服务器返回的等待期限更新按钮，倒计时结束后允许手动重查。
  function updateRetryTimer() {
    state.retryAfter = Math.max(0, Math.ceil((retryUntil - Date.now()) / 1000));
    if (!state.retryAfter) stopRetryTimer();
  }

  // 打开同一张签到卡。传入预约时直接进入逐笔核验。
  function open(booking = null) {
    if (!isBookingStaff(session.user) || state.open) return;
    state.booking = booking;
    state.open = true;
    if (!booking) {
      updateRetryTimer();
      if (state.retryAfter) timer = globalThis.setInterval(updateRetryTimer, 250);
    }
  }

  // 输入变化后必须重新查找，旧候选不能被用于新输入。
  function clearCandidates() {
    state.candidates = null;
    state.error = '';
  }

  // 已签到的结果可以关闭，也可以清空后继续接待下一位。
  function restart() {
    state.result = null;
    clearCandidates();
  }

  // 查码与确认都复用微信会话层，丢弃关卡或账号变更后的迟到回包。
  async function run(action, send, apply) {
    if (!state.open || state.busy || !isBookingStaff(session.user)) return;
    const version = ++generation;
    state.busy = action;
    state.error = '';
    try {
      const data = await session.runProtectedRequest(send);
      if (data !== null && version === generation) void apply(data);
    } catch (error) {
      if (version !== generation) return;
      // 日期不符时用原生短提示，验码等错误仍在签到卡内反馈。
      if (action === 'confirm' && error?.code === 500031) {
        uni.showToast({ title: error.message || '请在预约当天签到。', icon: 'none' });
      } else {
        state.error = error?.message || '暂时无法处理签到，请重试。';
      }
      if (error?.code === 200006) {
        state.candidates = null;
        state.result = null;
        void session.refresh();
      }
      if (action === 'lookup' && error?.statusCode === 429 && error.retryAfter > 0) {
        retryUntil = Date.now() + error.retryAfter * 1000;
        stopRetryTimer();
        updateRetryTimer();
        timer = globalThis.setInterval(updateRetryTimer, 250);
      }
      // 已取消、过期、改约等冲突使候选失效。网络错误保留选择，方便同单重试。
      if (action === 'confirm' && !state.booking && [404, 409].includes(error?.statusCode)) {
        state.candidates = null;
      }
    } finally {
      if (version === generation) state.busy = '';
    }
  }

  // 每次明确查找才请求后端，空结果不自动选单。
  function lookup(code) {
    if (state.retryAfter) return;
    return run(
      'lookup',
      (token) => lookupStaffCheckIn(code, token),
      (rows) => {
        state.candidates = rows;
        if (!rows.length) state.error = '未找到可签到的预约，请核对签到码。';
      },
    );
  }

  // 使用选中预约及快照确认。详情页交由原签到规则核对。
  function confirm(booking, code) {
    return run(
      'confirm',
      (token) =>
        checkInStaffBooking(booking.id, code, token, state.booking ? undefined : booking.start_at),
      async (detail) => {
        state.result = detail;
        try {
          await onSigned?.(detail);
        } catch {
          // 刷新来源页面失败时，仍保留已经签到的结果卡。
        }
      },
    );
  }

  // 当前运营账号变化时清除其候选与本地倒计时时间。
  watch(
    () => (isBookingStaff(session.user) ? session.user.id : null),
    () => {
      close();
      retryUntil = 0;
      state.retryAfter = 0;
    },
  );
  onBeforeUnmount(close);
  return { state, open, close, lookup, confirm, clearCandidates, restart };
}
