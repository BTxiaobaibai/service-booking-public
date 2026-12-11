"""在隔离目录验证测试后端发布的更新顺序和恢复边界。"""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import release_backend as release


CURRENT = "1" * 40
TARGET = "2" * 40


class BackendReleaseTests(unittest.TestCase):
    # 使用假的系统服务、Git 和 MySQL，在测试中只写隔离目录。
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.marker = Path(folder.name) / "schema-pending"
        self.original = Path(folder.name) / "base"
        self.original.mkdir()
        self.candidate = Path(folder.name) / "candidate" / "runtime"
        self.candidate.mkdir(parents=True)
        self.python = Mock()
        self.python.resolve.return_value = self.original
        self.use_patch(patch.object(release, "PENDING_SCHEMA", self.marker))
        self.use_patch(patch.object(release, "ENVIRONMENT", self.python))
        self.maintenance = Mock()
        self.maintenance.BACKUP_ROOT = Path(folder.name)
        self.timeline = []
        self.paths = b"apps/backend/main.py\0"
        self.git = self.use_patch(patch.object(release, "git", side_effect=self.fake_git))
        self.use_patch(patch.object(release, "verify_checkout", side_effect=lambda _: self.timeline.append("verify")))
        self.use_patch(patch.object(release, "prepare_python", side_effect=self.fake_prepare))
        self.use_patch(patch.object(release, "switch_python", side_effect=lambda path: self.timeline.append(path)))
        self.use_patch(patch.object(release, "prune_python"))
        self.use_patch(patch.object(release, "run", side_effect=lambda label, *args, **kwargs: self.timeline.append(args[1])))
        self.use_patch(patch.object(release, "deploy_user", return_value=b"1\n"))
        self.probe = self.use_patch(patch.object(release, "verify_service", side_effect=lambda: self.timeline.append("probe")))
        self.schema = self.use_patch(patch.object(release, "apply_schema", side_effect=self.fake_schema))
        self.maintenance.backup_database.side_effect = lambda *args, **kwargs: self.timeline.append("backup")

    # 注册测试替换，并在每个用例结束后恢复原函数。
    def use_patch(self, replacement):
        self.addCleanup(replacement.stop)
        return replacement.start()

    # 根据测试选择的路径返回累计改动。
    def fake_git(self, operation, *args):
        self.timeline.append(operation)
        return {"diff": self.paths, "show": b"mock SQL"}.get(operation, b"")

    # 模拟在停止服务前准备新的 Python 环境。
    def fake_prepare(self, _):
        self.timeline.append("prepare")
        return self.candidate

    # 确认执行 SQL 前已创建恢复所需的标记。
    def fake_schema(self, _):
        self.assertTrue(self.marker.exists())
        self.timeline.append("sql")
        return "upgraded"

    # 后台或文档变更可以跳过后端的工作区写入与重启。
    def test_skips_admin_only(self):
        self.paths = b"apps/admin/tourist/vite.config.js\0docs/status.md\0"
        self.assertEqual(release.publish(CURRENT, TARGET, self.maintenance), f"result=skipped\ncurrent_sha={CURRENT}")
        self.assertNotIn("stop", self.timeline)
        self.assertNotIn("merge", self.timeline)

    # 健康检查失败时回到上一提交及旧解释器。
    def test_source_and_dependencies_roll_back_on_failed_probe(self):
        self.paths += b"apps/backend/requirements.txt\0"
        self.probe.side_effect = [RuntimeError("probe failed"), None]
        with self.assertRaisesRegex(RuntimeError, "probe failed"):
            release.publish(CURRENT, TARGET, self.maintenance)
        self.assertLess(self.timeline.index("prepare"), self.timeline.index("stop"))
        self.assertLess(self.timeline.index("merge"), self.timeline.index(self.candidate))
        first_stop = self.timeline.index("stop")
        rollback_stop = self.timeline.index("stop", first_stop + 1)
        self.assertLess(rollback_stop, self.timeline.index("reset"))
        self.assertLess(self.timeline.index("reset"), self.timeline.index(self.original))
        self.git.assert_any_call("reset", "--keep", CURRENT)
        self.assertFalse(self.candidate.exists())

    # 仅在停写并备份后导入数据库，探针通过时清除恢复标记。
    def test_backs_up_and_upgrades_before_restarting(self):
        self.paths += b"apps/backend/sql/init.sql\0"
        self.assertEqual(release.publish(CURRENT, TARGET, self.maintenance), f"result=released\ncurrent_sha={TARGET}")
        self.assertEqual(
            [event for event in self.timeline if event in ("stop", "backup", "merge", "sql", "start", "probe")],
            ["stop", "backup", "merge", "sql", "start", "probe"],
        )
        self.assertFalse(self.marker.exists())

    # SQL 已经执行时保持停写，保留版本和备份证据，阻止直接再发布。
    def test_leaves_failed_migration_pending(self):
        self.paths += b"apps/backend/sql/init.sql\0"
        self.schema.side_effect = RuntimeError("invalid SQL")
        with self.assertRaisesRegex(RuntimeError, "后端已停止"):
            release.publish(CURRENT, TARGET, self.maintenance)
        self.assertNotIn("reset", self.timeline)
        self.assertNotIn("start", self.timeline)
        self.assertTrue(self.marker.is_file())
        with self.assertRaisesRegex(RuntimeError, "仍待处理"):
            release.publish(CURRENT, TARGET, self.maintenance)

    # 备份失败时恢复原服务，无需移动 Git 或执行 SQL。
    def test_restarts_old_service_if_backup_fails(self):
        self.paths += b"apps/backend/sql/init.sql\0"
        self.maintenance.backup_database.side_effect = RuntimeError("backup failed")
        with self.assertRaisesRegex(RuntimeError, "backup failed"):
            release.publish(CURRENT, TARGET, self.maintenance)
        self.assertIn("start", self.timeline)
        self.assertNotIn("merge", self.timeline)
        self.schema.assert_not_called()

    # 运行时只执行 init.sql，其他 SQL 文件变化不会误报为已经迁移。
    def test_checks_schema_entry(self):
        with self.assertRaisesRegex(RuntimeError, "init.sql"):
            release.classify(["apps/backend/sql/notes.sql"])


# 核对 PC 工具由同一 Linux 发布用户运行，源码从标准输入提供。
class DispatchTests(unittest.TestCase):
    def test_pc_dispatch_keeps_installed_tool_root_private(self):
        with TemporaryDirectory() as folder:
            tool = Path(folder) / "release_admin.py"
            payload = b'print("static release")\n'
            tool.write_bytes(payload)
            with patch.object(release, "LIBEXEC", tool.parent), patch.object(release.subprocess, "run") as run:
                run.return_value.returncode = 0
                self.assertEqual(release.dispatch_admin("state", TARGET), 0)

        command = run.call_args.args[0]
        self.assertEqual(command, ["/usr/sbin/runuser", "-u", release.DEPLOY_USER, "--",
                                   "/usr/bin/python3", "-I", "-B", "-", "state", TARGET])
        self.assertEqual(run.call_args.kwargs["input"], payload)


if __name__ == "__main__":
    unittest.main()
