"""验证测试 ECS 发布回执与 GitHub 锁定的提交一致。"""

import base64
import json
import unittest
from unittest.mock import patch

from ecs_release import parse_release, publish_ecs


CURRENT = "1" * 40
TARGET = "2" * 40


# 模拟云助手回执中的 Base64 输出字段。
def encoded(text):
    return base64.b64encode(text.encode()).decode()


class EcsReleaseTests(unittest.TestCase):
    # 用两个已校验的提交号调用固定命令，拒绝参数中的额外内容。
    def test_validates_and_passes_commit_parameters(self):
        result = {"Output": encoded(f"result=released\ncurrent_sha={TARGET}"), "InvocationStatus": "Success", "ExitCode": 0}
        with patch("ecs_release.invoke_ecs", return_value="t-test") as invoke, patch("ecs_release.wait_for_result", return_value=result):
            with self.assertRaises(ValueError):
                publish_ecs("cn-heyuan", "i-test", "c-test", CURRENT, f"{TARGET};foo")
            invoke.assert_not_called()
            self.assertEqual(publish_ecs("cn-heyuan", "i-test", "c-test", CURRENT, TARGET), ("released", "t-test"))
            self.assertEqual(json.loads(invoke.call_args.args[-1]), {"current_sha": CURRENT, "release_sha": TARGET})

    # 发布成功必须报告同一目标，保留恢复成功的提示并过滤原始错误文本。
    def test_rejects_wrong_target_and_sanitizes_failure(self):
        with self.assertRaisesRegex(ValueError, "不一致"):
            parse_release(encoded(f"result=released\ncurrent_sha={CURRENT}"), "Success", 0, CURRENT, TARGET)
        with self.assertRaisesRegex(ValueError, "已恢复上一版") as error:
            parse_release(encoded("rollback=ok\nraw-credentials"), "Failed", 1, CURRENT, TARGET)
        self.assertNotIn("raw-credentials", str(error.exception))

    # PC 读独立版本时沿用原命令的两个参数，首次发布允许尚无静态版本。
    def test_reads_independent_admin_revision(self):
        record = {"Output": encoded("admin_sha=none"), "InvocationStatus": "Success", "ExitCode": 0}
        with patch("ecs_release.invoke_ecs", return_value="t-test") as invoke, patch("ecs_release.wait_for_result", return_value=record):
            self.assertEqual(publish_ecs("cn-heyuan", "i-test", "c-test", "", TARGET, scope="admin-state"), ("none", "t-test"))
            self.assertEqual(json.loads(invoke.call_args.args[-1]), {"current_sha": "pc:state", "release_sha": TARGET})

    # PC 发布指向独立基准，只接受锁定目标的回执。
    def test_publishes_admin_with_locked_static_revision(self):
        record = {"Output": encoded(f"result=released\nadmin_sha={CURRENT}"), "InvocationStatus": "Success", "ExitCode": 0}
        with patch("ecs_release.invoke_ecs", return_value="t-test") as invoke, patch("ecs_release.wait_for_result", return_value=record):
            with self.assertRaisesRegex(ValueError, "PC 回执与预期不一致"):
                publish_ecs("cn-heyuan", "i-test", "c-test", CURRENT, TARGET, scope="admin")
            self.assertEqual(json.loads(invoke.call_args.args[-1]), {"current_sha": f"pc:{CURRENT}", "release_sha": TARGET})
