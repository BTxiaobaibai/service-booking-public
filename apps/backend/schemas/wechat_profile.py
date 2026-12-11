"""微信联系电话数据：只接收本人的手填号码，响应返回脱敏号码，不开通手机号登录。"""

from pydantic import BaseModel, ConfigDict, Field


# 本人号码输入：不允许提交账号ID或角色；当前仅接收中国大陆11位手机号码。
class BookingPhoneSave(BaseModel):
    model_config = ConfigDict(extra="forbid")
    booking_phone: str = Field(
        min_length=11, max_length=11, pattern=r"^1[3-9][0-9]{9}$",
        description="手动填写11位中国大陆手机号，仅作预约联系，不是登录凭据",
    )


# 号码保存响应：与本人查询一致，不返回完整号码。
class BookingPhoneRead(BaseModel):
    booking_phone_masked: str | None


# 号码脱敏：微信本人、保存结果及预约快照响应共用，数据库仍保存用于联系的原号码。
def mask_phone(phone: str | None) -> str | None:
    if not phone:
        return None
    return phone[:3] + "****" + phone[-4:]
