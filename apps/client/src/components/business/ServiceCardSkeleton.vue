<!-- 首次读取列表时，复用首页和目录的图文行比例来占位。 -->
<template>
  <view class="service-card-skeleton">
    <view class="service-card-skeleton__cover skeleton-block" />
    <view class="service-card-skeleton__copy">
      <view class="skeleton-block" />
      <view class="skeleton-block service-card-skeleton__meta" />
    </view>
  </view>
</template>

<style scoped>
.service-card-skeleton {
  display: flex;
  align-items: center;
  gap: 24rpx;
}

.service-card-skeleton__cover {
  width: calc(50% - 12rpx);
  border-radius: 14rpx;
}

.service-card-skeleton__cover::before {
  display: block;
  padding-top: 75%;
  content: '';
}

.service-card-skeleton__copy {
  display: flex;
  width: calc(50% - 12rpx);
  flex-direction: column;
  gap: 12rpx;
}

.service-card-skeleton__copy .skeleton-block {
  width: 82%;
  height: 28rpx;
}

.service-card-skeleton__copy .service-card-skeleton__meta {
  width: 56%;
  height: 24rpx;
}
</style>
