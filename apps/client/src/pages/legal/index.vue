<!-- 公开说明页：显示用户协议占位与非微信端的隐私指引查看方式。 -->
<script setup>
import { ref } from 'vue';
import { onLoad } from '@dcloudio/uni-app';
import PageState from '../../components/common/PageState.vue';

const notes = {
  agreement: {
    title: '用户协议',
    status: '正式文本和生效日期待确认。',
    summary: '可以直接浏览门店和服务项目。登录后可读取本人的微信账号资料。',
  },
  privacy: {
    title: '隐私政策',
    summary: '请在微信小程序内打开「我的 → 账号与隐私 → 隐私政策」查看完整指引。',
  },
};
const note = ref(null);

// 地址只接受预先定义的说明类型，打开说明不需要登录。
onLoad((query) => {
  if (query?.kind !== 'agreement' && query?.kind !== 'privacy') return;
  note.value = notes[query.kind];
  uni.setNavigationBarTitle({ title: note.value.title });
});
</script>

<template>
  <view class="page-shell legal-note">
    <PageState :empty="!note" empty-message="暂无法查看此说明">
      <view v-if="note">
        <text v-if="note.status" class="legal-note__status">{{ note.status }}</text>
        <text class="page-description">{{ note.summary }}</text>
      </view>
    </PageState>
  </view>
</template>

<style scoped>
.legal-note__status {
  display: block;
  margin-bottom: 20rpx;
  color: var(--brand-deep);
  font-size: 32rpx;
  font-weight: 600;
}
</style>
