"""验证测试库备份、证书归档和维护锁分支，使用临时文件和模拟外部命令。"""

import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import maintenance


class MaintenanceTests(unittest.TestCase):
    # 为备份测试准备临时目录及统一的当前时间。
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.directory = Path(work.name)
        self.now = datetime.now(maintenance.BEIJING)

    # 生成有确定时间的模拟 SQL，便于验证清理边界。
    def make_backup(self, name, saved):
        path = self.directory / name
        path.write_bytes(b"backup")
        time = saved.timestamp()
        os.utime(path, (time, time))
        return path

    # 模拟数据库工具已把有效 SQL 写入输出文件。
    def export(self, _label, _command, *, stdout, **_options):
        stdout.write(b"test dump")

    # 同一天的备份默认复用，升级前显式要求时允许再导出。
    def test_daily_backup_and_forced_backup(self):
        with patch.object(maintenance, "run_tool", side_effect=self.export) as run:
            maintenance.backup_database(self.directory, self.now)
            maintenance.backup_database(self.directory, self.now)
            self.assertEqual(run.call_count, 1)
            maintenance.backup_database(self.directory, self.now, force=True)
            self.assertEqual(run.call_count, 2)
        self.assertEqual(len(list(self.directory.glob("*.sql"))), 2)

    # 导出错误或空文件均保留旧备份，清理本轮不完整的文件。
    def test_failed_backup_keeps_previous_copy(self):
        old = self.make_backup(
            "service_booking_test-20260101-010000-abcd.sql", self.now - timedelta(days=20),
        )
        for failure in (RuntimeError("导出错误"), None):
            with self.subTest(failure=failure), patch.object(
                maintenance, "run_tool", side_effect=failure,
            ):
                with self.assertRaises(RuntimeError):
                    maintenance.backup_database(self.directory, self.now)
                self.assertEqual(list(self.directory.iterdir()), [old])

    # 新备份成功后，只清理明确过期的本测试库备份。
    def test_retention_removes_only_old_managed_files(self):
        self.make_backup(
            "service_booking_test-20260101T010000000000-abcdef.sql", self.now - timedelta(days=15),
        )
        recent = self.make_backup(
            "service_booking_test-20260102-010000-abcd.sql", self.now - timedelta(days=13),
        )
        unrelated = self.make_backup("other.sql", self.now - timedelta(days=20))
        with patch.object(maintenance, "run_tool", side_effect=self.export):
            maintenance.backup_database(self.directory, self.now)
        self.assertTrue(recent.exists())
        self.assertTrue(unrelated.exists())
        self.assertEqual(len(list(self.directory.glob("*.sql"))), 3)

    # 非测试环境、非本机实例和数据库错名都在导出前拒绝。
    def test_database_target_validation(self):
        replies = (
            "test localhost 3306 service_booking_test",
            "test 127.0.0.1 3306 service_booking_test",
            "production 127.0.0.1 3306 service_booking_test",
            "test 127.0.0.1 3307 service_booking_test",
            "test mysql.example 3306 service_booking_test",
            "test 127.0.0.1 3306 service_booking_prod",
        )
        for index, reply in enumerate(replies):
            with self.subTest(reply=reply), patch.object(
                maintenance, "run_tool", return_value=SimpleNamespace(stdout=reply),
            ):
                if index < 2:
                    maintenance.verify_test_target()
                else:
                    with self.assertRaises(RuntimeError):
                        maintenance.verify_test_target()

    # 定时任务遇到迁移锁跳过，要求强制备份的人工命令失败并提示。
    def test_busy_lock_distinguishes_scheduled_and_forced(self):
        from contextlib import nullcontext

        with patch.object(maintenance, "verify_test_target"), patch.object(
            maintenance, "process_lock", return_value=nullcontext(False),
        ), patch.object(maintenance, "run_tool") as run:
            maintenance.execute(SimpleNamespace(job="mysql", force=False, check=False))
            with self.assertRaisesRegex(RuntimeError, "维护锁"):
                maintenance.execute(SimpleNamespace(job="mysql", force=True, check=False))
            run.assert_not_called()

    # 两项清理沿用数据库锁，繁忙时跳过，取得锁后才启动后端任务。
    def test_cleanup_uses_database_lock(self):
        from contextlib import nullcontext

        for job in maintenance.CLEANUP_JOBS:
            with self.subTest(job=job), patch.object(
                maintenance, "process_lock", side_effect=[nullcontext(False), nullcontext(True)],
            ) as lock, patch.object(maintenance, "run_cleanup_job") as run:
                args = SimpleNamespace(job=job, check=False, force=False)
                maintenance.execute(args)
                lock.assert_called_once_with(maintenance.DB_LOCK)
                run.assert_not_called()
                maintenance.execute(args)
                run.assert_called_once_with(job, check=False)

    # 预检和执行都从标准输入加载脚本，后端账号无需打开 root 的安装路径。
    def test_cleanup_job_passes_entrypoint_through_stdin(self):
        source = Path(maintenance.__file__).read_bytes()
        for check in (True, False):
            with self.subTest(check=check), patch.object(maintenance, "run_tool") as run:
                maintenance.run_cleanup_job("cleanup-account", check=check)
                label, command = run.call_args.args
                self.assertEqual(label, "cleanup-account")
                self.assertEqual(
                    command,
                    ["runuser", "-u", "service-booking", "--", maintenance.APP_PYTHON, "-B", "-",
                     "cleanup-account", "--cleanup-worker"] + (["--check"] if check else []),
                )
                self.assertEqual(run.call_args.kwargs["input"], source)
                self.assertEqual(run.call_args.kwargs["cwd"], maintenance.PROJECT)

    # 使用实际目标组合覆盖预检、拒绝错误环境和执行时传递批量参数。
    def test_cleanup_worker_validates_target_before_loading_task(self):
        bucket_file = self.directory / "maintenance-oss-bucket"
        bucket_file.write_text("booking-test-example\n", encoding="utf-8")
        config = SimpleNamespace(
            APP_ENV="test", DB_HOST="localhost", DB_PORT=3306,
            DB_NAME=maintenance.DB_NAME, OSS_BUCKET_NAME="booking-test-example",
        )
        modules = {
            "pwd": SimpleNamespace(getpwnam=lambda _name: SimpleNamespace(pw_uid=1001)),
            "config": SimpleNamespace(app_config=config),
        }
        with patch.object(maintenance, "TEST_OSS_BUCKET_FILE", bucket_file), patch.dict(
            sys.modules, modules,
        ), patch.object(sys, "path", sys.path.copy()), patch.object(
            os, "geteuid", return_value=1001, create=True,
        ), patch.object(maintenance.importlib.util, "find_spec", return_value=object()) as find, patch.object(
            maintenance.runpy, "run_module",
        ) as run:
            maintenance.run_cleanup_worker("cleanup-account", check=True)
            find.assert_called_once_with("tasks.cleanup_account_data")
            run.assert_not_called()

            for field, invalid in (("APP_ENV", "production"), ("DB_NAME", "service_booking_prod"),
                                   ("OSS_BUCKET_NAME", "production-bucket")):
                with self.subTest(field=field), patch.object(config, field, invalid):
                    with self.assertRaises(RuntimeError):
                        maintenance.run_cleanup_worker("cleanup-media", check=False)
            run.assert_not_called()

            # 读取调用当下的 argv，核对媒体任务每批处理 100 项。
            def verify_arguments(module, **options):
                self.assertEqual(module, "tasks.cleanup_media")
                self.assertEqual(sys.argv, [module, "--limit", "100"])
                self.assertEqual(options, {"run_name": "__main__", "alter_sys": True})
                raise SystemExit(1)

            run.side_effect = verify_arguments
            with self.assertRaises(SystemExit) as failure:
                maintenance.run_cleanup_worker("cleanup-media", check=False)
            self.assertEqual(failure.exception.code, 1)
            run.reset_mock()

            bucket_file.write_text("", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "测试桶配置无效"):
                maintenance.run_cleanup_worker("cleanup-media", check=False)
            bucket_file.unlink()
            with self.assertRaisesRegex(RuntimeError, "无法读取"):
                maintenance.run_cleanup_worker("cleanup-media", check=False)
            run.assert_not_called()

    # 证书内容不变时跳过，变化后保留最新两套。
    def test_certificate_deduplicates_and_retains_two_versions(self):
        old_time = self.now - timedelta(days=4)
        for index in range(3):
            pair = (f"cert{index}".encode(), f"key{index}".encode())
            checked = old_time + timedelta(days=index)
            self.assertTrue(maintenance.archive_certificate(self.directory, pair, checked))
            self.assertFalse(maintenance.archive_certificate(self.directory, pair, checked))
        versions = sorted(self.directory.iterdir())
        self.assertEqual(
            [(path / "privkey.pem").read_bytes() for path in versions], [b"key1", b"key2"],
        )

    # 两个站点的证书都通过配对预检后才开始归档。
    def test_invalid_second_certificate_leaves_archive_untouched(self):
        from contextlib import nullcontext

        with patch.object(maintenance, "verify_test_target"), patch.object(
            maintenance, "process_lock", return_value=nullcontext(True),
        ), patch.object(
            maintenance, "read_certificate_pair", side_effect=[(b"cert", b"key"), RuntimeError("配对失败")],
        ), patch.object(maintenance, "archive_certificate") as archive:
            with self.assertRaisesRegex(RuntimeError, "配对失败"):
                maintenance.execute(SimpleNamespace(job="tls", force=False, check=False))
            archive.assert_not_called()


if __name__ == "__main__":
    unittest.main()
