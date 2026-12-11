"""验证路径判定、Git 比较和 CI 汇总的关键分支。"""

import subprocess
import unittest
from unittest.mock import patch

from ci_checks import CHECKS, JOBS, changed_paths, report, select_checks


class CiChecksTests(unittest.TestCase):
    # 普通应用和维护任务只运行自身检查，Markdown 优先作为纯文档处理。
    def test_single_area(self):
        examples = {
            "apps/client/src/pages/example.vue": {"client"},
            "apps/admin/package-lock.json": {"admin"},
            "apps/backend/tests/test_responses.py": {"backend"},
            "apps/backend/README.md": {"docs"},
            "docs/reference/api-contract-v1.md": {"docs"},
            "design/ui-baseline/index.html": {"docs"},
            "ops/maintenance/maintenance.py": {"maintenance"},
            "tests/smoke/verify-startup.cjs": {"smoke"},
        }
        for path, expected in examples.items():
            with self.subTest(path=path):
                self.assertEqual(select_checks([path]), expected)

    # 共享协议补两端，已知微信和 PC 专属接口只补对应调用方。
    def test_contract_consumers(self):
        examples = {
            "apps/backend/routers/wechat_auth.py": {"backend", "client"},
            "apps/backend/routers/audit_log.py": {"backend", "admin"},
            "apps/backend/error_codes.py": {"backend", "client", "admin"},
            "apps/backend/config/app_config.py": {"backend", "mysql", "client", "admin"},
            "apps/backend/routers/booking_operations.py": {"backend", "client", "admin"},
            "apps/backend/services/wechat_profile.py": {"backend", "client", "mysql"},
        }
        for path, expected in examples.items():
            with self.subTest(path=path):
                self.assertEqual(select_checks([path]), expected)

    # SQL 和升级夹具启用迁移检查，行锁、并发用例和媒体业务启用 MySQL。
    def test_mysql_groups_and_union(self):
        self.assertEqual(
            select_checks(["apps/backend/sql/init.sql", "README.md"]),
            {"backend", "mysql", "schema", "docs"},
        )
        self.assertEqual(
            select_checks(["apps/backend/tests/mysql/legacy_booking.sql"]),
            {"backend", "mysql", "schema"},
        )
        self.assertEqual(select_checks(["apps/backend/crud/appointment.py"]), {"backend", "mysql"})
        self.assertEqual(select_checks(["apps/backend/tests/test_media_mysql.py"]), {"backend", "mysql"})
        self.assertEqual(
            select_checks(["apps/backend/services/media.py", "apps/client/README.md"]),
            {"backend", "mysql", "client", "admin", "docs"},
        )

    # CI 基础和未知路径执行全量，合法的空差异允许跳过所有任务。
    def test_full_and_empty_paths(self):
        self.assertEqual(select_checks([".github/workflows/ci.yml"]), set(CHECKS))
        self.assertEqual(select_checks(["new-shared-config.txt"]), set(CHECKS))
        self.assertEqual(select_checks([]), set())

    # push 比较前后提交，PR 比较共同祖先；跨目录重命名按删除和新增处理。
    def test_event_diff(self):
        base, head = "a" * 40, "b" * 40
        changes = "启动教程.md\0apps/backend/main.py\0".encode()
        with patch("ci_checks.subprocess.run", return_value=subprocess.CompletedProcess([], 0, changes)) as command:
            self.assertEqual(changed_paths("push", {"before": base, "after": head}), ["启动教程.md", "apps/backend/main.py"])
            self.assertIn(f"{base}..{head}", command.call_args.args[0])
            self.assertIn("--no-renames", command.call_args.args[0])
            changed_paths("pull_request", {"pull_request": {"base": {"sha": base}, "head": {"sha": head}}})
            self.assertIn(f"{base}...{head}", command.call_args.args[0])

    # 手动运行、首次推送和不可达的历史都会回退到全量。
    def test_missing_history(self):
        self.assertIsNone(changed_paths("workflow_dispatch", {}))
        self.assertIsNone(changed_paths("push", {"before": "0" * 40, "after": "a" * 40}))
        with patch("ci_checks.subprocess.run", return_value=subprocess.CompletedProcess([], 128, b"")):
            self.assertIsNone(changed_paths("push", {"before": "a" * 40, "after": "b" * 40}))

    # 选中任务失败、取消或意外跳过都无法得到绿色汇总。
    def test_report_requires_selected_jobs(self):
        flags = dict.fromkeys(CHECKS, "false")
        flags["docs"] = "true"
        needs = {job: {"result": "skipped"} for job in JOBS}
        needs["plan"] = {"result": "success", "outputs": flags}
        for result, expected in (("success", 0), ("failure", 1), ("cancelled", 1), ("skipped", 1)):
            with self.subTest(result=result):
                needs["docs"]["result"] = result
                self.assertEqual(report(needs)[1], expected)
        self.assertEqual(report({"plan": {"result": "failure"}})[1], 1)
        needs["docs"]["result"] = "success"
        flags["schema"] = "true"
        self.assertEqual(report(needs)[1], 1)


if __name__ == "__main__":
    unittest.main()
