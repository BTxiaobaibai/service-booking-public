"""调用固定的测试 ECS 发布命令，验证回执与 GitHub 锁定的提交。"""

import argparse
import base64
import binascii
import json
import os
from pathlib import Path
import re
import sys

from ecs_preflight import invoke_ecs, wait_for_result


# 只接受安装脚本规定的输出行，避免把云端原始文本写入 Actions 输出。
def parse_release(encoded, status, exit_code, current, release):
    if not isinstance(encoded, str) or len(encoded) > 4096:
        raise ValueError("发布回执缺失或过长，请查看云助手执行结果。")
    try:
        lines = base64.b64decode(encoded, validate=True).decode("utf-8").splitlines()
    except (binascii.Error, UnicodeError) as error:
        raise ValueError("发布回执无法解码，请查看云助手执行结果。") from error
    if status != "Success" or exit_code != 0:
        rollback = " 已恢复上一版并通过探针。" if "rollback=ok" in lines else ""
        if any("schema-pending" in line for line in lines):
            rollback = " 数据库发布需要在 ECS 核对失败阶段和备份。"
        raise ValueError(f"后端发布失败。{rollback}请查看云助手执行结果和 ECS 日志。")

    if lines[-2:] == ["result=released", f"current_sha={release}"]:
        return "released"
    if lines == ["result=skipped", f"current_sha={current}"]:
        return "skipped"
    raise ValueError("发布回执与锁定提交不一致，请核对 ECS 当前版本。")


# PC 独立版本命令使用原云助手入口，回执只可包含预期的结果和提交。
def parse_admin(encoded, status, exit_code, current, release, scope):
    lines = []
    if isinstance(encoded, str) and len(encoded) <= 4096:
        try:
            lines = base64.b64decode(encoded, validate=True).decode("utf-8").splitlines()
        except (binascii.Error, UnicodeError):
            pass
    if status != "Success" or exit_code != 0:
        if scope == "admin-state":
            raise ValueError("无法读取 PC 版本，请核对 ECS 是否安装了新版发布工具及本次执行回执。")
        restored = " 已恢复之前的静态入口。" if "rollback=static" in lines else ""
        raise ValueError(f"PC 发布失败。{restored}请查看云助手执行结果和 ECS 日志。")
    if scope == "admin-state" and len(lines) == 1:
        match = re.fullmatch(r"admin_sha=(none|[0-9a-f]{40})", lines[0])
        if match:
            return match.group(1)
    if scope == "admin":
        if lines in (["result=released", f"admin_sha={release}"], ["cleanup=pending", "result=released", f"admin_sha={release}"]):
            return "released"
        if lines == ["result=skipped", f"admin_sha={current}"]:
            return "skipped"
    raise ValueError("PC 回执与预期不一致，请核对 ECS 静态版本。")


# 发布时传入预检的当前提交和 CI 已检查的目标提交。
def publish_ecs(region, instance, command, current, release, *, scope="backend"):
    if scope == "admin-state":
        current = "state"
    current_pattern = {
        "backend": r"[0-9a-f]{40}",
        "admin-state": r"state",
        "admin": r"none|[0-9a-f]{40}",
    }[scope]
    for label, value, pattern in (
        ("ECS 地域", region, r"cn-[a-z0-9-]+"),
        ("ECS 实例", instance, r"i-[A-Za-z0-9-]+"),
        ("发布命令", command, r"c-[A-Za-z0-9-]+"),
        ("当前提交", current, current_pattern),
        ("目标提交", release, r"[0-9a-f]{40}"),
    ):
        if not re.fullmatch(pattern, value):
            raise ValueError(f"{label}缺失或格式错误。")
    # 已保存的云助手命令只接收两个参数，PC 用前缀选择同一 ECS 工具中的入口。
    wire_current = current if scope == "backend" else f"pc:{current}"
    parameters = json.dumps({"current_sha": wire_current, "release_sha": release})
    timeout = 30 if scope == "admin-state" else 2400
    invocation = invoke_ecs(
        region, instance, command, "service-booking-preflight", "--Parameters", parameters, timeout=timeout,
    )
    print(f"云助手执行 ID {invocation}", flush=True)
    record = wait_for_result(region, instance, command, invocation, timeout=timeout + 60)
    if record.get("Dropped", 0) != 0:
        raise ValueError("发布回执已被截断，请查看云助手执行结果。")
    receipt = (record.get("Output"), record.get("InvocationStatus"), record.get("ExitCode"), current, release)
    result = parse_release(*receipt) if scope == "backend" else parse_admin(*receipt, scope)
    return result, invocation


# 写入发布结论和云助手执行 ID，供 Actions 的 Summary 汇总。
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=("backend", "admin", "admin-state"), default="backend")
    scope = parser.parse_args().scope
    values = [
        os.environ.get(name, "") for name in (
            "STAGING_ALIYUN_REGION", "STAGING_ECS_INSTANCE_ID", "STAGING_ECS_RELEASE_COMMAND_ID",
            "CURRENT_SHA", "RELEASE_SHA",
        )
    ]
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        try:
            result, invocation = publish_ecs(*values, scope=scope)
        except (ValueError, OSError) as error:
            message = str(error) if isinstance(error, ValueError) else "无法调用阿里云 CLI。"
            output.write(f"error={message}\n")
            print(message, file=sys.stderr)
            return 1
        key = "current_sha" if scope == "admin-state" else "result"
        output.write(f"{key}={result}\ninvocation_id={invocation}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
