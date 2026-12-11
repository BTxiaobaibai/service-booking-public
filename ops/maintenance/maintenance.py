"""测试环境维护入口：备份 MySQL、归档证书并运行到期数据清理。"""

import argparse
import importlib.util
import os
import re
import runpy
import stat
import subprocess
import sys
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path


PROJECT = Path("/opt/service-booking/apps/backend")
RELEASE_PYTHON = Path("/var/lib/service-booking-deploy/python/bin/python")
APP_PYTHON = str(RELEASE_PYTHON) if RELEASE_PYTHON.is_file() else "/opt/miniconda3/envs/service-booking/bin/python"
BACKUP_ROOT = Path("/var/backups/service-booking")
TLS_SOURCE = Path("/etc/service-booking/tls")
DB_LOCK = Path("/run/lock/service-booking-db.lock")
TLS_LOCK = Path("/run/lock/service-booking-tls.lock")
DB_NAME = "service_booking_test"
TEST_OSS_BUCKET_FILE = Path("/etc/service-booking/maintenance-oss-bucket")
CLEANUP_JOBS = {
    "cleanup-account": ("tasks.cleanup_account_data", ()),
    "cleanup-media": ("tasks.cleanup_media", ("--limit", "100")),
}
BEIJING = timezone(timedelta(hours=8))
DUMP_TIMEOUT = 900
RETENTION_DAYS = 14
CERT_VERSIONS = 2
SQL_NAME = re.compile(r"service_booking_test-\d{8}(?:-\d{6}|T\d{6,12}Z?)-[A-Za-z0-9]+\.sql")
CERT_NAME = re.compile(r"version-\d{8}T\d{6,15}Z")
DUMP_COMMAND = [
    "mysqldump", "--no-defaults", "--protocol=socket", "--user=root", "--single-transaction",
    "--no-tablespaces", "--set-gtid-purged=OFF",
]


# 在 journal 中记录安全摘要，外部工具的原始输出仅用于内部判断。
def run_tool(label, command, *, timeout=30, **options):
    try:
        return subprocess.run(command, check=True, timeout=timeout, **options)
    except subprocess.CalledProcessError as error:
        raise RuntimeError(f"{label}失败，退出码 {error.returncode}。") from None
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"{label}超时（{timeout} 秒）。") from None
    except FileNotFoundError:
        raise RuntimeError(f"未找到 {command[0]}，请核对服务器工具路径。") from None


# 让后端维护进程从项目的 .env 读取目标，避免被调用端环境覆盖。
def application_environment():
    return {
        name: value for name, value in os.environ.items()
        if name not in {"APP_ENV", "PYTHON_DOTENV_DISABLED", "PYTHONPATH", "PYTHONHOME"}
        and not name.startswith(("DB_", "OSS_"))
    }


# 维护只允许操作 ECS 本机的测试数据库。
def verify_database_target(environment, host, port, database):
    if (
        environment != "test" or host not in {"127.0.0.1", "localhost"}
        or str(port) != "3306" or database != DB_NAME
    ):
        raise RuntimeError("目标须为 test 环境、本机 MySQL 3306 和 service_booking_test。")


# 用后端账号读取应用配置，核对备份和安装的目标环境。
def verify_test_target():
    command = [
        "runuser", "-u", "service-booking", "--", APP_PYTHON, "-B", "-c",
        "from config.app_config import APP_ENV, DB_HOST, DB_PORT, DB_NAME; "
        "print(APP_ENV, DB_HOST, DB_PORT, DB_NAME)",
    ]
    result = run_tool(
        "核对后端环境", command, cwd=PROJECT, env=application_environment(), capture_output=True, text=True,
    ).stdout.split()
    if len(result) != 4:
        raise RuntimeError("无法确认后端的测试环境和数据库目标。")
    verify_database_target(*result)


# 由 root 读取维护入口，再通过标准输入交给后端账号执行，无需开放安装目录。
def run_cleanup_job(job, *, check):
    command = [
        "runuser", "-u", "service-booking", "--", APP_PYTHON, "-B", "-",
        job, "--cleanup-worker",
    ]
    if check:
        command.append("--check")
    run_tool(
        job, command, cwd=PROJECT, env=application_environment(), timeout=30 if check else None,
        input=Path(__file__).read_bytes(),
    )


