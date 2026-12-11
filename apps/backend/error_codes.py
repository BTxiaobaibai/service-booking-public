"""错误定义：集中维护已审核编号、中文提示和HTTP状态，不在此执行业务校验。"""

from enum import IntEnum, unique

from fastapi import HTTPException


@unique
class ErrorCode(IntEnum):
    """固定协议编号；新增或改变含义前须先审核，不能使用auto自动编号。"""

    OK = 0
    # 请求参数校验失败集合，具体原因放在字段错误中。
    VALIDATION_FAILED = 100001
    # 请求的API路由不存在。
    ROUTE_NOT_FOUND = 100002
    # 路由不支持当前HTTP方法。
    METHOD_NOT_ALLOWED = 100003
    # 请求正文无法读取或解析。
    BODY_UNREADABLE = 100004
    # 未登记的框架HTTP异常；处理器保留其原状态码。
    HTTP_ERROR = 100099
    # 缺少必填字段。
    FIELD_REQUIRED = 100101
    # JSON语法无效。
    JSON_INVALID = 100102
    # 正文结构不符合输入模型。
    BODY_INVALID = 100103
    # 不能按要求读取整数。
    INTEGER_INVALID = 100104
    # 不能按要求读取布尔值。
    BOOLEAN_INVALID = 100105
    # 不能按要求读取字符串。
    STRING_INVALID = 100106
    # 字段值不在允许的选项中。
    OPTION_INVALID = 100107
    # 文字过短或清理后为空。
    STRING_TOO_SHORT = 100108
    # 文字超过长度限制。
    STRING_TOO_LONG = 100109
    # 数值低于下限，含严格大于约束。
    NUMBER_TOO_SMALL = 100110
    # 数值超过上限，含严格小于约束。
    NUMBER_TOO_LARGE = 100111
    # 服务时长不符合指定倍数。
    MULTIPLE_INVALID = 100112
    # 文字不符合格式约束。
    STRING_FORMAT_INVALID = 100113
    # 日期无法解析或不合法。
    DATE_INVALID = 100114
    # 时间无法解析或不合法。
    TIME_INVALID = 100115
    # 请求编号不是有效的UUID4。
    UUID_INVALID = 100116
    # 模型禁止接收额外字段。
    EXTRA_FIELD = 100117
    # 未识别的请求参数校验类型。
    FIELD_INVALID = 100199
    # 未携带Bearer凭证或认证方式不匹配。
    AUTH_REQUIRED = 200001
    # JWT校验失败或已过期。
    TOKEN_INVALID = 200002
    # JWT版本与账号当前版本不一致。
    TOKEN_REVOKED = 200003
    # 凭证对应账号不存在或已停用。
    ACCOUNT_UNAVAILABLE = 200004
    # 登录、改密或重置确认中的密码验证失败。
    INVALID_CREDENTIALS = 200005
    # 账号不具备后台访问资格，登录时也包含停用。
    BACKEND_ACCESS_DENIED = 200006
    # 操作需要管理员角色。
    ADMIN_REQUIRED = 200007
    # 临时密码尚未修改。
    PASSWORD_CHANGE_REQUIRED = 200008
    # 已有账号达到失败阈值，仍在冷却期。
    AUTH_RATE_LIMITED = 200009
    # 用户名不符合既有格式规则。
    USERNAME_INVALID = 200010
    # 密码长度不符合既有规则。
    PASSWORD_LENGTH_INVALID = 200011
    # 新密码与原密码相同。
    PASSWORD_UNCHANGED = 200012
    # 要管理的目标账号不存在。
    USER_NOT_FOUND = 200013
    # 创建账号违反用户名唯一约束。
    USERNAME_EXISTS = 200014
    # 权限管理接口禁止修改管理员角色或启停状态。
    ADMIN_ACCESS_PROTECTED = 200015
    # 后台重置接口禁止重置管理员密码。
    ADMIN_RESET_PROTECTED = 200016
    # 修改权限时目标账号在等待锁期间被删除。
    USER_CHANGED = 200017
    # 微信登录code无效、过期或已被消费。
    WECHAT_CODE_INVALID = 200019
    # 具备后台身份的账号不能通过顾客入口注销。
    ACCOUNT_CLOSURE_STAFF_PROTECTED = 200020
    # 仍有处于注销拦截期限内的未结预约。
    ACCOUNT_CLOSURE_BOOKINGS_OPEN = 200021
    # 临时码与当前令牌所属微信身份不一致。
    ACCOUNT_CLOSURE_IDENTITY_MISMATCH = 200022
    # 门店尚无配置记录。
    STORE_NOT_CONFIGURED = 300001
    # 营业时间含时区、秒数或不符合15分钟粒度。
    OPENING_TIME_INVALID = 300002
    # 开门不早于关门，或试图跨天营业。
    OPENING_ORDER_INVALID = 300003
    # 后台项目不存在；公开查询也包含下架项目。
    SERVICE_UNAVAILABLE = 400001
    # 同业务类型项目重名，下架项目也参与。
    SERVICE_NAME_EXISTS = 400002
    # 项目被预约引用，禁止物理删除。
    SERVICE_IN_USE = 400003
    # 养生项目未配置服务时长。
    SERVICE_DURATION_REQUIRED = 400004
    # 生活服务填写了不应设置的预约时长。
    LIFE_SERVICE_DURATION_INVALID = 400005
    # 分类不存在或已被删除。
    CATEGORY_NOT_FOUND = 410001
    # 同业务类型分类名称重复。
    CATEGORY_NAME_EXISTS = 410002
    # 分类仍被项目引用，禁止删除。
    CATEGORY_IN_USE = 410003
    # 所选分类与项目业务类型不一致。
    CATEGORY_TYPE_MISMATCH = 410004
    # 保存期间分类关联已失效，如被并发删除。
    CATEGORY_CHANGED = 410005
    # 预约整个占用区间容量不足。
    BOOKING_CAPACITY_FULL = 500001
    # 不满足当前最小提前预约时间。
    BOOKING_TOO_SOON = 500002
    # 开始时间不晚于当前时刻。
    BOOKING_TIME_PAST = 500003
    # 服务及缓冲不能完整位于营业时间内。
    BOOKING_OUTSIDE_HOURS = 500004
    # 开始时间不符合相对营业起点的时间粒度。
    BOOKING_SLOT_INVALID = 500005
    # 预约日期在过去或超过开放天数。
    BOOKING_DATE_INVALID = 500006
    # 生活服务不允许线上预约。
    SERVICE_NOT_BOOKABLE = 500007
    # 开始时间含秒数、微秒或时区。
    BOOKING_TIME_FORMAT_INVALID = 500008
    # 同账号同request_id对应不同创建内容。
    REQUEST_ID_CONFLICT = 500009
    # 微信用户创建新预约前尚未填写当前联系电话。
    BOOKING_PHONE_REQUIRED = 500010
    # 预约不存在或不属于当前账号，统一返回404避免泄露归属。
    BOOKING_NOT_FOUND = 500011
    # 当前预约状态或已保存的取消记录不允许本次操作。
    BOOKING_STATE_CONFLICT = 500012
    # 顾客预览或首次取消、门店首次取消时已经到达预约开始时间。
    BOOKING_CANCELLATION_TOO_LATE = 500013
    # 完成服务时间早于本次预约开始。
    BOOKING_COMPLETION_TOO_EARLY = 500014
    # 首次签到已经到原服务结束时间。
    BOOKING_CHECK_IN_CLOSED = 500015
    # 未签到的完成补记缺少说明。
    BOOKING_COMPLETION_NOTE_REQUIRED = 500016
    # 签到码不匹配当前预约。
    BOOKING_CHECK_IN_CODE_INVALID = 500017
    # 当前预约的签到码尝试进入冷却。
    BOOKING_CHECK_IN_THROTTLED = 500018
    # 顾客提交临期取消前未确认。
    BOOKING_LATE_CANCEL_CONFIRMATION_REQUIRED = 500019
    # 顾客取消时当前限制天数未确认。
    BOOKING_RESTRICTION_CONFIRMATION_REQUIRED = 500020
    # 原预约已进入临期或开始。
    BOOKING_RESCHEDULE_CLOSED = 500021
    # 已用完改约次数或门店关闭改约。
    BOOKING_RESCHEDULE_LIMIT_REACHED = 500022
    # 原服务尚未结束。
    BOOKING_NO_SHOW_TOO_EARLY = 500023
    # 顾客有有效限制并尝试新建预约。
    BOOKING_RESTRICTED = 500024
    # 目标服务或缓冲与暂停重叠。
    BOOKING_PAUSED = 500025
    # 指定限制记录不存在。
    BOOKING_RESTRICTION_NOT_FOUND = 500026
    # 指定暂停记录不存在。
    BOOKING_CLOSURE_NOT_FOUND = 500027
    # 自定义暂停开始已过或结束不晚于开始。
    BOOKING_CLOSURE_PERIOD_INVALID = 500028
    # 同一操作者用原暂停请求编号提交不同内容。
    BOOKING_CLOSURE_REQUEST_CONFLICT = 500029
    # 同一预约用原改约请求编号提交不同目标。
    BOOKING_RESCHEDULE_REQUEST_CONFLICT = 500030
    # 服务尚未结束，但首次签到不在门店当地预约当天。
    BOOKING_CHECK_IN_NOT_TODAY = 500031
    # 图片业务：编号、含义及提示已在本轮方案中审核。
    IMAGE_TOO_LARGE = 600001
    IMAGE_FORMAT_UNSUPPORTED = 600002
    IMAGE_UNREADABLE = 600003
    IMAGE_PIXELS_EXCEEDED = 600004
    MEDIA_UNAVAILABLE = 600005
    MEDIA_PURPOSE_MISMATCH = 600006
    MEDIA_IN_USE = 600007
    IMAGE_COUNT_EXCEEDED = 600008
    OSS_NOT_CONFIGURED = 900009
    OSS_UNAVAILABLE = 900010
    # 数据库连接参数未配置完成。
    DATABASE_NOT_CONFIGURED = 900001
    # 数据库连接或结构等导致操作失败。
    DATABASE_UNAVAILABLE = 900002
    # 未归入具体业务原因的数据库约束冲突。
    DATA_CONFLICT = 900003
    # JWT签名配置不满足要求。
    AUTH_NOT_CONFIGURED = 900004
    # 令牌版本达到上限，禁止回绕。
    TOKEN_VERSION_EXHAUSTED = 900005
    # 后端输出不符合响应模型。
    RESPONSE_INVALID = 900006
    # 微信AppID或AppSecret缺失、错误，无法完成微信身份核验。
    WECHAT_NOT_CONFIGURED = 900007
    # 微信调用失败、平台响应异常或未获得有效身份。
    WECHAT_UNAVAILABLE = 900008
    # 其他未预料到的程序异常。
    INTERNAL_ERROR = 900099


