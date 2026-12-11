<!-- PC 顾客详情：按顾客查看预约和限制历史，继续使用后台预约详情页。 -->
<script setup>
import { computed, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import {
  listAdminUsers,
  listCustomerBookingHistory,
  listCustomerRestrictionHistory,
} from '../api/accounts.js';
import {
  bookingStatusLabels,
  bookingStatusTypes,
  bookingTimeRange,
} from '../utils/booking-display.js';
import {
  archiveListQuery,
  archiveResults,
  positiveRouteNumber,
} from '../utils/customer-archive-route.js';
import { useAdminPage } from '../utils/use-admin-page.js';

const route = useRoute();
const router = useRouter();
const pageSize = 20;
const userId = computed(() => positiveRouteNumber(route.params.userId));
const tab = computed(() => (route.query.tab === 'restrictions' ? 'restrictions' : 'bookings'));
const result = computed(() =>
  archiveResults.includes(route.query.result) ? route.query.result : '',
);
const page = computed(() => positiveRouteNumber(route.query.historyPage, 1));
const profile = useAdminPage();
const { rows, total, loading, error, load } = useAdminPage();
const customer = computed(() => profile.rows.value[0]);
const cancellationLabels = { normal: '正常取消', late: '临期取消', store: '门店取消' };
const filterOptions = [
  { value: '', label: '全部' },
  { value: 'completed', label: '已完成' },
  { value: 'normal_cancel', label: '正常取消' },
  { value: 'late_cancel', label: '临期取消' },
  { value: 'no_show', label: '爽约' },
];

// 用有微信身份的账号列表精确获取顾客概要，同一顾客切换页签时复用。
function loadCustomer() {
  return profile.load((signal) =>
    listAdminUsers({ userId: userId.value, loginType: 'wechat', offset: 0, limit: 1 }, signal),
  );
}

// 只请求当前页签，请求条件改变时取消还在处理的旧查询。
function loadHistory() {
  const pagination = { offset: (page.value - 1) * pageSize, limit: pageSize };
  return load((signal) => {
    if (tab.value === 'restrictions') {
      return listCustomerRestrictionHistory(userId.value, pagination, signal);
    }
    return listCustomerBookingHistory(
      userId.value,
      { ...pagination, result: result.value },
      signal,
    );
  });
}

// 页签、结果和页码放在地址上，刷新或从预约详情返回时能恢复。
function updateHistory(nextTab, nextResult, nextPage = 1) {
  const query = archiveListQuery(route.query);
  if (nextTab === 'restrictions') query.tab = nextTab;
  if (nextResult) query.result = nextResult;
  if (nextPage > 1) query.historyPage = String(nextPage);
  void router.replace({ query });
}

// 链接只传已知的顾客档案上下文，预约编号仍使用现有详情路由参数。
function openBooking(bookingId) {
  const query = { ...archiveListQuery(route.query), customerId: String(userId.value) };
  if (result.value) query.result = result.value;
  if (page.value > 1) query.historyPage = String(page.value);
  return { name: 'booking-detail', params: { bookingId }, query };
}

// 释放时间优先展示；未解除时用原到期时间区分状态。
function restrictionState(row) {
  if (row.released_at) return { text: '已解除', type: 'success' };
  if (Date.parse(row.expires_at) <= Date.now()) return { text: '已到期', type: 'info' };
  return { text: '生效中', type: 'warning' };
}

// 后端已按门店时区输出，页面直接取日期和分钟。
function displayMinute(value) {
  return value.slice(0, 16).replace('T', ' ');
}

watch(userId, loadCustomer, { immediate: true });
watch([userId, tab, result, page], loadHistory, { immediate: true });
</script>

<template>
  <section aria-labelledby="customer-detail-heading">
    <header class="customer-heading">
      <h1 id="customer-detail-heading" class="page-heading">顾客详情</h1>
      <RouterLink
        v-slot="{ href, navigate }"
        :to="{ name: 'customer-list', query: archiveListQuery(route.query) }"
        custom
      >
        <ElButton tag="a" :href="href" @click="navigate">返回列表</ElButton>
      </RouterLink>
    </header>
    <ElAlert v-if="profile.error.value" :title="profile.error.value" type="error" :closable="false">
      <ElButton type="primary" link @click="loadCustomer">重试</ElButton>
    </ElAlert>
    <div v-else v-loading="profile.loading.value" class="customer-content">
      <template v-if="customer">
        <ElDescriptions :column="3" border class="customer-meta">
          <ElDescriptionsItem label="微信昵称">{{
            customer.display_name || '—'
          }}</ElDescriptionsItem>
          <ElDescriptionsItem label="顾客编号">#{{ customer.id }}</ElDescriptionsItem>
          <ElDescriptionsItem label="预约联系电话">
            {{ customer.booking_phone_masked || '—' }}
          </ElDescriptionsItem>
        </ElDescriptions>
        <ElTabs :model-value="tab" @update:model-value="updateHistory($event, result)">
          <ElTabPane name="bookings" label="预约历史" />
          <ElTabPane name="restrictions" label="限制记录" />
        </ElTabs>
        <ElForm v-if="tab === 'bookings'" inline>
          <ElFormItem label="预约结果">
            <ElSelect
              :model-value="result"
              class="result-select"
              @update:model-value="updateHistory(tab, $event)"
            >
              <ElOption v-for="option in filterOptions" :key="option.value" v-bind="option" />
            </ElSelect>
          </ElFormItem>
        </ElForm>
        <ElAlert v-if="error" :title="error" type="error" :closable="false">
          <ElButton type="primary" link @click="loadHistory">重试</ElButton>
        </ElAlert>
        <ElTable
          v-else-if="tab === 'bookings'"
          v-loading="loading"
          :data="rows"
          row-key="id"
          empty-text="没有匹配的预约记录"
        >
          <ElTableColumn label="预约编号" min-width="96">
            <template #default="{ row }">#{{ row.id }}</template>
          </ElTableColumn>
          <ElTableColumn
            label="服务项目"
            prop="service_name_snapshot"
            min-width="148"
            show-overflow-tooltip
          />
          <ElTableColumn label="到店时间" min-width="150">
            <template #default="{ row }">
              {{ row.start_at.slice(0, 10) }}<br />{{ bookingTimeRange(row) }}
            </template>
          </ElTableColumn>
          <ElTableColumn label="结果" min-width="116">
            <template #default="{ row }">
              <ElTag
                :type="
                  row.cancellation_kind === 'late' ? 'warning' : bookingStatusTypes[row.status]
                "
                effect="light"
              >
                {{ cancellationLabels[row.cancellation_kind] || bookingStatusLabels[row.status] }}
              </ElTag>
            </template>
          </ElTableColumn>
          <ElTableColumn label="操作" width="104" align="right">
            <template #default="{ row }">
              <RouterLink v-slot="{ href, navigate }" :to="openBooking(row.id)" custom>
                <ElButton type="primary" link tag="a" :href="href" @click="navigate"
                  >查看预约</ElButton
                >
              </RouterLink>
            </template>
          </ElTableColumn>
        </ElTable>
        <ElTable v-else v-loading="loading" :data="rows" row-key="id" empty-text="暂无限制记录">
          <ElTableColumn label="触发原因" min-width="104">
            <template #default="{ row }">{{
              row.source_type === 'late_cancel' ? '临期取消' : '爽约'
            }}</template>
          </ElTableColumn>
          <ElTableColumn label="生效时间" min-width="150">
            <template #default="{ row }">{{ displayMinute(row.starts_at) }}</template>
          </ElTableColumn>
          <ElTableColumn label="原到期时间" min-width="150">
            <template #default="{ row }">{{ displayMinute(row.expires_at) }}</template>
          </ElTableColumn>
          <ElTableColumn label="当前状态" min-width="100">
            <template #default="{ row }">
              <ElTag :type="restrictionState(row).type" effect="light">{{
                restrictionState(row).text
              }}</ElTag>
            </template>
          </ElTableColumn>
        </ElTable>
        <ElPagination
          v-if="!error"
          class="history-pagination"
          aria-label="顾客历史分页"
          size="small"
          background
          layout="total, prev, pager, next"
          :current-page="page"
          :page-size="pageSize"
          :total="total"
          :disabled="loading"
          @update:current-page="updateHistory(tab, result, $event)"
        />
      </template>
      <ElEmpty v-else-if="!profile.loading.value" description="没有找到该顾客" />
    </div>
  </section>
</template>

<style scoped lang="scss">
.customer-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  margin-bottom: var(--space-medium);
}
.customer-heading .page-heading,
.el-form-item {
  margin-bottom: 0;
}
.customer-content {
  min-height: 130px;
}
.customer-meta,
.el-form {
  margin-bottom: 12px;
}
.customer-meta :deep(.el-descriptions__content) {
  overflow-wrap: anywhere;
}
.result-select {
  width: 130px;
}
.history-pagination {
  justify-content: flex-end;
  margin-top: 12px;
}
</style>
