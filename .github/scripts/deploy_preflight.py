"""预检测试发布目标和累计改动，只读取 Git 对象。"""

import argparse
import os
from pathlib import Path
import re
import subprocess

from ci_checks import select_checks


BACKEND_PREFIX = "apps/backend/"
DEPENDENCY_FILES = {
    f"{BACKEND_PREFIX}requirements.txt",
    f"{BACKEND_PREFIX}environment.yml",
}


# 读取本地 Git 历史，不更新索引或引用。
def git(*arguments):
    return subprocess.run(
        ["git", "--no-optional-locks", *arguments],
        capture_output=True,
        check=False,
    )


# 确认两个提交的先后关系，拒绝缺失或分叉的历史。
def require_ancestor(older, newer, message):
    if git("merge-base", "--is-ancestor", older, newer).returncode != 0:
        raise ValueError(message)


# 对比服务器当前提交和目标提交，保留目标之前的累计改动。
def compare(current_sha, release_sha):
    for label, sha in (("当前提交", current_sha), ("目标提交", release_sha)):
        if re.fullmatch(r"[0-9a-f]{40}", sha) is None:
            raise ValueError(f"{label}需要完整的 40 位 Git 提交号。")
        if git("cat-file", "-t", sha).stdout.strip() != b"commit":
            raise ValueError(f"{label}不在当前 Git 历史中。")

    require_ancestor(release_sha, "refs/remotes/origin/main", "目标提交不在 origin/main 上。")
    require_ancestor(current_sha, release_sha, "目标提交不能从服务器当前提交直接快进。")
    result = git("diff", "--name-only", "--no-renames", "-z", current_sha, release_sha, "--")
    if result.returncode != 0:
        raise ValueError("无法读取两个提交之间的变更。")

    paths = result.stdout.decode("utf-8", errors="replace").split("\0")
    return [path for path in paths if path]


# 标记后端部署需要复跑的检查，以及依赖和数据库升级门槛。
def backend_requirements(paths):
    schema = any(path.startswith(f"{BACKEND_PREFIX}sql/") for path in paths)
    dependencies = bool(DEPENDENCY_FILES.intersection(paths))
    backend = any(
        path.startswith(BACKEND_PREFIX)
        and not path.startswith(f"{BACKEND_PREFIX}tests/")
        and not path.endswith(".md")
        for path in paths
    )
    return {
        "backend_changes": backend,
        "mysql_checks": backend and "mysql" in select_checks(
            path for path in paths if path.startswith(BACKEND_PREFIX)
        ),
        "dependency_changes": dependencies,
        "sql_changes": schema,
    }


# 输出本轮目标、累计文件和是否需要进入后端发布步骤。
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current-sha", required=True, help="在测试 ECS 核对到的完整提交号")
    parser.add_argument("--release-sha", required=True, help="准备发布的完整提交号")
    parser.add_argument("--scope", choices=("backend", "admin"), default="backend")
    args = parser.parse_args()

    output_path = os.environ.get("GITHUB_OUTPUT")
    try:
        first_admin = args.scope == "admin" and args.current_sha == "none"
        paths = compare(args.release_sha if first_admin else args.current_sha, args.release_sha)
    except (ValueError, OSError) as error:
        message = str(error) if isinstance(error, ValueError) else "无法读取 Git 历史，请检查 Runner 仓库。"
        if output_path:
            with Path(output_path).open("a", encoding="utf-8") as output:
                output.write(f"error={message}\n")
        parser.exit(1, f"发布预检失败：{message}\n")

    if args.scope == "admin":
        changed = first_admin or any(path.startswith("apps/admin/") and not path.lower().endswith(".md") for path in paths)
        print(f"PC 当前静态版本 {args.current_sha}，目标 {args.release_sha}，需要发布 {changed}")
        if output_path:
            with Path(output_path).open("a", encoding="utf-8") as output:
                output.write(f"admin_changes={str(changed).lower()}\n")
        return

    checks = backend_requirements(paths)
    print(f"测试 ECS 当前提交 {args.current_sha}")
    print(f"目标提交 {args.release_sha}")
    print(f"累计改动 {len(paths)} 个文件")
    for path in paths:
        print(f"  {path!r}")
    print("后端源码有变更。" if checks["backend_changes"] else "无需重启后端。")
    if checks["dependency_changes"]:
        print("涉及后端依赖变更，发布前须处理运行环境。")
    if checks["sql_changes"]:
        print("涉及数据库 SQL，发布前须先核对协调更新流程。")

    if output_path:
        with Path(output_path).open("a", encoding="utf-8") as file:
            file.write(f"changed_count={len(paths)}\n")
            for name, value in checks.items():
                file.write(f"{name}={str(value).lower()}\n")


if __name__ == "__main__":
    main()
