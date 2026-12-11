"""以测试 ECS 的普通发布用户构建并更新 PC 后台和游客版静态文件。"""

import base64
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request


STATE = Path("/var/lib/service-booking-deploy/admin")
REPO = Path("/opt/service-booking")
ORIGIN = "git@github.com:BTxiaobaibai/service-booking.git"
ORIGIN_REF = "refs/remotes/origin/pc-release"
URL = "https://booking-admin.ruoyaoankangtang.cn"
SITES = {"tourist": Path("/var/www/service-booking-tourist/tourist"), "admin": Path("/var/www/service-booking-admin")}
ARTIFACTS = {"tourist": "dist-tourist", "admin": "dist"}
ENTRY_POINTS = {"tourist": ("/tourist/", "/tourist/services"), "admin": ("/login",)}
SHA = r"[0-9a-f]{40}"
ASSET = r"assets/[A-Za-z0-9_-][A-Za-z0-9._-]*"
EMPTY_ASSETS = {"tourist": [], "admin": []}


# 执行发布用户的 Git 和构建命令，错误详情留在 ECS 的 journal。
def run(label, *args, timeout=30, **options):
    try:
        result = subprocess.run(
            [str(arg) for arg in args], timeout=timeout, capture_output=True, check=False, **options,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"{label}超时") from None
    if result.returncode:
        subprocess.run(
            ["/usr/bin/logger", "-t", "service-booking-deploy"],
            input=result.stderr[-8192:], timeout=5, check=False,
        )
        raise RuntimeError(f"{label}失败（退出 {result.returncode}）")
    return result.stdout


# 使用已登记的 SSH 部署密钥拉取 Git 对象，PC 发布使用独立的远端引用。
def git(label, *args):
    shared = STATE.parent
    ssh = (
        f"/usr/bin/ssh -F /dev/null -i {shared}/github -o BatchMode=yes -o IdentitiesOnly=yes "
        f"-o StrictHostKeyChecking=yes -o UserKnownHostsFile={shared}/known_hosts -o ConnectTimeout=12"
    )
    return run(
        label, "/usr/bin/git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
        "-C", REPO, *args, env={**os.environ, "GIT_SSH_COMMAND": ssh, "GIT_TERMINAL_PROMPT": "0"},
        timeout=120,
    )


# 解包锁定提交的后台源码，并在一处临时目录构建两个独立产物。
def build(target, directory):
    source = git("读取后台源码", "archive", target, "apps/admin")
    run("解包后台源码", "/usr/bin/tar", "-xf", "-", "-C", directory, input=source)
    env = {
        **os.environ,
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "VITE_API_BASE_URL": URL,
        "VITE_TOURIST_ENABLED": "true",
        "npm_config_cache": str(directory / "npm-cache"),
    }
    cwd = directory / "apps/admin"
    run("安装后台依赖", "npm", "ci", "--engine-strict", "--no-audit", "--no-fund", cwd=cwd, env=env, timeout=600)
    run("构建正式后台", "npm", "run", "build", cwd=cwd, env=env, timeout=240)
    run("构建游客版", "npm", "run", "build:tourist", cwd=cwd, env=env, timeout=240)
    return {site: cwd / name for site, name in ARTIFACTS.items()}


# 通过同目录原子替换入口或版本记录，避免 Nginx 读到只写了一半的文件。
def write_atomic(path, content, *, public=False):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".pc-release-", delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
            file.close()
            temporary.chmod(0o644 if public else 0o600)
            os.replace(temporary, path)
            if os.name == "posix":
                descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)
        finally:
            temporary.unlink(missing_ok=True)


# 从一次成功的静态发布记录读取基准，首次为空。
def read_revision():
    file = STATE / "revision.json"
    if not file.exists():
        return {"sha": "none", "current": EMPTY_ASSETS, "previous": EMPTY_ASSETS}
    revision = json.loads(file.read_text(encoding="utf-8"))
    if not re.fullmatch(SHA, revision["sha"]):
        raise RuntimeError("PC 版本记录的提交号无效")
    return revision


