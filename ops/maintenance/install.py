"""安装或更新测试环境维护入口，失败时恢复旧文件与定时器状态。"""

import argparse
import base64
import json
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from maintenance import BACKUP_ROOT, CLEANUP_JOBS, private_directory, process_lock, sync_directory, verify_test_target


SOURCE = Path(__file__).resolve().parent
SCRIPT = Path("/usr/local/libexec/service-booking/maintenance.py")
UNIT_DIR = Path("/etc/systemd/system")
SERVICE = UNIT_DIR / "service-booking-maintenance@.service"
TIMER = UNIT_DIR / "service-booking-maintenance@.timer"
JOURNAL = Path("/etc/systemd/journald.conf.d/90-service-booking-retention.conf")
NGINX = Path("/etc/logrotate.d/nginx")
INSTALL_LOCK = Path("/run/lock/service-booking-maintenance-install.lock")
BACKUP_JOBS = ("mysql", "tls")
BACKUP_TIMERS = {
    f"service-booking-maintenance@{job}.timer": f"service-booking-maintenance@{job}.service"
    for job in BACKUP_JOBS
}
CLEANUP_TIMERS = {
    f"service-booking-{job}.timer": f"service-booking-maintenance@{job}.service"
    for job in CLEANUP_JOBS
}
UNIT_FILES = (SERVICE, TIMER, *(UNIT_DIR / name for name in CLEANUP_TIMERS))
TIMER_SERVICES = {**BACKUP_TIMERS, **CLEANUP_TIMERS}
TIMER_NAMES = tuple(TIMER_SERVICES)
RUNNING = {"activating", "active", "deactivating", "reloading", "refreshing"}
WAIT_SECONDS = 120
ROOT_FILES = {SCRIPT, *UNIT_FILES, JOURNAL}
JOURNAL_NAME = "install-rollback.json"
ROTATE_HEADER = re.compile(r'^\s*"?/var/log/nginx/\*\.log"?\s+\{\s*(?:#.*)?$')
HOOK_START = {"firstaction", "lastaction", "prerotate", "postrotate", "preremove"}
ROTATION = {
    "hourly", "daily", "weekly", "monthly", "yearly", "minutes", "rotate", "compress", "nocompress",
}


# 执行安装命令，正常时保持终端简洁，失败时保留工具名称和状态码。
def command(*arguments, timeout=60, missing_ok=False):
    result = subprocess.run(arguments, capture_output=True, text=True, timeout=timeout)
    if result.returncode and not (missing_ok and "LoadState=not-found" in result.stdout.splitlines()):
        issued = " ".join(arguments)
        raise RuntimeError(f"{issued} 执行失败，退出码 {result.returncode}。")
    return result.stdout


# 读取单元状态，兼容新服务器上模板实例尚未安装。
def unit_state(name):
    result = command(
        "systemctl", "show", "-p", "LoadState", "-p", "ActiveState", "-p", "UnitFileState",
        name, missing_ok=True,
    )
    properties = dict(line.split("=", 1) for line in result.splitlines() if "=" in line)
    if not properties.get("LoadState") or not properties.get("ActiveState"):
        raise RuntimeError(f"无法核对 {name} 的状态。")
    return properties


# 保存升级前开机启用和当前运行状态，便于恢复原配置。
def timer_state(name):
    properties = unit_state(name)
    file_state = properties.get("UnitFileState", "")
    if file_state not in {"", "enabled", "disabled", "indirect", "static"}:
        raise RuntimeError(f"{name} 的启用状态为 {file_state}，请先核对已有部署。")
    if properties["LoadState"] not in {"loaded", "not-found"}:
        raise RuntimeError(f"{name} 无法正常加载，请先核对已有部署。")
    return {
        "exists": properties["LoadState"] == "loaded",
        "enabled": file_state == "enabled",
        "active": properties["ActiveState"] in RUNNING,
    }


# 只暂停调度，已启动的维护服务等它们自然退出。
def pause_timers(names):
    for name in names:
        if unit_state(name)["ActiveState"] in RUNNING:
            command("systemctl", "stop", name)


# 在指定时间内等待旧任务结束，避免覆盖正在执行的维护工具。
def wait_for_jobs(names):
    services = [TIMER_SERVICES[name] for name in names]
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        busy = [name for name in services if unit_state(name)["ActiveState"] in RUNNING]
        if not busy:
            return
        if time.monotonic() >= deadline:
            raise RuntimeError(f"等待 {WAIT_SECONDS} 秒后仍有任务在运行：" + "、".join(busy))
        time.sleep(1)


