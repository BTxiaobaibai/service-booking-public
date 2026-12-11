#!/usr/bin/python3 -I
# 在测试 ECS 分派发布任务，并按累计变更更新后端依赖和数据库。
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import signal
import urllib.request
import time


LIBEXEC = Path("/usr/local/libexec/service-booking")
REPO = Path("/opt/service-booking")
STATE = Path("/var/lib/service-booking-deploy")
DEPLOY_USER = "service-booking-preflight"
SERVICE = "service-booking-backend.service"
BACKEND = "apps/backend/"
ENVIRONMENT = STATE / "python"
ENVS = STATE / "envs"
PENDING_SCHEMA = STATE / "schema-pending"
DATABASE = "service_booking_test"
ORIGIN = "git@github.com:BTxiaobaibai/service-booking.git"
SHA = r"[0-9a-f]{40}"
PROBES = (
    "http://127.0.0.1:8000/ready",
    "https://booking-api.ruoyaoankangtang.cn/health",
)
SAFE_ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8"}


# 在 ECS 本机保留工具诊断，向云助手只返回脱敏后的发布阶段。
def run(label, *args, timeout=30, **options):
    command = [str(arg) for arg in args]
    try:
        with tempfile.TemporaryFile() as errors:
            result = subprocess.run(
                command, cwd="/", env=SAFE_ENV, timeout=timeout, stdout=subprocess.PIPE,
                stderr=errors, check=False, umask=0o022, **options,
            )
            if result.returncode != 0:
                errors.seek(max(0, errors.tell() - 8192))
                subprocess.run(
                    ["/usr/bin/logger", "-t", "service-booking-deploy"],
                    env=SAFE_ENV, input=errors.read(), timeout=5, check=False,
                )
                raise RuntimeError(f"{label}失败（退出 {result.returncode}）")
            return result.stdout
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"{label}超时（{timeout} 秒）") from None


# 把 Git、依赖安装和 SQL 执行留在已有 Linux 普通账号下。
def deploy_user(label, *args, **options):
    return run(label, "/usr/sbin/runuser", "-u", DEPLOY_USER, "--", "/usr/bin/env", f"HOME={STATE}/home", *args, **options)


# 从固定的 GitHub 仓库拉取，只使用测试 ECS 的仓库只读密钥。
def git(*args):
    ssh = (
        f"/usr/bin/ssh -F /dev/null -i {STATE}/github "
        f"-o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes "
        f"-o UserKnownHostsFile={STATE}/known_hosts -o ConnectTimeout=12"
    )
    return deploy_user(
        "Git", f"GIT_SSH_COMMAND={ssh}", "GIT_TERMINAL_PROMPT=0",
        "/usr/bin/git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
        "-C", REPO, *args,
    )


# 在写入前确认服务器仍处在预检看到的提交和工作区状态。
def verify_checkout(expected):
    if git("symbolic-ref", "HEAD").strip() != b"refs/heads/main":
        raise RuntimeError("测试 ECS 当前分支须为 main")
    if git("rev-parse", "HEAD").decode("ascii").strip() != expected:
        raise RuntimeError("ECS 当前提交已变化，请重新运行发布预检")
    changes = git("status", "--porcelain=v1", "--untracked-files=all", "--ignore-submodules=none")
    logs = REPO / BACKEND / "logs"
    if changes == b"?? apps/backend/logs\n" and logs.is_symlink() and logs.resolve() == Path("/var/log/service-booking"):
        changes = b""
    if changes:
        raise RuntimeError("ECS 工作区有待处理的改动，请在服务器核对 git status")


# 区分源码、Python 环境与当前版本的数据库升级入口。
def classify(paths):
    schema = f"{BACKEND}sql/init.sql"
    backend = any(
        path.startswith(BACKEND) and not path.startswith(f"{BACKEND}tests/") and not path.endswith(".md")
        for path in paths
    )
    dependencies = any(path in {f"{BACKEND}environment.yml", f"{BACKEND}requirements.txt"} for path in paths)
    sql = [path for path in paths if path.startswith(f"{BACKEND}sql/")]
    if sql and schema not in sql:
        raise RuntimeError("SQL 目录有变化，请确认升级已写入 init.sql")
    return backend, dependencies, schema in sql


