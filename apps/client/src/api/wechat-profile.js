// 微信本人资料接口：三项资料独立保存，共用当前会话令牌。
import { request, RequestError, uploadImage } from './request.js';

const profilePath = '/api/wechat/profile';

// 按编辑项保存，返回可合并到当前本人资料的字段。
export async function saveWechatProfile(field, value, accessToken, userId) {
  if (field === 'booking_phone') {
    const { data } = await request(profilePath + '/booking-phone', {
      method: 'PUT',
      accessToken,
      data: { booking_phone: value },
    });
    if (typeof data?.booking_phone_masked !== 'string') {
      throw new RequestError('暂时无法确认联系电话已保存，请重新查看个人资料。');
    }
    return { booking_phone_masked: data.booking_phone_masked };
  }

  let response;
  if (field === 'display_name') {
    response = await request(profilePath, {
      method: 'PUT',
      accessToken,
      data: { display_name: value },
    });
  } else if (field === 'avatar') {
    response = await uploadImage(profilePath + '/avatar', value, accessToken);
  } else {
    throw new RequestError('暂时无法保存此项资料。');
  }

  const { data } = response;
  if (
    data?.id !== userId ||
    (field === 'display_name' && typeof data.display_name !== 'string') ||
    (field === 'avatar' &&
      (!Number.isSafeInteger(data.avatar?.media_id) || data.avatar.media_id <= 0))
  ) {
    throw new RequestError('暂时无法确认资料已保存，请重新查看个人资料。');
  }
  return field === 'avatar' ? { avatar: data.avatar } : { display_name: data.display_name };
}