# 恢复每个定时器原来的启用开关和运行状态，新安装时默认启用启动。
def apply_timer_states(states, *, enable_new=False):
    for name, previous in states.items():
        enabled = previous["enabled"] or (enable_new and not previous["exists"])
        active = previous["active"] or (enable_new and not previous["exists"])
        current = timer_state(name)
        if enabled != current["enabled"]:
            command("systemctl", "enable" if enabled else "disable", name)
        if active != current["active"]:
            command("systemctl", "start" if active else "stop", name)
        updated = timer_state(name)
        if updated["enabled"] != enabled or updated["active"] != active:
            raise RuntimeError(f"{name} 未达到预期启用状态。")


# 记录需替换文件的内容、权限和所有者，避免回退时改变旧配置权限。
def capture_file(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise RuntimeError(f"预期 {path} 是普通文件，请核对已有部署。")
    return {
        "data": base64.b64encode(path.read_bytes()).decode("ascii"),
        "mode": stat.S_IMODE(info.st_mode),
        "uid": info.st_uid,
        "gid": info.st_gid,
    }


# 同目录先写临时文件再原子替换，避免 systemd 看到半写入文件。
def write_file(path, contents, *, mode=0o644, uid=0, gid=0):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".maintenance-", delete=False) as handle:
        temporary = Path(handle.name)
    try:
        with temporary.open("wb") as handle:
            handle.write(contents)
            handle.flush()
            os.fsync(handle.fileno())
        if hasattr(os, "chown"):
            os.chown(temporary, uid, gid)
        os.chmod(temporary, mode)
        temporary.replace(path)
        sync_directory(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


# 将路径修复到升级前状态，删除范围仅为本次新安装的目标文件。
def restore_file(path, image):
    if image is None:
        path.unlink(missing_ok=True)
    else:
        write_file(path, base64.b64decode(image["data"]), mode=image["mode"], uid=image["uid"], gid=image["gid"])


# 调整 Ubuntu 原有 Nginx 轮转块，保留 postrotate、su、create 等原规则。
def nginx_retention(contents):
    lines = contents.decode("utf-8").splitlines(keepends=True)
    matches = [index for index, line in enumerate(lines) if ROTATE_HEADER.fullmatch(line.rstrip("\r\n"))]
    if len(matches) != 1:
        raise RuntimeError("未找到唯一的 /var/log/nginx/*.log 轮转块，请核对 Nginx 原配置。")
    start = matches[0]
    hook = False
    kept = []
    for end in range(start + 1, len(lines)):
        line = lines[end]
        fields = line.split("#", 1)[0].strip().split()
        keyword = fields[0] if fields else ""
        if not hook and keyword == "}":
            updated = lines[:start + 1] + ["    daily\n", "    rotate 14\n", "    compress\n"]
            return "".join(updated + kept + lines[end:]).encode("utf-8")
        if not hook and keyword in ROTATION:
            continue
        if not hook and keyword == "size":
            raise RuntimeError("Nginx 配置已有按大小轮转的 size 规则，请先核对与每日轮转的关系。")
        kept.append(line)
        if keyword in HOOK_START:
            hook = True
        if keyword == "endscript":
            hook = False
    raise RuntimeError("Nginx 轮转块未闭合，请核对原配置。")


# 检查已安装脚本的目录，避免 root 服务指向可被普通用户替换的脚本。
def verify_install_path():
    try:
        info = SCRIPT.parent.lstat()
    except FileNotFoundError:
        SCRIPT.parent.mkdir(parents=True, mode=0o755)
        SCRIPT.parent.chmod(0o755)
        info = SCRIPT.parent.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
        raise RuntimeError(f"安装目录须由 root 管理，请核对 {SCRIPT.parent}。")


# 读取项目中的模板，保留后台机器上已启用的 Nginx 回调。
def desired_files(with_logs):
    changes = {
        path: (SOURCE / path.name).read_text(encoding="utf-8").encode("utf-8")
        for path in (SCRIPT, *UNIT_FILES)
    }
    if with_logs:
        image = capture_file(NGINX)
        if image is None:
            raise RuntimeError(f"找不到 {NGINX}，请确认 Nginx 和 logrotate 已安装。")
        changes[JOURNAL] = (SOURCE / JOURNAL.name).read_text(encoding="utf-8").encode("utf-8")
        changes[NGINX] = nginx_retention(base64.b64decode(image["data"]))
    return changes


# 只对实际修改过的管理器加载配置，日志配置校验成功才生效。
def reload_managers(paths, *, verify):
    if set(UNIT_FILES).intersection(paths):
        if verify:
            command("systemd-analyze", "verify", *(str(path) for path in UNIT_FILES))
        command("systemctl", "daemon-reload")
    if NGINX in paths and verify:
        command("logrotate", "--debug", "/etc/logrotate.conf")
    if JOURNAL in paths:
        command("systemctl", "restart", "systemd-journald.service")
        command("systemctl", "is-active", "systemd-journald.service")


# 使用正在安装的 Python 文件做只读预检，错误信息只输出脚本自己的安全摘要。
def probe_jobs():
    for job in (*BACKUP_JOBS, *CLEANUP_JOBS):
        result = subprocess.run(
            ["/usr/bin/python3", "-B", str(SCRIPT), job, "--check"],
            capture_output=True, text=True, timeout=120,
        )
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or f"{job} 预检失败，退出码 {result.returncode}。")
        print(result.stdout.strip(), flush=True)


