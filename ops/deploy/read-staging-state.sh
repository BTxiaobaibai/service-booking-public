#!/bin/sh
# 供阿里云云助手保存为固定命令，只读取测试 ECS 的版本和工作区状态。
set -eu

repo=/opt/service-booking
export LC_ALL=C

# 项目目录由部署账号维护，指定的普通用户可只读访问这个固定仓库。
git_read() {
    git --no-optional-locks -c safe.directory="$repo" -c core.fsmonitor=false -C "$repo" "$@"
}

commit=$(git_read rev-parse --verify HEAD)
branch=$(git_read symbolic-ref --quiet HEAD || :)
changes=$(git_read status --porcelain=v1 --untracked-files=all --ignore-submodules=none)

# 预期的日志软链接能够留在原位，跟踪改动或其它未跟踪文件仍记为有改动。
if [ "$changes" = '?? apps/backend/logs' ] &&
    [ -L "$repo/apps/backend/logs" ] &&
    [ "$(readlink -f "$repo/apps/backend/logs")" = /var/log/service-booking ]; then
    changes=
fi

main_branch=false
clean=false
if [ "$branch" = refs/heads/main ]; then
    main_branch=true
fi
if [ -z "$changes" ]; then
    clean=true
fi
printf 'current_sha=%s\nmain_branch=%s\nclean=%s\n' "$commit" "$main_branch" "$clean"
