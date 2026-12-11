"""验证维护安装的幂等、任务等待、失败回退与中断恢复，使用模拟 systemd。"""

import json
import tempfile
from types import SimpleNamespace
import unittest
from pathlib import Path
from unittest.mock import ANY, patch

import install


NGINX_CONFIG = b"""/var/log/nginx/*.log {
    weekly
    rotate 5
    nocompress
    missingok
    create 0640 www-data adm
    postrotate
        echo 'keep old hook'
    endscript
}
"""


class InstallerTests(unittest.TestCase):
    # 在临时目录模拟服务器安装路径，并控制 systemd 单元状态。
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.journal = self.root / "install-rollback.json"
        self.script = self.root / "maintenance.py"
        self.service = self.root / install.SERVICE.name
        self.timer = self.root / install.TIMER.name
        self.cleanup_timers = {name: self.root / name for name in install.CLEANUP_TIMERS}
        self.units = (self.service, self.timer, *self.cleanup_timers.values())
        self.journal_config = self.root / install.JOURNAL.name
        self.nginx = self.root / "nginx"
        self.nginx.write_bytes(NGINX_CONFIG)
        self.timer_flags = {name: {"enabled": False, "active": False} for name in install.TIMER_NAMES}
        self.events = []
        self.running_jobs = set()
        owners = {}
        capture_file = install.capture_file

        # 模拟 chown，按文件编号记录属主以跟随临时文件的原子替换。
        def record_owner(path, uid, gid):
            owners[path.stat().st_ino] = (uid, gid)

        # 读取真实文件内容和权限，再补上模拟的属主，供回退和重复安装判断。
        def capture_with_owner(path):
            image = capture_file(path)
            if image is not None:
                image["uid"], image["gid"] = owners.get(
                    path.stat().st_ino, (image["uid"], image["gid"]),
                )
            return image

        ownership = patch.object(install.os, "chown", side_effect=record_owner, create=True)
        self.chown = ownership.start()
        self.addCleanup(ownership.stop)
        replacements = {
            "SCRIPT": self.script, "SERVICE": self.service, "TIMER": self.timer,
            "JOURNAL": self.journal_config, "NGINX": self.nginx,
            "UNIT_FILES": self.units,
            "ROOT_FILES": {self.script, *self.units, self.journal_config},
            "verify_test_target": lambda: None,
            "verify_install_path": lambda: None,
            "capture_file": capture_with_owner,
            "command": self.fake_command,
        }
        context = patch.multiple(install, **replacements)
        context.start()
        self.addCleanup(context.stop)

    # 模拟单元启停和验证命令，只记录单元参数和状态，不接触真实服务。
    def fake_command(self, *args, **_kwargs):
        self.events.append(args)
        if args[:2] == ("systemctl", "show"):
            name = args[-1]
            state = self.timer_flags.get(name)
            active = "activating" if name in self.running_jobs else "inactive"
            enabled = ""
            if state:
                active = "active" if state["active"] else "inactive"
                enabled = "enabled" if state["enabled"] else "disabled"
            unit = self.cleanup_timers.get(name, self.timer if name.endswith(".timer") else self.service)
            exists = "loaded" if unit.exists() else "not-found"
            return f"LoadState={exists}\nActiveState={active}\nUnitFileState={enabled}\n"
        if args[0] == "systemctl" and args[-1] in self.timer_flags:
            state = self.timer_flags[args[-1]]
            if args[1] in {"enable", "disable"}:
                state["enabled"] = args[1] == "enable"
            if args[1] in {"start", "stop"}:
                state["active"] = args[1] == "start"
        return ""

    # 模拟此前的 Shell 方案，仅启用数据库定时器。
    def legacy_install(self):
        self.service.write_bytes(b"old shell service")
        self.timer.write_bytes(b"old timer")
        self.timer_flags[install.TIMER_NAMES[0]].update(enabled=True, active=True)

    # 首装启用全部定时器并核对清理绑定，重复安装保持幂等。
    def test_first_install_then_identical_run(self):
        with patch.object(install, "probe_jobs") as probe:
            install.install(self.journal, with_logs=True)
            probe.assert_called_once()
            self.assertTrue(all(all(flags.values()) for flags in self.timer_flags.values()))
            self.assertFalse(self.journal.exists())
            self.chown.assert_any_call(ANY, 0, 0)
            for path in install.ROOT_FILES:
                image = install.capture_file(path)
                self.assertEqual((image["uid"], image["gid"]), (0, 0), path)
            self.assertIn(b"echo 'keep old hook'", self.nginx.read_bytes())
            self.assertIn(b"rotate 14", self.nginx.read_bytes())
            for job, time in (("cleanup-account", "03:00:00"), ("cleanup-media", "03:30:00")):
                timer = self.cleanup_timers[f"service-booking-{job}.timer"].read_text(encoding="utf-8")
                self.assertIn(f"OnCalendar=*-*-* {time} Asia/Shanghai", timer)
                self.assertIn(f"Unit=service-booking-maintenance@{job}.service", timer)
            self.events.clear()
            self.chown.reset_mock()
            install.install(self.journal, with_logs=True)
            self.assertEqual(self.events, [])
            self.chown.assert_not_called()
            probe.assert_called_once()

    # 写文件之前等待旧任务退出，且始终只停 timer。
    def test_update_waits_for_running_legacy_job(self):
        self.legacy_install()
        running = install.TIMER_NAMES[0].replace(".timer", ".service")
        self.running_jobs.add(running)

        # 模拟旧备份在下一次轮询前完成，同时确认文件尚未替换。
        def finish_old_job(_seconds):
            self.assertEqual(self.service.read_bytes(), b"old shell service")
            self.running_jobs.remove(running)

        with patch.object(install.time, "sleep", side_effect=finish_old_job), patch.object(
            install, "probe_jobs",
        ):
            install.install(self.journal, with_logs=False)
        self.assertNotIn(("systemctl", "stop", running), self.events)
        self.assertTrue(self.timer_flags[install.TIMER_NAMES[0]]["active"])
        self.assertFalse(self.timer_flags[install.TIMER_NAMES[1]]["active"])
        self.assertTrue(all(all(self.timer_flags[name].values()) for name in self.cleanup_timers))

    # 等待超时恢复旧定时器，旧脚本保留且不会被强制停止。
    def test_wait_timeout_preserves_legacy_job(self):
        self.legacy_install()
        running = install.TIMER_NAMES[0].replace(".timer", ".service")
        self.running_jobs.add(running)
        with patch.object(install, "WAIT_SECONDS", 0), patch.object(install, "probe_jobs") as probe:
            with self.assertRaisesRegex(RuntimeError, "仍有任务在运行"):
                install.install(self.journal, with_logs=False)
            probe.assert_not_called()
        self.assertEqual(self.service.read_bytes(), b"old shell service")
        self.assertNotIn(("systemctl", "stop", running), self.events)
        self.assertTrue(self.timer_flags[install.TIMER_NAMES[0]]["active"])
        self.assertFalse(self.journal.exists())

    # 预检失败回退旧 Shell 配置及 Nginx 文件，并清理新安装文件。
    def test_failed_preflight_restores_files_and_timer_state(self):
        self.legacy_install()
        with patch.object(install, "probe_jobs", side_effect=RuntimeError("预检失败")):
            with self.assertRaisesRegex(RuntimeError, "预检失败"):
                install.install(self.journal, with_logs=True)
        self.assertEqual(self.service.read_bytes(), b"old shell service")
        self.assertEqual(self.timer.read_bytes(), b"old timer")
        self.assertEqual(self.nginx.read_bytes(), NGINX_CONFIG)
        self.assertFalse(self.script.exists())
        self.assertFalse(self.journal_config.exists())
        self.assertFalse(self.journal.exists())
        self.assertTrue(self.timer_flags[install.TIMER_NAMES[0]]["active"])
        self.assertFalse(self.timer_flags[install.TIMER_NAMES[1]]["enabled"])

    # 升级中第二项清理激活失败，移除两项新排程并恢复备份定时器。
    def test_activation_failure_disables_new_timer(self):
        self.legacy_install()
        original = self.fake_command

        # 让第一项清理已启用，再模拟第二项启动失败。
        def fail_second_start(*args, **kwargs):
            if args == ("systemctl", "start", "service-booking-cleanup-media.timer"):
                raise RuntimeError("图片清理 timer 启动失败")
            return original(*args, **kwargs)

        with patch.object(install, "command", side_effect=fail_second_start), patch.object(
            install, "probe_jobs",
        ):
            with self.assertRaisesRegex(RuntimeError, "启动失败"):
                install.install(self.journal, with_logs=False)
        self.assertFalse(self.journal.exists())
        self.assertEqual(self.timer.read_bytes(), b"old timer")
        self.assertTrue(all(self.timer_flags[install.TIMER_NAMES[0]].values()))
        self.assertFalse(any(self.timer_flags[install.TIMER_NAMES[1]].values()))
        for name, path in self.cleanup_timers.items():
            self.assertFalse(path.exists())
            self.assertFalse(any(self.timer_flags[name].values()))

    # 上次安装被打断时优先回退持久化的事务，下一次调用再安装。
    def test_pending_transaction_is_recovered_first(self):
        self.legacy_install()
        state = {
            "files": {str(self.service): install.capture_file(self.service)},
            "timers": {name: install.timer_state(name) for name in install.BACKUP_TIMERS},
            "applying": True,
        }
        self.journal.write_text(json.dumps(state), encoding="utf-8")
        self.service.write_bytes(b"continued partial installation")
        with patch.object(install, "probe_jobs") as probe:
            install.install(self.journal, with_logs=True)
            probe.assert_not_called()
        self.assertEqual(self.service.read_bytes(), b"old shell service")
        self.assertFalse(self.journal.exists())
        self.assertFalse(self.journal_config.exists())

    # 安装器对四项任务执行只读预检，由显式 service 启动执行维护。
    def test_probe_checks_all_jobs_without_running_them(self):
        result = SimpleNamespace(returncode=0, stdout="预检通过", stderr="")
        with patch.object(install.subprocess, "run", return_value=result) as run:
            install.probe_jobs()
        self.assertEqual(
            [call.args[0][-2:] for call in run.call_args_list],
            [[job, "--check"] for job in ("mysql", "tls", "cleanup-account", "cleanup-media")],
        )

    # 尊重 Nginx 未知或冲突规则，检查钩子中的命令不被误当轮转配置。
    def test_logrotate_limits_scope_and_preserves_hooks(self):
        original = NGINX_CONFIG.replace(b"echo 'keep old hook'", b"rotate 9 # hook")
        updated = install.nginx_retention(original)
        self.assertIn(b"rotate 9 # hook", updated)
        self.assertEqual(updated, install.nginx_retention(updated))
        with self.assertRaisesRegex(RuntimeError, "size"):
            install.nginx_retention(NGINX_CONFIG.replace(b"weekly", b"size 50M"))
        with self.assertRaisesRegex(RuntimeError, "唯一"):
            install.nginx_retention(NGINX_CONFIG + NGINX_CONFIG)


if __name__ == "__main__":
    unittest.main()
