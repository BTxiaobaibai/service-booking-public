<!-- 预约规则：以同一份字段配置呈现已保存规则和修改表单。 -->
<script setup>
import { storeRuleGroups } from '../utils/store-settings.js';

defineProps({
  saved: { type: Object, required: true },
  disabled: Boolean,
});
const draft = defineModel({ type: Object, default: null });

function displayValue(value, unit) {
  return value === null ? '' : value + ' ' + unit;
}

function optionLabel(value, field) {
  if (field.name === 'max_reschedules' && value === 0) return '0 次 · 关闭改约';
  return displayValue(value, field.unit);
}
</script>

<template>
  <div class="store-rule-groups">
    <section v-for="group in storeRuleGroups" :key="group.label" class="store-section">
      <div class="store-section-header">
        <h2>{{ group.label }}</h2>
        <slot v-if="group === storeRuleGroups[0]" name="action" />
      </div>
      <slot v-if="group === storeRuleGroups[0] && !draft" name="saved-notice" />
      <dl v-if="!draft" class="store-read-fields store-rule-fields">
        <div v-for="field in group.fields" :key="field.name">
          <dt>{{ field.label }}</dt>
          <dd>{{ displayValue(saved[field.name], field.unit) }}</dd>
        </div>
      </dl>
      <ElForm
        v-else
        label-position="top"
        :disabled="disabled"
        class="store-form-fields store-rule-fields"
        @submit.prevent
      >
        <ElFormItem v-for="field in group.fields" :key="field.name" :label="field.label">
          <ElSelect v-if="field.options" v-model="draft[field.name]">
            <ElOption
              v-for="value in field.options"
              :key="value"
              :value="value"
              :label="optionLabel(value, field)"
            />
          </ElSelect>
          <div v-else class="store-number">
            <ElInputNumber
              v-model="draft[field.name]"
              align="left"
              :min="field.min"
              :max="field.max"
              :step="field.step ?? 1"
              :step-strictly="field.step !== undefined"
              :precision="0"
              :controls="false"
            />
            <span>{{ field.unit }}</span>
          </div>
          <small v-if="field.hint" class="store-field-help">{{ field.hint }}</small>
        </ElFormItem>
      </ElForm>
    </section>
  </div>
</template>
