#!/bin/sh
# 由云助手以现有普通发布账号运行，向固定的测试后端发布入口传递两个提交号。
set -eu
exec /usr/bin/sudo -n /usr/local/libexec/service-booking/release_backend.py '{{current_sha}}' '{{release_sha}}'
