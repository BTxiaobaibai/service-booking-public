"""根据 Git 变更选择 CI 任务，并检查所有选中的任务都已成功执行。"""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys


JOBS = ("backend", "mysql", "client", "admin", "smoke", "maintenance", "docs")
CHECKS = (*JOBS, "schema")
BACKEND = "apps/backend/"
SHARED_CONFIG = {".editorconfig", ".gitattributes", ".gitignore"}
SHARED_CONTRACT = {
    "main.py", "security.py", "error_codes.py", "exception_handlers.py", "config/app_config.py", "integrations/oss.py",
}
CLIENT_CONTRACT = {
    "routers/wechat_auth.py", "routers/wechat_profile.py", "schemas/wechat_profile.py",
    "services/wechat_auth.py", "services/wechat_profile.py", "integrations/wechat.py",
}
ADMIN_CONTRACT = {"routers/auth.py", "routers/audit_log.py", "schemas/audit_log.py", "services/audit_log.py"}
BOOKING_SERVICES = {
    "booking", "booking_management", "booking_operations", "booking_restrictions", "customer_booking",
}
MYSQL_SERVICES = BOOKING_SERVICES | {"account_closure", "content", "media", "profile", "retained_restrictions", "wechat_profile"}
SHARED_SERVICES = BOOKING_SERVICES | {"account_closure", "auth", "content", "images", "media", "profile"}
MYSQL_SETUP = {"config/app_config.py", "requirements.txt", "tests/requirements.txt", "tests/conftest.py", "tests/pytest.ini"}


# 根据后端文件所在层及接口归属补充真实 MySQL 和前端检查。
def backend_checks(path):
    checks = {"backend"}
    if path.startswith(("sql/", "tests/mysql/")):
        checks.update(("mysql", "schema"))

    service = Path(path).stem if path.startswith("services/") else ""
    if (
        path.startswith(("db/", "models/", "crud/"))
        or service in MYSQL_SERVICES
        or path in MYSQL_SETUP
        or (path.startswith("tests/") and path.endswith("_mysql.py"))
    ):
        checks.add("mysql")

    if path in CLIENT_CONTRACT:
        checks.add("client")
    elif path in ADMIN_CONTRACT:
        checks.add("admin")
    elif path.startswith(("routers/", "schemas/")) or path in SHARED_CONTRACT or service in SHARED_SERVICES:
        checks.update(("client", "admin"))
    return checks


# 合并路径对应的检查。无法判定归属时让本轮执行所有检查。
def select_checks(paths):
    checks = set()
    for path in paths:
        if path.startswith(".github/") or path in SHARED_CONFIG:
            return set(CHECKS)
        if path.lower().endswith(".md") or path.startswith(("docs/", "design/", "tests/docs/")):
            checks.add("docs")
        elif path.startswith("tests/smoke/"):
            checks.add("smoke")
        elif path.startswith(("apps/client/", "apps/admin/")):
            checks.add(path.split("/")[1])
        elif path.startswith(BACKEND):
            checks.update(backend_checks(path.removeprefix(BACKEND)))
        elif path.startswith("ops/maintenance/"):
            checks.add("maintenance")
        else:
            return set(CHECKS)
    return checks


# 按事件获取比较范围，拒绝空起点并在历史不可用时交回全量检查。
def changed_paths(event_name, payload):
    if event_name == "push":
        base, head = payload.get("before"), payload.get("after")
        separator = ".."
    elif event_name == "pull_request":
        pull_request = payload.get("pull_request", {})
        base = pull_request.get("base", {}).get("sha")
        head = pull_request.get("head", {}).get("sha")
        separator = "..."
    else:
        return None

    if any(not sha or not re.fullmatch(r"[0-9a-f]{40}", sha) or sha == "0" * 40 for sha in (base, head)):
        return None
    result = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "-z", f"{base}{separator}{head}", "--"],
        capture_output=True,
    )
    if result.returncode:
        return None
    return [path.decode("utf-8", errors="surrogateescape") for path in result.stdout.split(b"\0") if path]


# 在 GitHub Actions 输出每组检查的启用标记，供各 job 独立判断。
def plan():
    event = os.environ["GITHUB_EVENT_NAME"]
    payload = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    paths = changed_paths(event, payload)
    print("手动触发或无法比较提交，执行全量检查。" if paths is None else f"已核对 {len(paths)} 个变更路径。")
    selected = set(CHECKS) if paths is None else select_checks(paths)
    print("启用检查 " + ("、".join(check for check in CHECKS if check in selected) or "无文件变更"))
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        for check in CHECKS:
            output.write(f"{check}={str(check in selected).lower()}\n")


# 所有已选任务必须成功，只有按路径未选中的任务可以跳过。
def report(needs):
    plan_state = needs.get("plan", {})
    flags = plan_state.get("outputs", {})
    if plan_state.get("result") != "success" or any(flags.get(name) not in {"true", "false"} for name in CHECKS):
        return ["路径判定未成功，无法确认本轮检查完整。"], 1
    if flags["schema"] == "true" and flags["mysql"] != "true":
        return ["SQL 升级检查须参与 MySQL 任务，本轮检查配置不完整。"], 1

    rows = ["| 检查 | 选择 | 结果 |", "| --- | --- | --- |"]
    passed = True
    for job in JOBS:
        selected = flags[job] == "true"
        result = needs.get(job, {}).get("result", "missing")
        passed &= result == ("success" if selected else "skipped")
        rows.append(f"| {job} | {'运行' if selected else '按路径跳过'} | {result} |")
    rows.append(f"\nSQL 初始化和升级检查 {'已纳入 MySQL 任务' if flags['schema'] == 'true' else '按路径跳过'}。")
    return rows, 0 if passed else 1


# 进入路径判定或汇总模式，失败返回非零状态给 Actions。
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("plan", "report"))
    if parser.parse_args().command == "plan":
        plan()
        return 0

    rows, status = report(json.loads(os.environ["CI_NEEDS"]))
    summary = "\n".join(rows) + "\n"
    print(summary)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as output:
        output.write(summary)
    return status


if __name__ == "__main__":
    sys.exit(main())
