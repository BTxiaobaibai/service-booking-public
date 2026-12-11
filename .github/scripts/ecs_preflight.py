"""从云助手获取指定测试 ECS 的 Git 状态，给发布预检提供基准。"""

import base64
import binascii
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time


ECS_API_VERSION = "2014-05-26"


# 显式指定 ECS RPC 参数，兼容内置接口清单不含云助手的 CLI。
def ecs_request(operation, region, *options):
    try:
        response = subprocess.run(
            [
                "aliyun", "ecs", operation, "--force", "--version", ECS_API_VERSION,
                "--endpoint", f"ecs.{region}.aliyuncs.com", "--method", "POST",
                "--region", region, "--RegionId", region, *options,
            ],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=12, check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise ValueError(f"云助手 {operation} 请求超时。") from error

    if response.returncode != 0:
        cli_error = f"{response.stderr}\n{response.stdout}"
        if "is not a valid api" in cli_error:
            raise ValueError(f"阿里云 CLI 无法识别云助手 API {operation}，请核对 CLI 参数和 API 版本。")
        # 原始 CLI 错误可能包含带凭据的签名请求，只保留格式受限的错误码。
        code = re.search(r'\b(?:ErrorCode|Code|error_code)"?\s*:\s*"?([A-Za-z][A-Za-z0-9._-]{0,100})', cli_error)
        suffix = f"（{code.group(1)}）" if code else ""
        raise ValueError(f"云助手 {operation} 请求失败{suffix}，请检查地域、命令及 RAM 授权。")
    try:
        payload = json.loads(response.stdout)
    except json.JSONDecodeError as error:
        raise ValueError(f"云助手 {operation} 返回的内容无法解析。") from error
    if not isinstance(payload, dict):
        raise ValueError(f"云助手 {operation} 返回的内容无法解析。")
    return payload


# 校验固定命令的输出，避免将日志或任意字符串当作 GitHub Actions 输出。
def parse_state(encoded):
    if not isinstance(encoded, str) or len(encoded) > 256:
        raise ValueError("ECS 状态输出不完整，请核对控制台保存的命令。")
    try:
        state = base64.b64decode(encoded, validate=True).decode("ascii")
    except (binascii.Error, UnicodeError) as error:
        raise ValueError("ECS 状态输出无法解码。") from error
    match = re.fullmatch(r"current_sha=([0-9a-f]{40})\nmain_branch=(true|false)\nclean=(true|false)\n", state)
    if match is None:
        raise ValueError("ECS 状态输出不完整，请核对控制台保存的命令。")
    return dict(zip(("current_sha", "main_branch", "clean"), match.groups()))


# 执行一条已登记的云助手命令，限制运行实例、执行用户和超时时间。
def invoke_ecs(region, instance_id, command_id, username, *options, timeout=15):
    invoked = ecs_request(
        "InvokeCommand", region, "--InstanceId.1", instance_id, "--CommandId", command_id,
        "--Username", username, "--WorkingDir", "/opt/service-booking", "--RepeatMode", "Once",
        "--Timeout", str(timeout), *options,
    )
    invocation_id = invoked.get("InvokeId")
    if not isinstance(invocation_id, str) or not re.fullmatch(r"t-[A-Za-z0-9-]+", invocation_id):
        raise ValueError("云助手没有返回有效的执行 ID。")
    return invocation_id


# 按执行 ID 轮询同一实例，拒绝其它命令或实例的回执。
def wait_for_result(region, instance_id, command_id, invocation_id, *, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = ecs_request(
            "DescribeInvocationResults", region, "--InstanceId", instance_id,
            "--CommandId", command_id, "--InvokeId", invocation_id, "--ContentEncoding", "Base64",
        )
        try:
            records = result.get("Invocation", {}).get("InvocationResults", {}).get("InvocationResult", [])
            if not isinstance(records, list):
                raise TypeError
        except (AttributeError, TypeError) as error:
            raise ValueError("云助手执行结果结构异常。") from error
        if records:
            record = records[0]
            if (
                len(records) != 1 or not isinstance(record, dict)
                or record.get("InstanceId") != instance_id or record.get("CommandId") != command_id
                or record.get("InvokeId") != invocation_id
            ):
                raise ValueError("云助手结果与预期的测试实例或命令不一致。")
            status = record.get("InvocationStatus")
            if status not in ("Pending", "Running"):
                return record
        time.sleep(2 if timeout <= 60 else 5)
    raise ValueError("等待测试 ECS 返回状态超时，请检查实例和云助手 Agent。")


# 读取预检专用结果，保持 Git 状态的短回执格式。
def read_ecs_state(region, instance_id, command_id, username):
    invocation_id = invoke_ecs(region, instance_id, command_id, username)
    record = wait_for_result(region, instance_id, command_id, invocation_id, timeout=60)
    status = record.get("InvocationStatus")
    if status != "Success":
        state = status if isinstance(status, str) and status.isascii() and status.isalpha() else "Unknown"
        raise ValueError(f"云助手命令执行失败（{state}），请查看该次执行记录。")
    if record.get("ExitCode") != 0 or record.get("Dropped", 0) != 0:
        raise ValueError("云助手命令未正常结束或输出被截断。")
    return parse_state(record.get("Output"))


# 从可信的仓库变量读取目标，失败原因也交给 Actions Summary。
def main():
    config = {
        "STAGING_ALIYUN_REGION": r"cn-[a-z0-9-]+",
        "STAGING_ECS_INSTANCE_ID": r"i-[A-Za-z0-9-]+",
        "STAGING_ECS_COMMAND_ID": r"c-[A-Za-z0-9-]+",
    }
    values = [os.environ.get(name, "") for name in config]
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        try:
            for (name, pattern), value in zip(config.items(), values):
                if not re.fullmatch(pattern, value):
                    raise ValueError(f"仓库变量 {name} 缺失或格式错误。")
            state = read_ecs_state(*values, "service-booking-preflight")
        except (ValueError, OSError) as error:
            message = str(error) if isinstance(error, ValueError) else "无法启动阿里云 CLI，请检查 Runner 安装步骤。"
            output.write(f"error={message}\n")
            print(message, file=sys.stderr)
            return 1

        for name, value in state.items():
            output.write(f"{name}={value}\n")
        print(f"测试 ECS 提交 {state['current_sha']}，工作区干净 {state['clean']}。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
