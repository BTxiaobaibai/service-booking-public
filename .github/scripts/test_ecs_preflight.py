"""验证只读预检对云助手状态、失败及回执归属的校验。"""

import base64
from subprocess import CompletedProcess
import unittest
from unittest.mock import patch

from ecs_preflight import ecs_request, parse_state, read_ecs_state


SHA = "1" * 40
IDS = ("cn-heyuan", "i-test", "c-preflight", "service-booking-preflight")
STATE = {"current_sha": SHA, "main_branch": "true", "clean": "false"}
ENCODED = base64.b64encode(f"current_sha={SHA}\nmain_branch=true\nclean=false\n".encode("ascii")).decode("ascii")


# 复用云助手单实例回执结构，按用例覆盖成功、等待和失败状态。
def invocation_result(**overrides):
    record = {
        "InstanceId": IDS[1],
        "CommandId": IDS[2],
        "InvokeId": "t-this-run",
        "InvocationStatus": "Success",
        "ExitCode": 0,
        "Output": ENCODED,
        **overrides,
    }
    return {"Invocation": {"InvocationResults": {"InvocationResult": [record]}}}


class EcsPreflightTests(unittest.TestCase):
    # 两个云助手操作都明确指定 API 版本、接入点和 RPC 方法。
    def test_uses_explicit_ecs_rpc_parameters(self):
        for operation in ("InvokeCommand", "DescribeInvocationResults"):
            with self.subTest(operation=operation):
                response = CompletedProcess([], 0, stdout='{"RequestId":"test"}', stderr="")
                with patch("ecs_preflight.subprocess.run", return_value=response) as run:
                    self.assertEqual(ecs_request(operation, IDS[0], "--CommandId", IDS[2]), {"RequestId": "test"})

                self.assertEqual(run.call_args.args[0], [
                    "aliyun", "ecs", operation, "--force", "--version", "2014-05-26",
                    "--endpoint", "ecs.cn-heyuan.aliyuncs.com", "--method", "POST",
                    "--region", "cn-heyuan", "--RegionId", "cn-heyuan", "--CommandId", IDS[2],
                ])

    # CLI 在本地不识别接口时，给出可区别于云端授权的提示。
    def test_reports_cli_metadata_failure(self):
        response = CompletedProcess([], 2, stdout="", stderr="ERROR: 'InvokeCommand' is not a valid api.")
        with patch("ecs_preflight.subprocess.run", return_value=response):
            self.assertRaisesRegex(ValueError, "CLI 无法识别", ecs_request, "InvokeCommand", IDS[0])

    # 两种 CLI 错误格式均只保留云端错误码。
    def test_reports_cloud_error_code_without_raw_diagnostics(self):
        for stdout, stderr in (
            ('{"Code":"Forbidden.RAM","Message":"signed-request-marker"}', ""),
            ("", "ERROR: SDK.ServerError, ErrorCode: Forbidden.RAM, signed-request-marker"),
        ):
            with self.subTest(stdout=stdout, stderr=stderr):
                response = CompletedProcess([], 1, stdout=stdout, stderr=stderr)
                with patch("ecs_preflight.subprocess.run", return_value=response):
                    with self.assertRaisesRegex(ValueError, "Forbidden.RAM") as failure:
                        ecs_request("InvokeCommand", IDS[0])
                self.assertNotIn("signed-request-marker", str(failure.exception))

    # 读取云助手输出中的提交号和是否有本地变更。
    def test_parse_git_state(self):
        self.assertEqual(parse_state(ENCODED), STATE)

    # 拒绝任何额外行，避免向 GitHub 输出写入来源不明的字段。
    def test_rejects_unexpected_output(self):
        self.assertRaises(ValueError, parse_state, "not;base64")
        extra = base64.b64encode(base64.b64decode(ENCODED) + b"injected=value\n").decode("ascii")
        self.assertRaisesRegex(ValueError, "输出不完整", parse_state, extra)

    # 提交固定命令一次，再按本次执行和实例轮询成功回执。
    def test_waits_for_the_invocation(self):
        responses = [{"InvokeId": "t-this-run"}, invocation_result(InvocationStatus="Pending"), invocation_result()]
        with patch("ecs_preflight.ecs_request", side_effect=responses) as request, patch("ecs_preflight.time.sleep"):
            self.assertEqual(read_ecs_state(*IDS), STATE)

        call = request.call_args_list[0].args
        self.assertEqual(call[:2], ("InvokeCommand", IDS[0]))
        self.assertIn("--Username", call)
        self.assertEqual(call[call.index("--Username") + 1], IDS[3])
        self.assertEqual(call[call.index("--WorkingDir") + 1], "/opt/service-booking")
        call = request.call_args_list[-1].args
        self.assertEqual(call[:2], ("DescribeInvocationResults", IDS[0]))
        self.assertEqual(call[call.index("--InvokeId") + 1], "t-this-run")
        self.assertEqual(call[call.index("--InstanceId") + 1], IDS[1])

    # 返回其他实例或其他命令的结果时立即停止预检。
    def test_rejects_another_instance_result(self):
        with patch("ecs_preflight.ecs_request", side_effect=[{"InvokeId": "t-this-run"}, invocation_result(InstanceId="i-other")]):
            self.assertRaisesRegex(ValueError, "不一致", read_ecs_state, *IDS)

    # 退出码异常、失败状态和截断输出均不得作为有效 Git 状态。
    def test_rejects_unsuccessful_or_truncated_command(self):
        for result in (
            invocation_result(InvocationStatus="Failed", ExitCode=1),
            invocation_result(InvocationStatus=[]),
            invocation_result(ExitCode=1),
            invocation_result(Dropped=1),
        ):
            with self.subTest(result=result):
                with patch("ecs_preflight.ecs_request", side_effect=[{"InvokeId": "t-this-run"}, result]):
                    self.assertRaises(ValueError, read_ecs_state, *IDS)

    # 云助手长期没有回执时按限时结束。
    def test_reports_timeout_when_no_result_arrives(self):
        responses = [{"InvokeId": "t-this-run"}, {"Invocation": {}}]
        with (
            patch("ecs_preflight.ecs_request", side_effect=responses),
            patch("ecs_preflight.time.monotonic", side_effect=[0, 1, 61]),
            patch("ecs_preflight.time.sleep"),
        ):
            self.assertRaisesRegex(ValueError, "超时", read_ecs_state, *IDS)
