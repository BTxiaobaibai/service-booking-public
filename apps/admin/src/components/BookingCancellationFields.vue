<!-- 取消预约表单字段：展示本单电话，填写原因和人工告知结果。 -->
<script setup>
defineProps({
  phone: { type: String, default: null },
  disabled: Boolean,
});
defineEmits(['copy-phone']);

const reason = defineModel('reason', { type: String, required: true });
const notificationStatus = defineModel('notificationStatus', { type: String, required: true });
</script>

<template>
  <div class="cancel-contact">
    <div>
      <p>请先尝试联系顾客</p>
      <strong class="cancel-phone">{{ phone || '无联系电话' }}</strong>
    </div>
    <ElButton v-if="phone" :disabled="disabled" @click="$emit('copy-phone')"> 复制号码 </ElButton>
  </div>
  <ElFormItem label="取消原因" for="booking-cancellation-reason" required>
    <ElInput
      id="booking-cancellation-reason"
      v-model="reason"
      type="textarea"
      :rows="2"
      :maxlength="500"
      show-word-limit
      placeholder="填写取消原因，顾客可在预约详情中看到"
      :disabled="disabled"
    />
  </ElFormItem>
  <ElFormItem label="告知结果" required>
    <ElRadioGroup v-model="notificationStatus" :disabled="disabled" class="cancel-options">
      <ElRadio value="notified"> 已通知<span>顾客已知悉本次取消</span> </ElRadio>
      <ElRadio value="pending"> 待告知<span>已尝试联系，顾客尚未知悉</span> </ElRadio>
    </ElRadioGroup>
  </ElFormItem>
  <p class="cancel-hint">取消后将释放该笔预约占用的名额。</p>
</template>

<style scoped lang="scss">
.cancel-contact {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-small);
  margin-bottom: var(--space-medium);
  padding-bottom: var(--space-small);
  border-bottom: 1px solid var(--brand-line);
}
.cancel-contact p,
.cancel-options span,
.cancel-hint {
  color: var(--brand-muted);
  font-size: var(--font-caption);
}
.cancel-contact p,
.cancel-hint {
  margin: 0;
}
.cancel-phone {
  user-select: all;
}
.cancel-options {
  align-items: flex-start;
  flex-direction: column;
  gap: var(--space-small);
}
.cancel-options .el-radio {
  height: auto;
  margin: 0;
  line-height: 1.45;
}
.cancel-options span {
  display: block;
  margin-top: 2px;
  white-space: normal;
}
</style>
