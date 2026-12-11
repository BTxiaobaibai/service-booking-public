<!-- 门店资料：先展示已保存的字段，编辑时维护基本资料和营业时间。 -->
<script setup>
defineProps({
  saved: { type: Object, required: true },
  disabled: Boolean,
});
const draft = defineModel({ type: Object, default: null });
const hours = { start: '00:00', step: '00:15', end: '23:45' };

function timeRange(value) {
  return [value.open_time, value.close_time].filter(Boolean).join('–');
}
</script>

<template>
  <dl v-if="!draft" class="store-read-fields">
    <div>
      <dt>门店名称</dt>
      <dd>{{ saved.name }}</dd>
    </div>
    <div>
      <dt>营业时间</dt>
      <dd>{{ timeRange(saved) }}</dd>
    </div>
    <div>
      <dt>门店电话</dt>
      <dd>{{ saved.phone }}</dd>
    </div>
    <div>
      <dt>门店微信</dt>
      <dd>{{ saved.wechat_contact }}</dd>
    </div>
    <div class="store-full">
      <dt>门店地址</dt>
      <dd>{{ saved.address }}</dd>
    </div>
    <div class="store-full">
      <dt>门店介绍</dt>
      <dd>{{ saved.introduction }}</dd>
    </div>
    <div>
      <dt>经度</dt>
      <dd>{{ saved.longitude }}</dd>
    </div>
    <div>
      <dt>纬度</dt>
      <dd>{{ saved.latitude }}</dd>
    </div>
  </dl>
  <ElForm
    v-else
    label-position="top"
    :disabled="disabled"
    class="store-form-fields"
    @submit.prevent
  >
    <ElFormItem label="门店名称" required>
      <ElInput v-model="draft.name" maxlength="100" />
    </ElFormItem>
    <ElFormItem label="营业时间" required>
      <div class="store-hours">
        <ElTimeSelect
          v-model="draft.open_time"
          v-bind="hours"
          placeholder="开门时间"
          aria-label="开门时间"
        />
        <span>至</span>
        <ElTimeSelect
          v-model="draft.close_time"
          v-bind="hours"
          placeholder="关门时间"
          aria-label="关门时间"
        />
      </div>
    </ElFormItem>
    <ElFormItem label="门店电话"
      ><ElInput v-model="draft.phone" maxlength="32" type="tel"
    /></ElFormItem>
    <ElFormItem label="门店微信"
      ><ElInput v-model="draft.wechat_contact" maxlength="100"
    /></ElFormItem>
    <ElFormItem class="store-full" label="门店地址"
      ><ElInput v-model="draft.address" maxlength="255"
    /></ElFormItem>
    <ElFormItem class="store-full" label="门店介绍">
      <ElInput v-model="draft.introduction" maxlength="10000" type="textarea" :rows="2" />
    </ElFormItem>
    <ElFormItem label="经度"
      ><ElInput v-model="draft.longitude" inputmode="decimal" placeholder="−180 至 180"
    /></ElFormItem>
    <ElFormItem label="纬度"
      ><ElInput v-model="draft.latitude" inputmode="decimal" placeholder="−90 至 90"
    /></ElFormItem>
    <p class="store-field-help store-full">经纬度需同时填写或清空。</p>
  </ElForm>
</template>