# 每项保存“HTTP状态、中文模板”；内部含义见枚举注释，不进入对外JSON。
ERROR_DEFINITIONS = {
    ErrorCode.VALIDATION_FAILED: (422, '请检查填写内容。'),
    ErrorCode.ROUTE_NOT_FOUND: (404, '接口地址不存在，请检查访问地址。'),
    ErrorCode.METHOD_NOT_ALLOWED: (405, '当前接口不支持此请求方式。'),
    ErrorCode.BODY_UNREADABLE: (400, '请求内容无法读取，请检查格式后重试。'),
    ErrorCode.HTTP_ERROR: (400, '请求未能处理，请检查后重试。'),
    ErrorCode.FIELD_REQUIRED: (422, '请{action}{field}。'),
    ErrorCode.JSON_INVALID: (422, '请求内容不是有效的JSON，请检查格式。'),
    ErrorCode.BODY_INVALID: (422, '请求内容应为JSON对象。'),
    ErrorCode.INTEGER_INVALID: (422, '{field}请填写整数。'),
    ErrorCode.BOOLEAN_INVALID: (422, '{field}请选择开启或关闭。'),
    ErrorCode.STRING_INVALID: (422, '{field}请填写文字。'),
    ErrorCode.OPTION_INVALID: (422, '{field}请选择{options}。'),
    ErrorCode.STRING_TOO_SHORT: (422, '请填写{field}。'),
    ErrorCode.STRING_TOO_LONG: (422, '{field}不能超过{max_length}个字符。'),
    ErrorCode.NUMBER_TOO_SMALL: (422, '{field}{comparison}{minimum}。'),
    ErrorCode.NUMBER_TOO_LARGE: (422, '{field}{comparison}{maximum}。'),
    ErrorCode.MULTIPLE_INVALID: (422, '{field}请填写{multiple_of}分钟的整数倍，例如30、45或60分钟。'),
    ErrorCode.STRING_FORMAT_INVALID: (422, '{field}{format_hint}。'),
    ErrorCode.DATE_INVALID: (422, '日期填写不正确，请使用有效日期，例如2026-11-05。'),
    ErrorCode.TIME_INVALID: (422, '时间填写不正确，请使用有效时间，例如10:00。'),
    ErrorCode.UUID_INVALID: (422, '预约请求编号无效，请重新发起提交。'),
    ErrorCode.EXTRA_FIELD: (422, '请求中包含不允许提交的字段。'),
    ErrorCode.FIELD_INVALID: (422, '此项填写不正确，请检查后重试。'),
    ErrorCode.AUTH_REQUIRED: (401, '请先登录后再操作。'),
    ErrorCode.TOKEN_INVALID: (401, '登录信息无效或已过期，请重新登录。'),
    ErrorCode.TOKEN_REVOKED: (401, '当前登录已失效，请重新登录。'),
    ErrorCode.ACCOUNT_UNAVAILABLE: (401, '当前账号无法使用，请联系管理员。'),
    ErrorCode.INVALID_CREDENTIALS: (401, '账号或密码不正确，请重新输入。'),
    ErrorCode.BACKEND_ACCESS_DENIED: (403, '当前账号无法进入后台，请联系管理员。'),
    ErrorCode.ADMIN_REQUIRED: (403, '此操作需要管理员权限，请联系管理员。'),
    ErrorCode.PASSWORD_CHANGE_REQUIRED: (403, '请先修改临时密码，再继续操作。'),
    ErrorCode.AUTH_RATE_LIMITED: (429, '密码尝试次数过多，请稍后再试。'),
    ErrorCode.USERNAME_INVALID: (422, '用户名请使用3至32位字母、数字或下划线。'),
    ErrorCode.PASSWORD_LENGTH_INVALID: (422, '密码长度应为15至128个字符。'),
    ErrorCode.PASSWORD_UNCHANGED: (422, '新密码不能与原密码相同，请重新设置。'),
    ErrorCode.USER_NOT_FOUND: (404, '账号不存在，请刷新账号列表。'),
    ErrorCode.USERNAME_EXISTS: (409, '用户名已被使用，请换一个。'),
    ErrorCode.ADMIN_ACCESS_PROTECTED: (409, '管理员账号不能在此修改权限或停用。'),
    ErrorCode.ADMIN_RESET_PROTECTED: (409, '管理员请在个人改密中修改密码；忘记密码时请使用管理员密码恢复命令。'),
    ErrorCode.USER_CHANGED: (409, '账号信息已变化，请刷新后再操作。'),
    ErrorCode.WECHAT_CODE_INVALID: (401, '微信登录凭证已失效，请重新登录。'),
    ErrorCode.ACCOUNT_CLOSURE_STAFF_PROTECTED: (403, '此账号包含后台访问权限，请联系门店处理。'),
    ErrorCode.ACCOUNT_CLOSURE_BOOKINGS_OPEN: (409, '你还有未结束的预约，请先处理后再注销。'),
    ErrorCode.ACCOUNT_CLOSURE_IDENTITY_MISMATCH: (403, '微信身份与当前账号不一致，请切回原微信账号后重试。'),
    ErrorCode.STORE_NOT_CONFIGURED: (404, '门店信息尚未设置，请联系门店。'),
    ErrorCode.OPENING_TIME_INVALID: (422, '营业时间请按15分钟间隔设置，不填写秒数或时区。'),
    ErrorCode.OPENING_ORDER_INVALID: (422, '关门时间应晚于开门时间，目前不支持跨天营业。'),
    ErrorCode.SERVICE_UNAVAILABLE: (404, '项目不存在或暂不可用，请重新选择。'),
    ErrorCode.SERVICE_NAME_EXISTS: (409, '已有同名项目，请修改名称或编辑原项目。'),
    ErrorCode.SERVICE_IN_USE: (409, '项目已有预约记录，无法删除，可以将其下架。'),
    ErrorCode.SERVICE_DURATION_REQUIRED: (422, '请填写服务时长。'),
    ErrorCode.LIFE_SERVICE_DURATION_INVALID: (422, '生活服务无需预约，请将服务时长留空。'),
    ErrorCode.CATEGORY_NOT_FOUND: (404, '分类不存在，请刷新后重新选择。'),
    ErrorCode.CATEGORY_NAME_EXISTS: (409, '已有同名分类，请修改名称。'),
    ErrorCode.CATEGORY_IN_USE: (409, '分类下还有项目，请先调整这些项目的分类。'),
    ErrorCode.CATEGORY_TYPE_MISMATCH: (409, '项目和分类的业务类型不一致，请重新选择分类。'),
    ErrorCode.CATEGORY_CHANGED: (409, '所选分类已变化，请刷新后重新选择。'),
    ErrorCode.BOOKING_CAPACITY_FULL: (409, '该时段已约满，请选择其他时间。'),
    ErrorCode.BOOKING_TOO_SOON: (422, '预约需至少提前{advance_text}，请选择更晚的时间。'),
    ErrorCode.BOOKING_TIME_PAST: (422, '该时间已过，请重新选择预约时间。'),
    ErrorCode.BOOKING_OUTSIDE_HOURS: (422, '该时段无法安排完整服务及准备时间，请重新选择。'),
    ErrorCode.BOOKING_SLOT_INVALID: (422, '请从可预约时间列表中重新选择时间。'),
    ErrorCode.BOOKING_DATE_INVALID: (422, '请选择今天至{last_date}之间的预约日期。'),
    ErrorCode.SERVICE_NOT_BOOKABLE: (422, '生活服务无需线上预约，请到店办理。'),
    ErrorCode.BOOKING_TIME_FORMAT_INVALID: (422, '预约时间请填写到分钟，例如10:00，不填写秒数或时区。'),
    ErrorCode.REQUEST_ID_CONFLICT: (409, '本次提交与原预约不一致，请核对原预约后再提交。'),
    ErrorCode.BOOKING_PHONE_REQUIRED: (422, '请先填写预约联系电话。'),
    ErrorCode.BOOKING_NOT_FOUND: (404, '未找到这笔预约。'),
    ErrorCode.BOOKING_STATE_CONFLICT: (409, '这笔预约当前无法执行该操作，请刷新详情后查看。'),
    ErrorCode.BOOKING_CANCELLATION_TOO_LATE: (409, '这笔预约已到开始时间，无法在线取消。'),
    ErrorCode.BOOKING_COMPLETION_TOO_EARLY: (409, '预约还没开始，请到开始时间再操作。'),
    ErrorCode.BOOKING_CHECK_IN_CLOSED: (409, '预约服务时段已结束，无法签到。'),
    ErrorCode.BOOKING_COMPLETION_NOTE_REQUIRED: (422, '这笔预约还未签到，请填写完成备注。'),
    ErrorCode.BOOKING_CHECK_IN_CODE_INVALID: (422, '签到码不正确，请核对后重试。'),
    ErrorCode.BOOKING_CHECK_IN_THROTTLED: (429, '签到码尝试次数过多，请稍后重试。'),
    ErrorCode.BOOKING_LATE_CANCEL_CONFIRMATION_REQUIRED: (409, '这笔预约已进入临期，请查看提示后再确认取消。'),
    ErrorCode.BOOKING_RESTRICTION_CONFIRMATION_REQUIRED: (409, '本次取消将触发预约限制，请查看提示后重新确认。'),
    ErrorCode.BOOKING_RESCHEDULE_CLOSED: (409, '这笔预约已不能在线改约，请联系门店。'),
    ErrorCode.BOOKING_RESCHEDULE_LIMIT_REACHED: (409, '这笔预约已无可用的线上改约次数。'),
    ErrorCode.BOOKING_NO_SHOW_TOO_EARLY: (409, '服务时段还未结束，暂不能标记爽约。'),
    ErrorCode.BOOKING_RESTRICTED: (403, '预约限制将于以下时间结束\n{expires_at}'),
    ErrorCode.BOOKING_PAUSED: (409, '该时段暂停线上预约，请选择其他时间。'),
    ErrorCode.BOOKING_RESTRICTION_NOT_FOUND: (404, '未找到这条预约限制，请刷新后查看。'),
    ErrorCode.BOOKING_CLOSURE_NOT_FOUND: (404, '未找到这条暂停记录，请刷新后查看。'),
    ErrorCode.BOOKING_CLOSURE_PERIOD_INVALID: (422, '请选择有效的暂停开始和结束时间。'),
    ErrorCode.BOOKING_CLOSURE_REQUEST_CONFLICT: (409, '本次暂停设置与原提交不一致，请刷新后重试。'),
    ErrorCode.BOOKING_RESCHEDULE_REQUEST_CONFLICT: (409, '本次改约与原提交不一致，请核对后重试。'),
    ErrorCode.BOOKING_CHECK_IN_NOT_TODAY: (409, '请在预约当天签到。'),
    ErrorCode.IMAGE_TOO_LARGE: (413, '图片太大，请上传不超过{max_mb}MB的图片。'),
    ErrorCode.IMAGE_FORMAT_UNSUPPORTED: (422, '暂不支持这种图片格式，请选择JPEG、PNG或WebP图片。'),
    ErrorCode.IMAGE_UNREADABLE: (422, '图片无法读取，请重新选择。'),
    ErrorCode.IMAGE_PIXELS_EXCEEDED: (422, '图片尺寸过大，请缩小后再上传。'),
    ErrorCode.MEDIA_UNAVAILABLE: (404, '图片不可用，请重新选择或上传。'),
    ErrorCode.MEDIA_PURPOSE_MISMATCH: (409, '这张图片不能用于此位置，请重新选择。'),
    ErrorCode.MEDIA_IN_USE: (409, '图片仍在使用，请先从相关资料中移除。'),
    ErrorCode.IMAGE_COUNT_EXCEEDED: (422, '图片数量超过上限，请减少后再保存。'),
    ErrorCode.OSS_NOT_CONFIGURED: (503, '图片服务尚未配置正确，请联系管理员。'),
    ErrorCode.OSS_UNAVAILABLE: (503, '图片服务暂时不可用，请稍后再试。'),
    ErrorCode.DATABASE_NOT_CONFIGURED: (503, '数据服务尚未配置，请联系维护人员。'),
    ErrorCode.DATABASE_UNAVAILABLE: (503, '数据服务暂时不可用，请联系维护人员。'),
    ErrorCode.DATA_CONFLICT: (409, '数据存在冲突，请刷新后检查填写内容。'),
    ErrorCode.AUTH_NOT_CONFIGURED: (503, '登录服务尚未配置，请联系维护人员。'),
    ErrorCode.TOKEN_VERSION_EXHAUSTED: (503, '账号状态暂时无法更新，请联系维护人员。'),
    ErrorCode.RESPONSE_INVALID: (500, '服务响应异常，请稍后再试。'),
    ErrorCode.WECHAT_NOT_CONFIGURED: (503, '微信登录配置有误，请联系维护人员。'),
    ErrorCode.WECHAT_UNAVAILABLE: (503, '微信登录暂时不可用，请稍后重试。'),
    ErrorCode.INTERNAL_ERROR: (500, '服务暂时无法处理请求，请稍后再试。'),
}