# 从锁定提交提取依赖清单，准备独立环境，保留当前服务可用的旧环境。
def prepare_python(release):
    import pwd

    user = pwd.getpwnam(DEPLOY_USER)
    directory = Path(tempfile.mkdtemp(prefix=f"{release[:12]}-", dir=ENVS))
    directory.chmod(0o755)
    os.chown(directory, user.pw_uid, user.pw_gid)
    candidate = directory / "runtime"
    try:
        with tempfile.TemporaryDirectory(prefix="dependencies-", dir=STATE) as folder:
            manifests = Path(folder)
            manifests.chmod(0o755)
            for name in ("environment.yml", "requirements.txt"):
                manifest = manifests / name
                manifest.write_bytes(git("show", f"{release}:{BACKEND}{name}"))
                manifest.chmod(0o644)
            cache = manifests / "conda-cache"
            cache.mkdir(mode=0o700)
            os.chown(cache, user.pw_uid, user.pw_gid)
            deploy_user(
                "准备 Python 环境", f"CONDA_PKGS_DIRS={cache}", "CONDA_ALWAYS_COPY=true",
                "/opt/miniconda3/bin/conda", "env", "create", "-y",
                "--prefix", candidate, "--file", manifests / "environment.yml", timeout=420,
            )
            python = candidate / "bin/python"
            deploy_user(
                "安装 Python 依赖", python, "-I", "-m", "pip", "install", "--no-cache-dir",
                "-r", manifests / "requirements.txt", timeout=270,
            )
            deploy_user("核对 Python 依赖", python, "-I", "-m", "pip", "check", timeout=45)
    except BaseException:
        shutil.rmtree(directory)
        raise
    return candidate


# 原子切换 systemd 使用的 Python 路径，避免读到未完成的环境。
def switch_python(destination):
    temporary = STATE / ".python-next"
    temporary.unlink(missing_ok=True)
    temporary.symlink_to(destination)
    os.replace(temporary, ENVIRONMENT)