# 在加载清理模块的进程内核对真实目标，安装预检只读配置和模块位置。
def run_cleanup_worker(job, *, check):
    import pwd

    if os.geteuid() != pwd.getpwnam("service-booking").pw_uid:
        raise RuntimeError("清理任务须由 service-booking 账号运行。")
    sys.path.insert(0, str(PROJECT))
    try:
        from config import app_config
    except Exception as error:
        raise RuntimeError(f"读取后端配置失败（{type(error).__name__}）。") from None

    verify_database_target(app_config.APP_ENV, app_config.DB_HOST, app_config.DB_PORT, app_config.DB_NAME)
    try:
        expected_bucket = TEST_OSS_BUCKET_FILE.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        raise RuntimeError("无法读取维护任务专用的测试桶配置。") from None
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", expected_bucket):
        raise RuntimeError("维护任务专用的测试桶配置无效。")
    if app_config.OSS_BUCKET_NAME != expected_bucket:
        raise RuntimeError("OSS 目标与维护任务专用的测试桶配置不一致。")
    module, options = CLEANUP_JOBS[job]
    if check:
        try:
            available = importlib.util.find_spec(module) is not None
        except ModuleNotFoundError:
            available = False
        if not available:
            raise RuntimeError(f"后端缺少清理命令 {module}。")
        print(f"{job} 预检通过：测试库、测试桶和清理入口符合预期。")
        return

    print(f"当前目标：{app_config.APP_ENV} {app_config.DB_NAME}，已核对测试 OSS 桶。", flush=True)
    previous_argv = sys.argv
    try:
        sys.argv = [module, *options]
        runpy.run_module(module, run_name="__main__", alter_sys=True)
    except Exception as error:
        raise RuntimeError(f"执行 {module} 失败（{type(error).__name__}）。") from None
    finally:
        sys.argv = previous_argv


# 核对 MySQL socket 对应的实例端口，避免导出另一实例上的同名库。
def verify_mysql_socket():
    command = [
        "mysql", "--no-defaults", "--protocol=socket", "--user=root", "--batch",
        "--skip-column-names", f"--database={DB_NAME}", "--execute=SELECT @@port",
    ]
    result = run_tool("核对 MySQL 实例", command, capture_output=True, text=True)
    if result.stdout.strip() != "3306":
        raise RuntimeError("MySQL socket 的实例端口与测试后端配置不一致。")


# 建立私有归档目录，兼容旧方案创建的 root 目录并收紧读取权限。
def private_directory(path):
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
        raise RuntimeError(f"归档目录须由 root 管理，其他用户不可写，请检查 {path}。")
    if stat.S_IMODE(info.st_mode) != 0o700:
        path.chmod(0o700)
    return path


# 同一类任务只允许一个进程操作，数据库锁也由结构升级命令使用。
@contextmanager
def process_lock(path):
    import fcntl

    flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW
    with os.fdopen(os.open(path, flags, 0o600), "a+b") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0:
            raise RuntimeError(f"维护锁须为 root 管理的普通文件，请检查 {path}。")
        if stat.S_IMODE(info.st_mode) != 0o600:
            os.fchmod(handle.fileno(), 0o600)
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True


# 将归档改名写入磁盘再开始过期清理，系统中断时保留已完成的版本。
def sync_directory(path):
    if hasattr(os, "O_DIRECTORY"):
        descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


# 找出本任务的有效备份，按修改时间比较日期与保留期。
def existing_backups(directory):
    for path in directory.iterdir():
        if SQL_NAME.fullmatch(path.name):
            info = path.lstat()
            if stat.S_ISREG(info.st_mode) and info.st_size:
                yield path, datetime.fromtimestamp(info.st_mtime, BEIJING)


# 使用临时文件导出完整测试库，验证后原子改名，再清理过期副本。
def backup_database(directory, now, *, force=False):
    backups = list(existing_backups(directory))
    if not force and any(saved.date() == now.date() for _, saved in backups):
        print("数据库备份：成功 0，跳过 1，失败 0。北京时间今天已有成功备份。")
        return

    suffix = uuid.uuid4().hex[:8]
    name = f"{DB_NAME}-{now:%Y%m%dT%H%M%S%f}-{suffix}.sql"
    backup = directory / name
    partial = backup.with_suffix(".sql.part")
    try:
        with partial.open("xb") as output:
            run_tool(
                "MySQL 导出", DUMP_COMMAND + [DB_NAME], timeout=DUMP_TIMEOUT,
                stdout=output, stderr=subprocess.PIPE,
            )
            output.flush()
            if output.tell() == 0:
                raise RuntimeError("MySQL 导出的 SQL 文件为空。")
            os.fsync(output.fileno())
        partial.replace(backup)
        sync_directory(directory)
    finally:
        partial.unlink(missing_ok=True)

    cutoff = now - timedelta(days=RETENTION_DAYS)
    removed = 0
    for path, saved in backups:
        if saved < cutoff:
            path.unlink(missing_ok=True)
            removed += 1
    print(f"数据库备份：成功 1，跳过 0，失败 0，清理 {removed}。{backup}")


