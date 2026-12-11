"""在临时站点验证 PC 双构建发布、版本判断和回退。"""

from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

import release_admin as release


OLD = "1" * 40
NEW = "2" * 40


class AdminReleaseTests(unittest.TestCase):
    # 准备独立的正式与游客站点，所有文件操作限制在临时目录。
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.state = self.root / "state"
        self.state.mkdir()
        self.sites = {site: self.root / site for site in release.SITES}
        self.bundles = {site: self.root / output for site, output in release.ARTIFACTS.items()}
        self.mock("STATE", self.state)
        self.mock("SITES", self.sites)
        for site, live in self.sites.items():
            (live / "assets").mkdir(parents=True)
            (live / "index.html").write_bytes(f"previous-{site}".encode())
            (live / "assets/old.js").write_bytes(b"old asset")
            (live / "assets/obsolete.js").write_bytes(b"retained asset")
            self.prepare_bundle(site)
        previous = {site: ["assets/obsolete.js"] for site in self.sites}
        current = {site: ["assets/old.js"] for site in self.sites}
        self.revision = {"sha": OLD, "current": current, "previous": previous}
        (self.state / "revision.json").write_text(json.dumps(self.revision))

    # 替换当前用例需要模拟的工具与固定路径。
    def mock(self, name, new=None, **options):
        replacement = patch.object(release, name, new, **options) if new is not None else patch.object(release, name, **options)
        self.addCleanup(replacement.stop)
        return replacement.start()

    # 生成与真实 Vite 出包布局一致的最小产物。
    def prepare_bundle(self, site):
        folder = self.bundles[site]
        prefix = "/tourist" if site == "tourist" else ""
        (folder / "assets").mkdir(parents=True)
        (folder / "index.html").write_text(f'<script src="{prefix}/assets/new.js"></script>')
        (folder / "assets/new.js").write_bytes(f"new-{site}".encode())

    # 游客入口先就绪，正式入口再切换，两端都成功后推进静态版本。
    def test_switches_tourist_first_and_keeps_previous_assets(self):
        def verify(site, _html, _entries):
            if site == "tourist":
                self.assertEqual((self.sites["admin"] / "index.html").read_bytes(), b"previous-admin")

        probe = self.mock("probe", side_effect=verify)
        release.publish_assets(NEW, self.revision, self.bundles)
        self.assertEqual([call.args[0] for call in probe.call_args_list], ["tourist", "admin"])
        self.assertEqual(release.read_revision()["sha"], NEW)
        for live in self.sites.values():
            self.assertTrue((live / "assets/old.js").is_file())
            self.assertTrue((live / "assets/new.js").is_file())
            self.assertFalse((live / "assets/obsolete.js").exists())
        self.assertFalse((self.state / "pending.json").exists())

    # 第二个站点探针失败时恢复两边入口，删除本次未生效的新资源。
    def test_restores_both_indexes_after_failed_probe(self):
        self.mock("probe", side_effect=[None, RuntimeError("probe failed")])
        with self.assertRaisesRegex(RuntimeError, "probe failed"):
            release.publish_assets(NEW, self.revision, self.bundles)
        for site, live in self.sites.items():
            self.assertEqual((live / "index.html").read_bytes(), f"previous-{site}".encode())
            self.assertTrue((live / "assets/old.js").is_file())
            self.assertFalse((live / "assets/new.js").exists())
        self.assertEqual(release.read_revision()["sha"], OLD)

    # 首次发布游客页遇到路由问题时，回到发布前没有游客入口的状态。
    def test_restores_first_tourist_publish(self):
        index = self.sites["tourist"] / "index.html"
        index.unlink()
        self.mock("probe", side_effect=RuntimeError("missing nginx route"))
        with self.assertRaisesRegex(RuntimeError, "missing nginx route"):
            release.publish_assets(NEW, self.revision, self.bundles)
        self.assertFalse(index.exists())
        self.assertEqual((self.sites["admin"] / "index.html").read_bytes(), b"previous-admin")

    # 构建产物缺失时，在修改站点和创建恢复记录之前失败。
    def test_rejects_incomplete_bundle_before_changing_sites(self):
        (self.bundles["admin"] / "assets/new.js").unlink()
        with self.assertRaisesRegex(RuntimeError, "构建产物"):
            release.publish_assets(NEW, self.revision, self.bundles)
        self.assertFalse((self.state / "pending.json").exists())
        self.assertEqual((self.sites["tourist"] / "index.html").read_bytes(), b"previous-tourist")

    # 后端或文档改动不会触发 PC 构建，基准也不跟随后端 Git HEAD。
    def test_skips_docs_only_and_checks_static_baseline(self):
        mocked = self.mock("git", side_effect=[b"", b"", b"", b"apps/admin/README.md\0"])
        build = self.mock("build")
        with self.assertRaisesRegex(RuntimeError, "预检不一致"):
            release.publish(NEW, NEW)
        self.assertEqual(release.publish(OLD, NEW), OLD)
        build.assert_not_called()
        mocked.assert_any_call("比较 PC 累计改动", "diff", "--name-only", "-z", OLD, NEW, "--", "apps/admin/")

    # 若进程在切换入口时被终止，下次调用能用待完成记录恢复原页面。
    def test_recovers_interrupted_publish(self):
        self.mock("probe", side_effect=KeyboardInterrupt)
        with self.assertRaises(KeyboardInterrupt):
            release.publish_assets(NEW, self.revision, self.bundles)
        self.assertTrue((self.state / "pending.json").is_file())
        self.assertTrue(release.finish_pending())
        self.assertFalse((self.state / "pending.json").exists())
        self.assertEqual((self.sites["tourist"] / "index.html").read_bytes(), b"previous-tourist")
