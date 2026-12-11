// 两套后台共用的业务路由名称、页面和菜单定义。
import ResultView from '../views/ResultView.vue';
import SecurityView from '../views/SecurityView.vue';
import WorkbenchView from '../views/WorkbenchView.vue';
import BookingListView from '../views/BookingListView.vue';
import BookingDetailView from '../views/BookingDetailView.vue';
import BookingRestrictionsView from '../views/BookingRestrictionsView.vue';
import StoreSettingsView from '../views/StoreSettingsView.vue';
import ServiceCategoriesView from '../views/ServiceCategoriesView.vue';
import ServiceListView from '../views/ServiceListView.vue';
import ServiceDetailView from '../views/ServiceDetailView.vue';
import AccountManagementView from '../views/AccountManagementView.vue';
import CustomerListView from '../views/CustomerListView.vue';
import CustomerDetailView from '../views/CustomerDetailView.vue';
import AuditLogView from '../views/AuditLogView.vue';
import PersonalProfileView from '../views/PersonalProfileView.vue';

const staffRoles = ['admin', 'operator'];

export const workspaceRoutes = [
  {
    path: '',
    name: 'workbench',
    component: WorkbenchView,
    meta: { title: '工作台', navigation: true, roles: staffRoles },
  },
  {
    path: 'bookings',
    name: 'booking-list',
    component: BookingListView,
    meta: { title: '预约列表', sectionTitle: '预约管理', navigation: true, roles: staffRoles },
  },
  {
    path: 'bookings/:bookingId(\\d+)',
    name: 'booking-detail',
    component: BookingDetailView,
    meta: {
      title: '预约详情',
      sectionTitle: '预约管理',
      parentTab: 'booking-list',
      roles: staffRoles,
    },
  },
  {
    path: 'booking-restrictions',
    name: 'booking-restrictions',
    component: BookingRestrictionsView,
    meta: { title: '预约限制', sectionTitle: '预约管理', navigation: true, roles: staffRoles },
  },
  {
    path: 'store',
    name: 'store-settings',
    component: StoreSettingsView,
    meta: { title: '门店管理', navigation: true, roles: staffRoles },
  },
  {
    path: 'services',
    name: 'service-list',
    component: ServiceListView,
    meta: { title: '项目列表', sectionTitle: '服务项目', navigation: true, roles: staffRoles },
  },
  {
    path: 'services/categories',
    name: 'service-categories',
    component: ServiceCategoriesView,
    meta: { title: '分类管理', sectionTitle: '服务项目', navigation: true, roles: staffRoles },
  },
  {
    path: 'services/new',
    name: 'service-new',
    component: ServiceDetailView,
    meta: {
      title: '新增项目',
      sectionTitle: '服务项目',
      parentTab: 'service-list',
      roles: staffRoles,
    },
  },
  {
    path: 'services/:serviceId(\\d+)',
    name: 'service-detail',
    component: ServiceDetailView,
    props: (route) => ({ serviceId: Number(route.params.serviceId) }),
    meta: {
      title: '项目详情',
      sectionTitle: '服务项目',
      parentTab: 'service-list',
      roles: staffRoles,
    },
  },
  {
    path: 'accounts',
    name: 'account-management',
    component: AccountManagementView,
    meta: { title: '账号管理', navigation: true, roles: ['admin'] },
  },
  {
    path: 'customers',
    name: 'customer-list',
    component: CustomerListView,
    meta: { title: '顾客档案', navigation: true, roles: ['admin'] },
  },
  {
    path: 'customers/:userId(\\d+)',
    name: 'customer-detail',
    component: CustomerDetailView,
    meta: {
      title: '顾客详情',
      sectionTitle: '顾客档案',
      parentTab: 'customer-list',
      roles: ['admin'],
    },
  },
  {
    path: 'audit-logs',
    name: 'audit-logs',
    component: AuditLogView,
    meta: { title: '操作日志', navigation: true, roles: ['admin'] },
  },
  {
    path: 'security',
    name: 'security',
    component: SecurityView,
    meta: { title: '账号安全', navigation: true, roles: staffRoles },
  },
  {
    path: 'profile',
    name: 'personal-profile',
    component: PersonalProfileView,
    meta: { title: '个人资料', pageTab: true, roles: staffRoles },
  },
  {
    path: '403',
    name: 'forbidden',
    component: ResultView,
    meta: { title: '无权限' },
  },
  {
    path: ':pathMatch(.*)*',
    name: 'not-found',
    component: ResultView,
    meta: { title: '页面不存在' },
  },
];

export const navigation = workspaceRoutes.filter((route) => route.meta.navigation);