# 从已安装的维护入口复用环境核对、数据库锁及相同保留期的备份。
def load_maintenance():
    source = LIBEXEC / "maintenance.py"
    spec = importlib.util.spec_from_file_location("booking_maintenance", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# 以仅有测试库权限的本机 MySQL 账号执行 SQL，并核对升级结果。
def apply_schema(script):
    result = deploy_user(
        "升级测试库", "/usr/bin/mysql", "--no-defaults", "--binary-mode", "--protocol=socket",
        f"--user={DEPLOY_USER}", f"--database={DATABASE}",
        "--default-character-set=utf8mb4", "--batch", "--skip-column-names", "--skip-reconnect",
        input=script, timeout=300,
    ).decode("utf-8").splitlines()
    if len(result) != 1 or not re.fullmatch(r"service_booking_test\t(upgraded|up_to_date)\t\d+\t\d+", result[0]):
        raise RuntimeError("测试库未返回既有库升级或结构已最新的结果")
    return result[0].split("\t")[1]


# 等待本机后端和公网入口均可用，再宣布发布完成。
def verify_service():
    for url in PROBES:
        for attempt in range(8):
            try:
                with urllib.request.urlopen(url, timeout=5) as response:
                    if json.load(response).get("status") == "ok":
                        break
            except (OSError, ValueError, AttributeError):
                pass
            if attempt < 7:
                time.sleep(1)
        else:
            raise RuntimeError(f"服务探针未通过（{url}）")


# 只在独立目录内清理旧 Python 环境，保留当前环境和上一套。
def prune_python(keep):
    for directory in ENVS.iterdir():
        if re.fullmatch(r"[0-9a-f]{12}-[a-z0-9_]+", directory.name) and directory / "runtime" not in keep:
            if directory.is_dir() and not directory.is_symlink():
                shutil.rmtree(directory)


# 写入前已核对目标和测试环境。数据库一旦开始改动，失败时保持停写并保留证据。
def publish(current, release, maintenance):
    if PENDING_SCHEMA.exists():
        raise RuntimeError(f"上次数据库发布仍待处理，请检查 {PENDING_SCHEMA}")
    verify_checkout(current)
    git("fetch", "--no-tags", ORIGIN, "+refs/heads/main:refs/remotes/origin/main")
    git("merge-base", "--is-ancestor", release, "refs/remotes/origin/main")
    git("merge-base", "--is-ancestor", current, release)
    paths = git("diff", "--name-only", "--no-renames", "-z", current, release, "--")
    backend, dependencies, schema = classify(paths.decode("utf-8", errors="replace").split("\0"))
    if not backend:
        return f"result=skipped\ncurrent_sha={current}"
    old_python = ENVIRONMENT.resolve(strict=True)
    maintenance.APP_PYTHON = str(old_python / "bin/python")
    maintenance.verify_test_target()
    candidate = prepare_python(release) if dependencies else None
    moved = False
    stopped = False
    schema_started = False
    try:
        if schema:
            script = git("show", f"{release}:{BACKEND}sql/init.sql")
            if not script.strip():
                raise RuntimeError("目标 init.sql 为空")
            existing_database = deploy_user(
                "核对 MySQL 发布账号", "/usr/bin/mysql", "--no-defaults", "--protocol=socket",
                f"--user={DEPLOY_USER}", f"--database={DATABASE}", "--batch", "--skip-column-names",
                "--execute=SELECT EXISTS (SELECT 1 FROM information_schema.TABLES "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users')",
            )
            if existing_database.strip() != b"1":
                raise RuntimeError("目标测试库尚未完成首次初始化")
        verify_checkout(current)
        stopped = True
        run("停止后端", "/usr/bin/systemctl", "stop", SERVICE, timeout=75)
        if schema:
            directory = maintenance.private_directory(maintenance.BACKUP_ROOT / "mysql")
            maintenance.backup_database(directory, maintenance.datetime.now(maintenance.BEIJING), force=True)
        git("merge", "--ff-only", release)
        moved = True
        verify_checkout(release)
        if candidate:
            switch_python(candidate)
        if schema:
            with PENDING_SCHEMA.open("x") as marker:
                marker.write(f"previous={current}\ntarget={release}\n")
                marker.flush()
                os.fsync(marker.fileno())
            schema_started = True
            maintenance.sync_directory(STATE)
            print(f"schema={apply_schema(script)}", flush=True)
        run("启动后端", "/usr/bin/systemctl", "start", SERVICE, timeout=75)
        verify_service()
        if schema_started:
            PENDING_SCHEMA.unlink()
    except Exception as error:
        if schema_started:
            try:
                run("保持后端停写", "/usr/bin/systemctl", "stop", SERVICE, timeout=75)
            except RuntimeError as stop_error:
                raise RuntimeError(f"{error}。{stop_error}，请立即检查服务及 {PENDING_SCHEMA}") from None
            raise RuntimeError(f"{error}。数据库可能已部分更新，后端已停止。见 {PENDING_SCHEMA} 和本次备份") from None
        try:
            if moved:
                run("停止待回退后端", "/usr/bin/systemctl", "stop", SERVICE, timeout=75)
                git("reset", "--keep", current)
                if candidate:
                    switch_python(old_python)
            if stopped:
                run("恢复上一版后端", "/usr/bin/systemctl", "start", SERVICE, timeout=75)
                verify_service()
                print("rollback=ok", flush=True)
        except (RuntimeError, OSError) as rollback_error:
            raise RuntimeError(f"{error}。恢复上一版时失败：{rollback_error}") from None
        if candidate:
            shutil.rmtree(candidate.parent)
        raise
    if candidate:
        try:
            prune_python({candidate, old_python})
        except OSError:
            print("environment_cleanup=pending", flush=True)
    return f"result=released\ncurrent_sha={release}"


# 收到终止信号时走当前阶段的退出与回退逻辑。
def interrupted(_signal, _frame):
    raise RuntimeError("发布收到终止信号")


# 复用原云助手的两个参数，将 PC 任务交给普通发布用户执行。
def dispatch_admin(current, release):
    command = [
        "/usr/sbin/runuser", "-u", DEPLOY_USER, "--", "/usr/bin/python3", "-I", "-B",
        "-", current, release,
    ]
    # 安装目录只需管理员可读，普通用户从标准输入读取固定程序。
    source = (LIBEXEC / "release_admin.py").read_bytes()
    return subprocess.run(command, cwd="/", env=SAFE_ENV, input=source, check=False).returncode


# 校验提交号和执行身份，串行运行发布并向云助手输出最终状态。
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("current_sha")
    parser.add_argument("release_sha")
    args = parser.parse_args()
    if os.geteuid() != 0 or os.environ.get("SUDO_USER") != DEPLOY_USER:
        parser.exit(1, "须由测试发布账号调用已安装的发布入口。\n")
    admin = re.fullmatch(rf"pc:(state|none|{SHA})", args.current_sha)
    current_ok = admin or re.fullmatch(SHA, args.current_sha)
    if not current_ok or not re.fullmatch(SHA, args.release_sha):
        parser.exit(1, "当前和目标提交须是 40 位 Git 提交号。\n")
    signal.signal(signal.SIGTERM, interrupted)
    os.umask(0o077)
    try:
        maintenance = load_maintenance()
        with maintenance.process_lock(STATE / "release.lock") as ready:
            if not ready:
                raise RuntimeError("已有发布正在执行")
            if admin:
                return dispatch_admin(admin.group(1), args.release_sha)
            with maintenance.process_lock(maintenance.DB_LOCK) as db_ready:
                if not db_ready:
                    raise RuntimeError("数据库维护正在执行，请稍后重试")
                print(publish(args.current_sha, args.release_sha, maintenance), flush=True)
    except (RuntimeError, OSError, ValueError) as error:
        parser.exit(1, f"发布停止：{error}。诊断见 ECS journalctl -t service-booking-deploy。\n")


if __name__ == "__main__":
    sys.exit(main())
