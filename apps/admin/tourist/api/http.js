// 游客 Axios 实例只执行内存适配器，复用正式页面的响应形状和字段提示。
import axios from 'axios';
import { RequestError, readResponse } from '../../src/api/response.js';
import { demoData } from '../fixtures/data.js';
import {
  addOperator,
  changeAccess,
  changePassword,
  listAccounts,
  listLogs,
  resetPassword,
  saveAvatar,
  saveProfile,
} from './accounts.js';
import {
  bookingHistory,
  changeBooking,
  createClosure,
  getBooking,
  getViolations,
  listBookings,
  listRestrictions,
  onlineBookingState,
  readWorkbench,
  releaseRestriction,
  resetViolations,
  restrictionHistory,
  revokeClosure,
} from './bookings.js';
import {
  deleteCategory,
  deleteProject,
  listCategories,
  listProjects,
  readProject,
  readStore,
  saveCategory,
  saveDemoImage,
  saveProject,
  saveStore,
} from './catalog.js';
import { byId } from './data-utils.js';

export { RequestError, getFieldError } from '../../src/api/response.js';

const fixed = {
  'get workbench': () => readWorkbench(),
  'get bookings': (_, params) => listBookings(params),
  'get restrictions': (_, params) => listRestrictions(params),
  'post closures': (body) => createClosure(body),
  'get services/categories': () => listCategories(),
  'post services/categories': (body) => saveCategory(null, body),
  'get services': (_, params) => listProjects(params),
  'post services': (body) => saveProject(null, body),
  'get store': () => readStore(onlineBookingState()),
  'put store': (body) => saveStore(body, onlineBookingState),
  'post media': (body) => saveDemoImage(body.get('image')),
  'get users': (_, params) => listAccounts(params),
  'post users': (body) => addOperator(body),
  'get audit-logs': (_, params) => listLogs(params),
  'put profile': (body) => saveProfile(body),
  'post profile/avatar': (body) => saveAvatar(body.get('image')),
  'post auth/change-password': (body) => changePassword(body),
};

const byNumber = [
  ['get', /^bookings\/(\d+)$/, (id) => getBooking(id)],
  [
    'post',
    /^bookings\/(\d+)\/(check-in|complete|cancel|no-show|no-show-correction)$/,
    (id, action, body) => changeBooking(id, action, body),
  ],
  ['post', /^closures\/(\d+)\/revoke$/, (id) => revokeClosure(id)],
  ['post', /^restrictions\/(\d+)\/release$/, (id, _, body) => releaseRestriction(id, body.reason)],
  ['put', /^services\/categories\/(\d+)$/, (id, _, body) => saveCategory(id, body)],
  ['delete', /^services\/categories\/(\d+)$/, (id) => deleteCategory(id)],
  ['get', /^services\/(\d+)$/, (id) => readProject(byId(demoData.projects, id, '项目'))],
  ['put', /^services\/(\d+)$/, (id, _, body) => saveProject(id, body)],
  ['delete', /^services\/(\d+)$/, (id) => deleteProject(id)],
  ['put', /^users\/(\d+)\/access$/, (id, _, body) => changeAccess(id, body)],
  ['post', /^users\/(\d+)\/reset-password$/, (id, _, body) => resetPassword(id, body)],
  ['get', /^users\/(\d+)\/restrictions$/, (id) => getViolations(id)],
  [
    'post',
    /^users\/(\d+)\/booking-violations\/reset$/,
    (id, _, body) => resetViolations(id, body.reason),
  ],
  ['get', /^users\/(\d+)\/booking-history$/, (id, _, _body, params) => bookingHistory(id, params)],
  [
    'get',
    /^users\/(\d+)\/restriction-history$/,
    (id, _, _body, params) => restrictionHistory(id, params),
  ],
];

async function touristAdapter(config) {
  const path = /^\/api\/admin\/([a-z0-9/-]+)$/.exec(config.url ?? '')?.[1];
  const params = config.params ?? {};
  const body = typeof config.data === 'string' ? JSON.parse(config.data) : (config.data ?? {});
  const operation = fixed[config.method + ' ' + path];
  let data;
  if (operation) {
    data = operation(body, params);
  } else {
    const route = byNumber.find(
      ([method, pattern]) => method === config.method && pattern.test(path),
    );
    if (!route) throw new RequestError('该操作未开放游客演示。', 501);
    const [, pattern, run] = route;
    const [, id, detail] = pattern.exec(path);
    data = run(Number(id), detail, body, params);
  }
  return {
    config,
    status: 200,
    statusText: 'OK',
    headers: {},
    data: { code: 0, message: '演示操作成功。', data: structuredClone(data) },
  };
}

export const http = axios.create({ adapter: touristAdapter });

http.interceptors.request.use((config) => {
  config.headers.delete('Authorization');
  config.adapter = touristAdapter;
  return config;
});
http.interceptors.response.use(readResponse);
