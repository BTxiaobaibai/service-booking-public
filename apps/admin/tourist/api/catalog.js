// 项目、分类和门店使用同一份演示图像及编号。
import { RequestError } from '../../src/api/response.js';
import { demoData } from '../fixtures/data.js';
import { byId, nextId, photoFor, withinPage } from './data-utils.js';

export function listCategories() {
  return {
    items: [...demoData.categories].sort((a, b) => a.sort_order - b.sort_order || a.id - b.id),
  };
}

export function saveCategory(id, changes) {
  const existing = id ? byId(demoData.categories, id, '分类') : null;
  const category = {
    sort_order: 100,
    ...existing,
    ...changes,
    id: id ?? nextId('categories'),
  };
  const duplicate = demoData.categories.some(
    (row) =>
      row.id !== id && row.business_type === category.business_type && row.name === category.name,
  );
  if (duplicate) throw new RequestError('这个业务类型下已有同名分类。', 409);
  if (existing) return Object.assign(existing, category);
  demoData.categories.push(category);
  return category;
}

export function deleteCategory(id) {
  byId(demoData.categories, id, '分类');
  if (demoData.projects.some((item) => item.category_id === id)) {
    throw new RequestError('此分类仍有项目引用，请先调整所属分类。', 409);
  }
  demoData.categories = demoData.categories.filter((row) => row.id !== id);
  return null;
}

export function readProject(project) {
  const { cover_media_id, poster_media_id, detail_images, ...fields } = project;
  const category = byId(demoData.categories, fields.category_id, '分类');
  return {
    ...fields,
    category_name: category.name,
    cover: cover_media_id === null ? null : photoFor({ media_id: cover_media_id }),
    poster: poster_media_id === null ? null : photoFor({ media_id: poster_media_id }),
    detail_images: detail_images.map(photoFor),
  };
}

export function listProjects(params) {
  const rows = demoData.projects
    .filter(
      (row) =>
        (!params.business_type || row.business_type === params.business_type) &&
        (!params.category_id || row.category_id === params.category_id),
    )
    .sort((a, b) => a.sort_order - b.sort_order || a.id - b.id);
  return withinPage(rows.map(readProject), params);
}

export function saveProject(id, changes) {
  const existing = id ? byId(demoData.projects, id, '项目') : null;
  const project = {
    description: '',
    sort_order: 100,
    published: false,
    cover_media_id: null,
    poster_media_id: null,
    detail_images: [],
    ...existing,
    ...changes,
    id: id ?? nextId('projects'),
  };
  const category = byId(demoData.categories, project.category_id, '分类');
  if (project.business_type !== category.business_type) {
    throw new RequestError('请选择与业务类型一致的分类。', 422);
  }
  const saved = readProject(project);
  if (existing) Object.assign(existing, project);
  else demoData.projects.push(project);
  return saved;
}

export function deleteProject(id) {
  const project = byId(demoData.projects, id, '项目');
  if (project.published || [11, 12].includes(id)) {
    throw new RequestError('项目仍在上架或有演示预约引用，可以先下架。', 409);
  }
  demoData.projects = demoData.projects.filter((row) => row.id !== id);
  return null;
}

export function saveDemoImage(file) {
  const formats = ['image/jpeg', 'image/png', 'image/webp'];
  if (!file || !formats.includes(file.type) || file.size <= 0 || file.size > 5 * 1024 * 1024) {
    throw new RequestError('请选择不超过 5 MB 的 JPG、PNG 或 WebP 图片。', 422);
  }
  const photo = {
    media_id: nextId('photos'),
    display_image: { url: URL.createObjectURL(file) },
    caption: '',
    is_visible: true,
    group_sort_order: 0,
  };
  demoData.photos.push(photo);
  return photo;
}

export function readStore(state, settings = demoData.store) {
  return { ...settings, online_booking_state: state, images: settings.images.map(photoFor) };
}

export function saveStore(changes, readState) {
  const store = { ...demoData.store, ...changes };
  store.images.forEach(photoFor);
  Object.assign(demoData.store, store);
  return readStore(readState());
}