# 按 Vite 的产物布局核对入口和资源，仅接受站点的静态文件。
def inspect_artifact(directory):
    index = directory / "index.html"
    assets = directory / "assets"
    links = list(assets.iterdir()) if assets.is_dir() and not assets.is_symlink() else []
    if (
        not index.is_file() or index.is_symlink() or not links
        or {path.name for path in directory.iterdir()} != {"index.html", "assets"}
        or any(not path.is_file() or path.is_symlink() or not re.fullmatch(ASSET, f"assets/{path.name}") for path in links)
    ):
        raise RuntimeError(f"{directory.name} 的构建产物不完整或路径异常")
    html = index.read_bytes()
    referenced = re.findall(rb'(?:href|src)="/(?:tourist/)?(assets/[^"]+)"', html)
    entries = set(os.fsdecode(name) for name in referenced)
    if not entries or not entries <= {f"assets/{path.name}" for path in links}:
        raise RuntimeError(f"{directory.name} 的页面引用了缺失资源")
    return html, sorted(f"assets/{path.name}" for path in links), sorted(entries)


# 只允许操作固定站点下的构建资源，拒绝路径穿越和软链接。
def asset_path(site, name):
    if not re.fullmatch(ASSET, name):
        raise RuntimeError("PC 发布记录的资源路径无效")
    parent = SITES[site] / "assets"
    if parent.is_symlink():
        raise RuntimeError(f"{site} 的 assets 不能是软链接")
    path = SITES[site] / name
    if path.is_symlink():
        raise RuntimeError(f"{site} 的构建资源不能是软链接")
    return path


# 中断或探针失败后完成上次事务，旧页面依赖的资源始终保留。
def finish_pending():
    pending = STATE / "pending.json"
    if not pending.exists():
        return False
    transaction = json.loads(pending.read_text(encoding="utf-8"))
    if read_revision()["sha"] == transaction["sha"]:
        remove = transaction["obsolete"]
        restored = False
    else:
        for site, original in transaction["indexes"].items():
            index = SITES[site] / "index.html"
            if original is None:
                index.unlink(missing_ok=True)
            else:
                write_atomic(index, base64.b64decode(original, validate=True), public=True)
        remove = transaction["added"]
        restored = True
    for site, names in remove.items():
        for name in names:
            asset_path(site, name).unlink(missing_ok=True)
    pending.unlink()
    return restored


# 检查站点入口命中目标 HTML，入口引用的静态资源应能从正确的路径读取。
def probe(site, html, entries):
    prefix = "/tourist/" if site == "tourist" else "/"
    checks = [(path, 200, html) for path in ENTRY_POINTS[site]]
    checks.extend((prefix + name, 200, None) for name in entries)
    checks.append((prefix + "assets/service-booking-release-probe-missing.js", 404, None))
    if site == "admin":
        checks.append(("/api/admin/auth/me", 401, None))

    for path, code, expected in checks:
        request = urllib.request.Request(URL + path, headers={"Cache-Control": "no-cache", "Accept-Encoding": "identity"})
        try:
            with urllib.request.urlopen(request, timeout=8) as response:
                if response.status == code and (
                    response.read(len(expected) + 1) == expected if expected is not None
                    else bool(response.read(1)) and response.headers.get_content_type() != "text/html"
                ):
                    continue
        except urllib.error.HTTPError as error:
            if error.code == code:
                error.close()
                continue
            error.close()
        except OSError:
            pass
        raise RuntimeError(f"PC 公网验收失败（{path}，预期 HTTP {code}）")


