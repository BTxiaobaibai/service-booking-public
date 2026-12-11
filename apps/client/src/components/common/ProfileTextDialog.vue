<!-- 单行资料编辑弹框：复用原生键盘、输入框与确认按钮，保存由调用页处理。 -->
<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';

const props = defineProps({
  label: { type: String, required: true },
  placeholder: { type: String, required: true },
  type: { type: String, default: 'text' },
  draft: { type: String, default: '' },
  error: { type: String, default: '' },
  hint: { type: String, default: '' },
  busy: { type: Boolean, default: false },
  closing: { type: Boolean, default: false },
  autoFocus: { type: Boolean, default: true },
});
const emit = defineEmits(['close', 'change', 'confirm']);
const keyboardOffsetMs = 220;
const keyboardHeight = ref(0);
const focused = ref(props.autoFocus);
const moving = ref(false);
const inputText = ref(props.draft);
const hideNativeText = computed(() => moving.value || props.closing);
let motionTimer;

// 重新显示或开始关闭时依调用方同步原生输入框是否聚焦。
watch(
  () => props.autoFocus,
  (value) => {
    focused.value = value;
  },
);

// 外部回填时同步显示文字，微信昵称编辑仍由原生表单保管。
watch(
  () => props.draft,
  (value) => {
    inputText.value = value;
  },
);

// 原生输入直接定位到终点，位移动画期间由面板绘制同一份文字。
function syncKeyboard(event) {
  const height = event.detail?.height;
  if (props.closing || !Number.isFinite(height) || height < 0 || height === keyboardHeight.value) {
    return;
  }
  moving.value = true;
  keyboardHeight.value = height;
  clearTimeout(motionTimer);
  motionTimer = setTimeout(() => {
    moving.value = false;
  }, keyboardOffsetMs);
}

// 微信聚焦时可能已给出键盘高度，先将它用于弹框位置。
function onFocus(event) {
  if (props.closing) return;
  focused.value = true;
  if (event.detail?.height > 0) syncKeyboard(event);
}

// 动画用最新的输入事件回显，避免微信昵称草稿与原生编辑状态互相覆盖。
function onChange(event) {
  if (typeof event.detail?.value === 'string') inputText.value = event.detail.value;
  emit('change', event);
}

// 失焦只回传输入并放下键盘，保留已有草稿和弹框。
function onBlur(event) {
  focused.value = false;
  onChange(event);
}

// 页面切换或弹框退出时取消尚未结束的文字回显计时。
onBeforeUnmount(() => clearTimeout(motionTimer));
</script>

<template>
  <view
    class="text-dialog"
    :class="{ 'text-dialog--closing': closing }"
    :style="{ '--text-dialog-motion': keyboardOffsetMs + 'ms ease-out' }"
  >
    <view class="text-dialog__backdrop" aria-hidden="true" @tap.stop="emit('close')" />
    <form @submit="emit('confirm', $event)">
      <view
        class="text-dialog__area text-dialog__area--moving"
        :style="{ bottom: keyboardHeight + 'px' }"
      >
        <view class="text-dialog__anchor">
          <view class="text-dialog__panel" role="dialog" aria-modal="true" :aria-label="label">
            <view class="text-dialog__field">
              <view
                class="text-dialog__input-frame"
                :class="{ 'text-dialog__input-frame--invalid': error }"
                aria-hidden="true"
              >
                <text
                  v-if="hideNativeText || !inputText"
                  class="text-dialog__field-text"
                  :class="{ 'text-dialog__field-text--placeholder': !inputText }"
                >
                  {{ inputText || placeholder }}
                </text>
              </view>
              <button
                v-if="type === 'nickname'"
                class="text-dialog__confirm"
                :class="{ 'text-dialog__confirm--disabled': busy }"
                form-type="submit"
                :disabled="busy"
                hover-class="text-dialog__confirm--pressed"
                :hover-start-time="0"
                :hover-stay-time="0"
                hover-stop-propagation
              >
                确认
              </button>
              <button
                v-else
                class="text-dialog__confirm"
                :class="{ 'text-dialog__confirm--disabled': busy }"
                :disabled="busy"
                hover-class="text-dialog__confirm--pressed"
                :hover-start-time="0"
                :hover-stay-time="0"
                hover-stop-propagation
                @mousedown.prevent
                @tap.stop="emit('confirm')"
              >
                确认
              </button>
            </view>
            <text
              v-if="error"
              class="text-dialog__message text-dialog__message--error"
              role="alert"
            >
              {{ error }}
            </text>
            <text v-else-if="hint" class="text-dialog__message">{{ hint }}</text>
          </view>
        </view>
      </view>
      <view
        class="text-dialog__area text-dialog__area--native"
        :style="{ bottom: keyboardHeight + 'px' }"
      >
        <view class="text-dialog__anchor text-dialog__anchor--native">
          <input
            class="text-dialog__input"
            :style="{ color: hideNativeText ? 'transparent' : 'var(--brand-text)' }"
            :class="{ 'text-dialog__input--hidden': hideNativeText }"
            :aria-label="label"
            :aria-invalid="Boolean(error)"
            :type="type"
            :value="draft"
            name="display_name"
            :focus="focused && !closing"
            :hold-keyboard="type !== 'nickname'"
            :always-embed="true"
            :adjust-position="false"
            :maxlength="-1"
            @focus="onFocus"
            @blur="onBlur"
            @input="onChange"
            @confirm="onChange"
            @keyboardheightchange="syncKeyboard"
          />
        </view>
      </view>
    </form>
  </view>
