"""用临时 Git 仓库验证测试 CD 的范围和版本保护。"""

from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from deploy_preflight import backend_requirements, compare


class DeployPreflightTests(unittest.TestCase):
    # 准备一条包含文档、后端和更晚提交的部署历史。
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.git("init", "-b", "main")
        self.git("config", "user.name", "CD test")
        self.git("config", "user.email", "cd-test@example.invalid")
        self.root_sha = self.commit_file("README.md", "initial")
        self.docs_sha = self.commit_file("docs/status.md", "docs")
        self.backend_sha = self.commit_file("apps/backend/main.py", "backend")
        self.latest_sha = self.commit_file("later.txt", "later")
        self.git("update-ref", "refs/remotes/origin/main", self.latest_sha)
        git_patch = patch("deploy_preflight.git", side_effect=self.run_git)
        git_patch.start()
        self.addCleanup(git_patch.stop)

    # 在测试仓库运行脚本中的只读 Git 命令。
    def run_git(self, *arguments):
        return subprocess.run(
            ["git", "--no-optional-locks", *arguments],
            cwd=self.root,
            capture_output=True,
            check=False,
        )

    # 执行测试仓库的准备命令，确保每个提交确实创建。
    def git(self, *arguments):
        result = self.run_git(*arguments)
        result.check_returncode()
        return result.stdout.decode("utf-8").strip()

    # 写入一个测试文件并提交，返回完整提交号。
    def commit_file(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        self.git("add", "--", path)
        self.git("commit", "-m", text)
        return self.git("rev-parse", "HEAD")

    # 验证旧文档会随目标源码同步，目标之后的提交留给下一次发布。
    def test_compares_every_change_until_the_selected_commit(self):
        self.assertEqual(
            compare(self.root_sha, self.backend_sha),
            ["apps/backend/main.py", "docs/status.md"],
        )
        self.assertEqual(self.git("rev-parse", "HEAD"), self.latest_sha)

    # 验证只改文档或已在目标版本时无需后端更新。
    def test_docs_only_and_repeat_release(self):
        self.assertFalse(backend_requirements(compare(self.root_sha, self.docs_sha))["backend_changes"])
        self.assertEqual(compare(self.latest_sha, self.latest_sha), [])

    # 验证后端、依赖和 SQL 的发布信号。
    def test_reports_backend_dependencies_and_sql(self):
        self.assertEqual(
            backend_requirements(["apps/backend/requirements.txt", "apps/backend/sql/init.sql"]),
            {
                "backend_changes": True,
                "mysql_checks": True,
                "dependency_changes": True,
                "sql_changes": True,
            },
        )
        self.assertTrue(backend_requirements(["apps/backend/models/appointment.py"])["mysql_checks"])
        self.assertFalse(backend_requirements(["apps/backend/utils/display.py"])["mysql_checks"])

    # 拒绝从较新的服务器版本倒退到旧提交。
    def test_rejects_non_fast_forward(self):
        with self.assertRaisesRegex(ValueError, "不能从服务器当前提交直接快进"):
            compare(self.latest_sha, self.backend_sha)

    # 拒绝只在其他分支上的目标提交。
    def test_rejects_target_outside_main(self):
        self.git("switch", "-c", "other")
        other = self.commit_file("other.txt", "other")
        with self.assertRaisesRegex(ValueError, "目标提交不在 origin/main 上"):
            compare(self.root_sha, other)

    # 提交号不能使用短哈希或任意分支名。
    def test_rejects_non_sha_input(self):
        with self.assertRaisesRegex(ValueError, "40 位"):
            compare(self.root_sha, "origin/main")
