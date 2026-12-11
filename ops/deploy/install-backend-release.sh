#!/usr/bin/env bash
# 在测试 ECS 安装发布入口并复用现有 Linux 用户、后端服务和数据库维护配置。
set -euo pipefail

release_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo=/opt/service-booking
state=/var/lib/service-booking-deploy
lib=/usr/local/libexec/service-booking
deploy=service-booking-preflight
current_python=/opt/miniconda3/envs/service-booking
usage='用法：sudo bash install-backend-release.sh'

if [[ $# -ne 0 || $EUID -ne 0 ]]; then
    echo "$usage" >&2
    exit 1
fi
id "$deploy" >/dev/null
[[ -d "$repo/.git" && -x "$current_python/bin/python" && -f "$lib/maintenance.py" ]]
export PYTHONDONTWRITEBYTECODE=1

# 核对本机实际使用的是测试配置以及 MySQL 的本机账号认证。
active_python="$current_python/bin/python"
if [[ -x "$state/python/bin/python" ]]; then
    active_python="$state/python/bin/python"
fi
/usr/bin/python3 -I -B - "$active_python" <<'PY'
import runpy, sys
verify = runpy.run_path('/usr/local/libexec/service-booking/maintenance.py')['verify_test_target']
verify.__globals__['APP_PYTHON'] = sys.argv[1]
verify()
PY
socket_plugin=$(/usr/bin/mysql --no-defaults --protocol=socket --user=root -Nse \
    "SELECT PLUGIN_STATUS FROM information_schema.PLUGINS WHERE PLUGIN_NAME='auth_socket'")
if [[ "$socket_plugin" != ACTIVE ]]; then
    echo '测试 MySQL 未启用 auth_socket，请先核对本机 MySQL 安装配置。' >&2
    exit 1
fi

install -d -m 0755 -o root -g root "$state" "$state/envs"
exec 9>"$state/release.lock"
if ! flock -n 9; then
    echo '已有发布正在执行，请结束后再安装。' >&2
    exit 1
fi
if [[ -e "$state/schema-pending" ]]; then
    echo '有待处理的数据库发布，请完成恢复后再更新安装。' >&2
    exit 1
fi
install -d -m 0755 -o "$deploy" -g "$deploy" "$state/home"
if [[ ! -s "$state/github" ]]; then
    ssh-keygen -q -t ed25519 -C service-booking-staging -f "$state/github" -N ''
fi
chmod 0600 "$state/github"
chown "$deploy:$deploy" "$state/github"
printf '%s\n' 'github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl' > "$state/known_hosts"
chmod 0644 "$state/known_hosts"

# 只调整工作树目录与 Git 元数据，外部环境文件和日志软链接原样保留。
tracked=$(mktemp)
trap 'rm -f -- "$tracked"' EXIT
runuser -u "$deploy" -- git -c "safe.directory=$repo" -c core.fsmonitor=false -C "$repo" ls-files -z > "$tracked"
chown "$deploy" "$repo"
find "$repo/.git" -xdev -exec chown -h "$deploy" -- {} +
while IFS= read -r -d '' file; do
    path="$repo/${file%/*}"
    [[ "$file" == */* ]] || continue
    while [[ "$path" != "$repo" ]]; do
        [[ ! -L "$path" ]] || { echo "Git 目录意外指向软链接：$path" >&2; exit 1; }
        if [[ -d "$path" ]]; then
            chown "$deploy" "$path"
        fi
        path=${path%/*}
    done
done < "$tracked"

# 迁移账号只经本机 socket 认证，仅授权测试库建表、改表和存储过程。
/usr/bin/mysql --no-defaults --protocol=socket --user=root <<'SQL'
CREATE USER IF NOT EXISTS 'service-booking-preflight'@'localhost' IDENTIFIED WITH auth_socket;
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, DROP, INDEX, REFERENCES,
    CREATE ROUTINE, ALTER ROUTINE, EXECUTE
ON `service\_booking\_test`.* TO 'service-booking-preflight'@'localhost';
SQL
runuser -u "$deploy" -- /usr/bin/mysql --no-defaults --protocol=socket --user="$deploy" \
    --database=service_booking_test --execute='SELECT DATABASE()'

# 安装固定 sudo 入口和 Python 路径。首次链接到既有环境，无需立即重启。
if [[ ! -L "$state/python" ]]; then
    ln -s "$current_python" "$state/python"
fi
install -m 0755 -o root -g root "$release_dir/release_backend.py" "$lib/release_backend.py"
install -m 0755 -o root -g root "$release_dir/release_admin.py" "$lib/release_admin.py"
printf '%s\n' "$deploy ALL=(root) NOPASSWD: $lib/release_backend.py *" > "$tracked"
/usr/sbin/visudo -cf "$tracked"
install -m 0440 -o root -g root "$tracked" /etc/sudoers.d/service-booking-staging-release

unit_dir=/etc/systemd/system/service-booking-backend.service.d
install -d -m 0755 "$unit_dir"
cat > "$unit_dir/90-release-python.conf" <<'UNIT'
# 使用测试环境发布器选择的解释器，沿用现有的后端工作目录和运行账号。
[Service]
ExecStart=
ExecStart=/var/lib/service-booking-deploy/python/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000
UNIT
systemd-analyze verify service-booking-backend.service
systemctl daemon-reload

# 复用维护安装器，使两项清理任务跟随后端使用的解释器。
/usr/bin/python3 -B "$release_dir/../maintenance/install.py"

# 准备 PC 独立版本记录和两套静态根目录，保留已有入口及资源文件。
install -d -m 0750 -o "$deploy" -g "$deploy" "$state/admin"
for webroot in /var/www/service-booking-admin /var/www/service-booking-tourist/tourist; do
    if [[ -L "$webroot" || -L "$webroot/assets" ]]; then
        echo "PC 站点目录使用了软链接，请先核对站点路径：$webroot" >&2
        exit 1
    fi
    install -d -m 0755 -o "$deploy" -g "$deploy" "$webroot" "$webroot/assets"
done

echo '安装完成。若尚未登记，复制下面的公钥到 GitHub Deploy keys，保持只读。'
cat "$state/github.pub"