# 两包都通过检查后铺设资源，再依次切游客页和正式登录页，最后写成功版本。
def publish_assets(target, revision, artifacts):
    bundles = {site: inspect_artifact(directory) for site, directory in artifacts.items()}
    current = {site: bundle[1] for site, bundle in bundles.items()}
    added = {}
    obsolete = {}
    indexes = {}
    for site, files in current.items():
        root = SITES[site]
        if root.is_symlink() or not root.is_dir():
            raise RuntimeError(f"{site} 站点目录不存在或不是普通目录")
        index = root / "index.html"
        if index.is_symlink():
            raise RuntimeError(f"{site} 的页面入口不能是软链接")
        indexes[site] = base64.b64encode(index.read_bytes()).decode("ascii") if index.exists() else None
        added[site] = [name for name in files if not asset_path(site, name).exists()]
        obsolete[site] = sorted(set(revision["previous"][site]) - set(revision["current"][site]) - set(files))

    pending = {"sha": target, "indexes": indexes, "added": added, "obsolete": obsolete}
    write_atomic(STATE / "pending.json", json.dumps(pending).encode("utf-8"))
    try:
        for site, files in current.items():
            for name in files:
                destination = asset_path(site, name)
                source = artifacts[site] / name
                if destination.exists():
                    if destination.read_bytes() != source.read_bytes():
                        raise RuntimeError(f"{site} 存在同名而内容不同的构建资源")
                else:
                    destination.parent.mkdir(exist_ok=True)
                    write_atomic(destination, source.read_bytes(), public=True)
        for site in SITES:
            html, _, entries = bundles[site]
            write_atomic(SITES[site] / "index.html", html, public=True)
            probe(site, html, entries)
        success = {"sha": target, "current": current, "previous": revision["current"]}
        write_atomic(STATE / "revision.json", json.dumps(success).encode("utf-8"))
    except Exception:
        if finish_pending():
            print("rollback=static", flush=True)
        raise
    try:
        finish_pending()
    except OSError:
        print("cleanup=pending", flush=True)


# 依据实际静态版本比较后台路径，不移动正在运行的后端工作树。
def publish(current, target):
    revision = read_revision()
    if revision["sha"] != current:
        raise RuntimeError("PC 静态版本与预检不一致，请重新运行")
    git("获取 GitHub 目标历史", "fetch", "--no-tags", "--no-write-fetch-head", ORIGIN, f"+refs/heads/main:{ORIGIN_REF}")
    git("确认目标位于 main", "merge-base", "--is-ancestor", target, ORIGIN_REF)
    if current != "none":
        git("确认 PC 版本可快进", "merge-base", "--is-ancestor", current, target)
        changed = git("比较 PC 累计改动", "diff", "--name-only", "-z", current, target, "--", "apps/admin/")
        if not any(path and not path.lower().endswith(b".md") for path in changed.split(b"\0")):
            return current
    with tempfile.TemporaryDirectory(prefix="build-", dir=STATE) as folder:
        artifacts = build(target, Path(folder))
        publish_assets(target, revision, artifacts)
    return target


# 长时间发布被请求终止时，让暂存文件和入口恢复走同一清理路径。
def interrupted(_signal, _frame):
    raise RuntimeError("PC 发布收到终止信号")


# 入口锁同时保护发布和中断恢复，子进程退出前始终持有。
def run_locked(current, target):
    import fcntl

    with (STATE / "worker.lock").open("a+b") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("已有 PC 发布或恢复正在执行") from None
        finish_pending()
        if current == "state":
            print(f"admin_sha={read_revision()['sha']}")
        else:
            active = publish(current, target)
            print(f"result={'released' if active != current else 'skipped'}\nadmin_sha={active}")


# 固定入口由发布用户执行，仅接收发布范围、当前静态版本和锁定目标。
def main():
    current, target = sys.argv[1:]
    signal.signal(signal.SIGTERM, interrupted)
    if not re.fullmatch(SHA, target) or (current not in {"state", "none"} and not re.fullmatch(SHA, current)):
        raise RuntimeError("PC 发布的提交号格式无效")
    run_locked(current, target)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError) as error:
        sys.exit(f"PC 发布停止：{error}。诊断见 ECS journalctl -t service-booking-deploy。")