# 按审核模板生成提示：只接收当前规则所需的安全参数，不传密码或原始请求。
def error_message(code: ErrorCode, *, context: str | None = None, **values) -> str:
    if code == ErrorCode.BOOKING_STATE_CONFLICT and context == "check_in_start_changed":
        return "预约时间已变更，请重新查找。"
    if code == ErrorCode.INVALID_CREDENTIALS:
        if context == "change_password":
            return "原密码不正确，请重新输入。"
        if context == "reset_password_verify":
            return "管理员密码不正确，请重新输入。"
    return ERROR_DEFINITIONS[code][1].format(**values)


class InputError(ValueError):
    """携带编号的输入异常；保留ValueError继承关系，兼容Pydantic和本地维护脚本。"""

    # 标记自定义校验原因：框架仍负责收集错误，全局处理器读取code后生成安全字段提示。
    def __init__(self, code: ErrorCode, **values):
        self.code = code
        super().__init__(error_message(code, **values))


class BusinessError(HTTPException):
    """携带编号的业务拒绝；HTTPException继承关系兼容原脚本和框架处理流程。"""

    # 构造已审核的业务错误：状态和文案来自统一定义，响应头沿用调用处的原协议。
    def __init__(self, code: ErrorCode, *, headers=None, context=None, **values):
        self.code = code
        status_code = ERROR_DEFINITIONS[code][0]
        message = error_message(code, context=context, **values)
        super().__init__(status_code=status_code, detail=message, headers=headers)