# 用事务记录恢复上次文件和调度状态，旧脚本仍在运行时等待而不终止它。
def rollback(journal, transaction):
    saved = transaction["files"]
    allowed = {str(path) for path in (*ROOT_FILES, NGINX)}
    timer_names = set(transaction["timers"])
    if not saved.keys() <= allowed or timer_names not in (set(BACKUP_TIMERS), set(TIMER_NAMES)):
        raise RuntimeError(f"{journal} 包含未知维护路径，请核对备份。")
    pause_timers(transaction["timers"])
    touched = [Path(path) for path, image in saved.items() if capture_file(Path(path)) != image]
    if touched:
        wait_for_jobs(transaction["timers"])
    for name, previous in transaction["timers"].items():
        if timer_state(name)["enabled"] and not previous["enabled"]:
            command("systemctl", "disable", name)
    for path in touched:
        restore_file(path, saved[str(path)])
    if transaction["applying"]:
        reload_managers({Path(path) for path in saved}, verify=False)
    apply_timer_states(transaction["timers"])
    journal.unlink(missing_ok=True)
    sync_directory(journal.parent)
    print("已恢复安装前的文件和定时器状态。", flush=True)


# 比较实际文件后再安装，记录回退数据，避免重复运行时停掉维护任务。
def install(journal, *, with_logs):
    if journal.exists():
        print("发现上次未结束的维护安装，先恢复原状态。", flush=True)
        rollback(journal, json.loads(journal.read_text(encoding="utf-8")))
        print("恢复完成，核对后可重新执行安装。", flush=True)
        return

    verify_install_path()
    desired = desired_files(with_logs)
    images = {path: capture_file(path) for path in desired}
    changed = {
        path: images[path] for path, contents in desired.items()
        if images[path] is None or base64.b64decode(images[path]["data"]) != contents
    }
    if os.name == "posix":
        for path in ROOT_FILES & images.keys():
            image = images[path]
            if image and (image["mode"], image["uid"], image["gid"]) != (0o644, 0, 0):
                changed[path] = image
    if not changed:
        print("维护安装：修改 0，跳过全部。现有文件内容一致。")
        return

    states = {name: timer_state(name) for name in TIMER_NAMES}
    transaction = {"files": {str(path): image for path, image in changed.items()}, "timers": states, "applying": False}
    write_file(journal, json.dumps(transaction).encode("utf-8"), mode=0o600)
    try:
        pause_timers(states)
        wait_for_jobs(states)
        transaction["applying"] = True
        write_file(journal, json.dumps(transaction).encode("utf-8"), mode=0o600)
        for path, image in changed.items():
            ownership = (
                {key: image[key] for key in ("mode", "uid", "gid")}
                if image and path not in ROOT_FILES else {}
            )
            write_file(path, desired[path], **ownership)
        probe_jobs()
        reload_managers(changed, verify=True)
        apply_timer_states(states, enable_new=True)
        journal.unlink()
        sync_directory(journal.parent)
    except BaseException:
        try:
            rollback(journal, transaction)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            raise RuntimeError(f"自动回退未完成：{error}。恢复记录在 {journal}。") from None
        raise
    print(f"维护安装：成功 {len(changed)}，跳过 {len(desired) - len(changed)}，失败 0。")


# 将系统终止信号转换为普通异常，交给安装事务回退。
def interrupted(_signal, _frame):
    raise KeyboardInterrupt()


# 用 root 权限和独立安装锁串行更新，维护工作仍通过 systemd 启动。
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-logs", action="store_true", help="同时配置测试 ECS 的 journal 和 Nginx 日志")
    args = parser.parse_args()
    try:
        if not hasattr(os, "geteuid") or os.geteuid() != 0:
            raise RuntimeError("请在测试 ECS 上通过 sudo 运行安装器。")
        os.umask(0o077)
        verify_test_target()
        signal.signal(signal.SIGTERM, interrupted)
        with process_lock(INSTALL_LOCK) as acquired:
            if not acquired:
                raise RuntimeError("已有维护安装在运行。")
            state = private_directory(private_directory(BACKUP_ROOT) / "maintenance")
            install(state / JOURNAL_NAME, with_logs=args.with_logs)
    except (KeyboardInterrupt, OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        detail = "收到中断" if isinstance(error, KeyboardInterrupt) else str(error)
        print(f"维护安装失败 1：{detail}。详情见当前终端及相关 systemd 服务日志。", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