# 读取两份 PEM，并从公钥核对证书和私钥确实配对。
def read_certificate_pair(site):
    cert = (TLS_SOURCE / f"{site}.fullchain.pem").read_bytes()
    key = (TLS_SOURCE / f"{site}.key").read_bytes()
    cert_public = run_tool(
        f"{site} 证书校验", ["openssl", "x509", "-noout", "-pubkey"],
        input=cert, capture_output=True,
    ).stdout
    key_public = run_tool(
        f"{site} 私钥校验", ["openssl", "pkey", "-pubout", "-passin", "pass:"],
        input=key, capture_output=True,
    ).stdout
    if not cert_public or cert_public != key_public:
        raise RuntimeError(f"{site} 的证书和私钥不匹配。")
    return cert, key


# 归档变化后的配对文件，再移除旧版本；只清理本任务管理的归档目录。
def archive_certificate(directory, pair, now):
    names = ("fullchain.pem", "privkey.pem")
    versions = sorted(
        (path for path in directory.iterdir()
         if CERT_NAME.fullmatch(path.name) and path.is_dir() and not path.is_symlink()
         and all((path / name).is_file() and not (path / name).is_symlink() for name in names)),
        reverse=True,
    )
    if versions and all((versions[0] / name).read_bytes() == value for name, value in zip(names, pair)):
        print(f"{directory.name}：证书无变更。")
        return False

    snapshot = directory / f"version-{now:%Y%m%dT%H%M%S%fZ}"
    with tempfile.TemporaryDirectory(prefix=".incoming-", dir=directory) as work:
        staging = Path(work) / "snapshot"
        staging.mkdir(mode=0o700)
        for name, value in zip(names, pair):
            with (staging / name).open("xb") as handle:
                handle.write(value)
                handle.flush()
                os.fsync(handle.fileno())
        staging.rename(snapshot)
        sync_directory(directory)

    for old in versions[CERT_VERSIONS - 1:]:
        if {item.name for item in old.iterdir()} == set(names):
            for name in names:
                (old / name).unlink()
            old.rmdir()
    print(f"{directory.name}：已归档到 {snapshot}。")
    return True


# 发起备份、清理或预检，数据库类维护任务互斥。
def execute(args):
    if args.job not in CLEANUP_JOBS:
        verify_test_target()
    lock = TLS_LOCK if args.job == "tls" else DB_LOCK
    with process_lock(lock) as acquired:
        if not acquired:
            message = "维护锁正在使用。"
            if args.check or args.force:
                raise RuntimeError(message + "请等当前操作结束后再执行。")
            print(message + "本次跳过 1。")
            return

        if args.job in CLEANUP_JOBS:
            run_cleanup_job(args.job, check=args.check)
            return

        if args.job == "mysql":
            verify_mysql_socket()
            if args.check:
                run_tool(
                    "MySQL 导出预检", DUMP_COMMAND + ["--no-data", DB_NAME],
                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                )
                print("MySQL 预检通过：目标实例、测试库和结构导出可用。")
                return
            directory = private_directory(private_directory(BACKUP_ROOT) / "mysql")
            backup_database(directory, datetime.now(BEIJING), force=args.force)
            return

        pairs = {site: read_certificate_pair(site) for site in ("api", "admin")}
        if args.check:
            print("证书预检通过：API 和 PC 后台各有一组有效配对的文件。")
            return
        directory = private_directory(private_directory(BACKUP_ROOT) / "tls")
        archived = sum(
            archive_certificate(private_directory(directory / site), pair, datetime.now(timezone.utc))
            for site, pair in pairs.items()
        )
        print(f"证书归档：成功 {archived}，跳过 {len(pairs) - archived}，失败 0。")


# 解析维护入口参数，输出可交给 systemd 检查的退出状态。
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", choices=("mysql", "tls", *CLEANUP_JOBS))
    parser.add_argument("--cleanup-worker", action="store_true", help=argparse.SUPPRESS)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="只验证依赖与目标，不执行写入")
    mode.add_argument("--force", action="store_true", help="MySQL 当天已有备份时再导出一份")
    args = parser.parse_args()
    if args.force and args.job != "mysql":
        parser.error("--force 只用于 MySQL 备份")
    if args.cleanup_worker and args.job not in CLEANUP_JOBS:
        parser.error("--cleanup-worker 只用于清理任务")
    try:
        if args.cleanup_worker:
            run_cleanup_worker(args.job, check=args.check)
            return 0
        if not hasattr(os, "geteuid") or os.geteuid() != 0:
            raise RuntimeError("请在测试 ECS 上通过 sudo 或 systemd 运行。")
        os.umask(0o077)
        execute(args)
    except (OSError, RuntimeError) as error:
        print(f"{args.job} 未完成，失败 1：{error}。请核对后重新运行，详细记录见对应 service 的 journal。", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
