<!-- PC 顾客档案列表：从有微信身份的账号中搜索顾客并查看档案。 -->
<script setup>
import { computed, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { listAdminUsers } from '../api/accounts.js';
import { archiveListQuery, positiveRouteNumber } from '../utils/customer-archive-route.js';
import { useAdminPage } from '../utils/use-admin-page.js';

const route = useRoute();
const router = useRouter();
const search = ref('');
const searchError = ref('');
const pageSize = 20;
const appliedSearch = computed(() => archiveListQuery(route.query).keyword || '');
const page = computed(() => positiveRouteNumber(route.query.listPage, 1));
const { rows, total, loading, error, load } = useAdminPage();

// 井号加编号走精确查询，其他内容仍按昵称做包含匹配。
function loadCustomers() {
  const keyword = appliedSearch.value;
  const userId = positiveRouteNumber(keyword.match(/^#(\d+)$/)?.[1], null);
  return load((signal) =>
    listAdminUsers(
      {
        userId,
        keyword: userId === null ? keyword : '',
        loginType: 'wechat',
        offset: (page.value - 1) * pageSize,
        limit: pageSize,
      },
      signal,
    ),
  );
}

// 搜索或翻页只更新路由，返回顾客列表能恢复已生效的查询条件。
function searchCustomers(reset = false) {
  const keyword = reset ? '' : search.value.trim();
  searchError.value = '';
  const id = keyword.match(/^#(\d+)$/)?.[1];
  if (id && !positiveRouteNumber(id)) {
    searchError.value = '请输入有效的顾客编号。';
    return;
  }
  search.value = keyword;
  if (keyword === appliedSearch.value && page.value === 1) {
    if (!loading.value) void loadCustomers();
    return;
  }
  void router.replace({ query: keyword ? { keyword } : {} });
}

// 分页保留搜索条件，到第一页时可省略页码。
function changePage(value) {
  const query = archiveListQuery(route.query);
  if (value > 1) query.listPage = String(value);
  else delete query.listPage;
  void router.replace({ query });
}

watch(appliedSearch, (value) => (search.value = value), { immediate: true });
watch([appliedSearch, page], loadCustomers, { immediate: true });
</script>

<template>
  <section aria-labelledby="customer-list-heading">
    <h1 id="customer-list-heading" class="page-heading">顾客档案</h1>
    <ElForm class="customer-search" label-position="top" @submit.prevent="searchCustomers()">
      <ElFormItem label="顾客搜索" :error="searchError">
        <ElInput
          v-model="search"
          maxlength="50"
          placeholder="昵称或 #顾客编号"
          clearable
          @input="searchError = ''"
        />
      </ElFormItem>
      <div class="query-buttons">
        <ElButton type="primary" native-type="submit">搜索</ElButton>
        <ElButton @click="searchCustomers(true)">重置</ElButton>
      </div>
    </ElForm>
    <ElAlert v-if="error" :title="error" type="error" :closable="false">
      <ElButton link type="primary" @click="loadCustomers">重试</ElButton>
    </ElAlert>
    <ElTable v-else v-loading="loading" :data="rows" row-key="id" empty-text="没有匹配的顾客">
      <ElTableColumn label="顾客编号" min-width="100">
        <template #default="{ row }">#{{ row.id }}</template>
      </ElTableColumn>
      <ElTableColumn label="微信昵称" min-width="160" show-overflow-tooltip>
        <template #default="{ row }">{{ row.display_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="预约联系电话" min-width="144">
        <template #default="{ row }">{{ row.booking_phone_masked || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="100" align="right">
        <template #default="{ row }">
          <RouterLink
            v-slot="{ href, navigate }"
            :to="{ name: 'customer-detail', params: { userId: row.id }, query: route.query }"
            custom
          >
            <ElButton link type="primary" tag="a" :href="href" @click="navigate">
              查看档案
            </ElButton>
          </RouterLink>
        </template>
      </ElTableColumn>
    </ElTable>
    <ElPagination
      v-if="!error"
      class="list-pagination"
      aria-label="顾客分页"
      size="small"
      background
      layout="total, prev, pager, next"
      :current-page="page"
      :page-size="pageSize"
      :total="total"
      :disabled="loading"
      @update:current-page="changePage"
    />
  </section>
</template>

<style scoped lang="scss">
.customer-search,
.query-buttons {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
}
.customer-search {
  gap: 10px;
  margin-bottom: 16px;
}
.el-form-item {
  width: min(280px, 100%);
  margin-bottom: 0;
}
.list-pagination {
  justify-content: flex-end;
  margin-top: 12px;
}
</style>