</template>

<style scoped>
.text-dialog {
  --text-dialog-padding: 12px;
  --text-dialog-gap: 8px;
  --text-dialog-button-width: 61px;
  --text-dialog-field-height: 44px;
  position: fixed;
  z-index: 20;
  inset: 0;
}
.text-dialog__backdrop {
  position: absolute;
  inset: 0;
  background: rgba(9, 47, 59, 0.38);
  animation: text-dialog-mask 150ms ease-out both;
}
.text-dialog__area {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0 16px;
  pointer-events: none;
}
.text-dialog__area--moving {
  transition: bottom var(--text-dialog-motion);
}
.text-dialog__area--native {
  z-index: 1;
}
.text-dialog__anchor {
  width: 100%;
  max-width: 276px;
  height: 68px;
  pointer-events: auto;
}
.text-dialog__anchor--native {
  position: relative;
  pointer-events: none;
}
.text-dialog__panel {
  padding: var(--text-dialog-padding);
  border-radius: 13px;
  background: #fff;
  box-shadow: 0 10px 28px rgba(6, 30, 40, 0.19);
  animation: text-dialog-mask 150ms ease-out;
}
.text-dialog--closing .text-dialog__backdrop,
.text-dialog--closing .text-dialog__panel {
  pointer-events: none;
  animation: text-dialog-mask 120ms ease-in reverse both;
}
.text-dialog__field {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: var(--text-dialog-gap);
}
.text-dialog__input-frame,
.text-dialog__input {
  box-sizing: border-box;
  height: var(--text-dialog-field-height);
  padding: 0 10px;
  border: 1px solid transparent;
  border-radius: var(--radius-button);
  font-size: var(--font-size-body);
}
.text-dialog__input-frame {
  display: flex;
  min-width: 0;
  flex: 1;
  align-items: center;
  border-color: var(--brand-line);
  background: var(--brand-catalog-bg);
}
.text-dialog__input-frame--invalid {
  border-color: #a2382e;
}
.text-dialog__field-text {
  overflow: hidden;
  color: var(--brand-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.text-dialog__field-text--placeholder {
  color: var(--brand-muted);
}
.text-dialog__input {
  position: absolute;
  top: var(--text-dialog-padding);
  left: var(--text-dialog-padding);
  width: calc(
    100% - var(--text-dialog-padding) - var(--text-dialog-padding) - var(--text-dialog-gap) -
      var(--text-dialog-button-width)
  );
  background: transparent;
  pointer-events: auto;
}
.text-dialog__input--hidden {
  caret-color: transparent;
}
.text-dialog--closing .text-dialog__input {
  pointer-events: none;
}
.text-dialog__confirm {
  box-sizing: border-box;
  width: var(--text-dialog-button-width);
  min-width: var(--text-dialog-button-width);
  min-height: 44px;
  flex-shrink: 0;
  margin: 0;
  padding: 0 8px;
  border-radius: var(--radius-button);
  background: var(--brand-primary);
  color: #fff;
  font-size: var(--font-size-body);
  font-weight: 600;
  line-height: 44px;
  transition:
    transform 120ms ease-out,
    opacity 120ms ease-out;
}
.text-dialog__confirm--pressed {
  opacity: 0.9;
  transform: scale(0.97);
}
.text-dialog__confirm.text-dialog__confirm--disabled {
  background: var(--brand-disabled);
  color: var(--brand-disabled-text);
  box-shadow: inset 0 0 0 1px var(--brand-button-outline);
}
.text-dialog__message {
  display: block;
  margin-top: 6px;
  color: var(--brand-muted);
  font-size: var(--font-size-caption);
  line-height: 1.45;
}
.text-dialog__message--error {
  color: #a2382e;
}
@keyframes text-dialog-mask {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}
@media (prefers-reduced-motion: reduce) {
  .text-dialog__backdrop,
  .text-dialog__panel,
  .text-dialog--closing .text-dialog__backdrop,
  .text-dialog--closing .text-dialog__panel {
    animation: none;
  }
  .text-dialog__area--moving,
  .text-dialog__confirm {
    transition: none;
  }
}
</style>
