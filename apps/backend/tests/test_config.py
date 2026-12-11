"""配置测试：在临时目录验证.env加载、外部变量优先和无文件时的默认值。"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


# 为各配置测试复制一个独立模块目录，测试之间不共享导入缓存。
@pytest.fixture
def config_project(tmp_path):
    # 复制配置模块而非真实.env，不读取开发者账号密码。
    project = tmp_path / "backend"
    config_dir = project / "config"
    config_dir.mkdir(parents=True)
    shutil.copyfile(Path(__file__).resolve().parents[1] / "config/app_config.py", config_dir / "app_config.py")
    return project


# 读取临时配置：供配置回归用例启动独立进程，检查加载结果而不读取真实.env。
def read_config(project, variables=None):
    """从别的工作目录启动独立Python，避免当前进程的配置缓存影响结果。"""
    env = os.environ.copy()
    for key in (
        "APP_ENV", "CORS_ORIGINS", "DB_HOST", "DB_PORT", "DB_NAME", "DB_USER",
        "DB_PASSWORD", "PYTHON_DOTENV_DISABLED",
        "JWT_SECRET_KEY", "ACCESS_TOKEN_EXPIRE_MINUTES",
        "OSS_CONNECT_TIMEOUT_SECONDS", "OSS_READ_TIMEOUT_SECONDS",
    ):
        env.pop(key, None)
    env["PYTHONPATH"] = str(project)
    # Windows子进程的中文报错也按UTF-8输出，与下方读取编码一致。
    env["PYTHONIOENCODING"] = "utf-8"
    env.update(variables or {})
    result = subprocess.run(
        [sys.executable, "-B", "-c",
         "import json; from config import app_config as c; "
         "print(json.dumps({k: getattr(c, k) for k in "
         "('APP_ENV', 'DB_HOST', 'DB_PORT', 'DB_NAME', 'DB_USER', 'DB_PASSWORD')}))"],
        cwd=project.parent, env=env, capture_output=True, text=True,
        encoding="utf-8", timeout=15,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


# 同一份虚构配置分别按普通UTF-8和Windows常见BOM编码验证。
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_reads_backend_env_from_another_working_directory(config_project, encoding):
    (config_project / ".env").write_text(
        '# 虚构测试配置，不连接数据库\nDB_HOST=localhost\nDB_PORT=3307\n'
        'DB_NAME=test_booking\nDB_USER=test_user\nDB_PASSWORD="test-only # value"\n',
        encoding=encoding,
    )
    values = read_config(config_project)
    assert values == {
        "APP_ENV": "development", "DB_HOST": "localhost", "DB_PORT": 3307,
        "DB_NAME": "test_booking", "DB_USER": "test_user", "DB_PASSWORD": "test-only # value",
    }


# 服务器或IDE显式设置的同名值优先，不被本地文件覆盖。
def test_existing_environment_overrides_file(config_project):
    (config_project / ".env").write_text("DB_NAME=from_file\nDB_PASSWORD=file_value\n", encoding="utf-8")
    values = read_config(config_project, {"DB_NAME": "from_environment", "DB_PASSWORD": "environment_value"})
    assert values["DB_NAME"] == "from_environment"
    assert values["DB_PASSWORD"] == "environment_value"


# 没有.env也能导入基础配置，缺少数据库信息时不偷偷连默认账号。
def test_missing_file_keeps_defaults(config_project):
    values = read_config(config_project)
    assert values["APP_ENV"] == "development"
    assert values["DB_HOST"] == "127.0.0.1"
    assert values["DB_PORT"] == 3306
    assert values["DB_NAME"] == values["DB_USER"] == values["DB_PASSWORD"] == ""


# 防止启动路径变化后误用另一个项目或上级目录的数据库配置。
def test_does_not_search_parent_directory_for_env(config_project):
    (config_project.parent / ".env").write_text("DB_NAME=wrong_parent_file\n", encoding="utf-8")
    assert read_config(config_project)["DB_NAME"] == ""


# 验证普通回归使用的隔离开关确实能阻止读取开发者.env。
def test_dotenv_can_be_disabled_for_isolated_tests(config_project):
    (config_project / ".env").write_text("DB_NAME=should_not_load\n", encoding="utf-8")
    assert read_config(config_project, {"PYTHON_DOTENV_DISABLED": "1"})["DB_NAME"] == ""


# 回归JWT期限配置：确认非法分钟数在配置加载时被拒绝。
@pytest.mark.parametrize("value", ["0", "1441", "invalid"])
def test_invalid_token_lifetime_is_reported(config_project, value):
    """错误期限不能悄悄变成永不过期令牌；只向临时配置进程传虚构参数。"""
    with pytest.raises(AssertionError, match="ACCESS_TOKEN_EXPIRE_MINUTES"):
        read_config(config_project, {"ACCESS_TOKEN_EXPIRE_MINUTES": value})


# 两项OSS等待配置只接受正整数秒，非法值在启动加载时明确指出配置名。
@pytest.mark.parametrize("name", ["OSS_CONNECT_TIMEOUT_SECONDS", "OSS_READ_TIMEOUT_SECONDS"])
@pytest.mark.parametrize("value", ["0", "-1", "invalid"])
def test_invalid_oss_timeout_is_reported(config_project, name, value):
    with pytest.raises(AssertionError, match="OSS_.*TIMEOUT_SECONDS"):
        read_config(config_project, {name: value})
