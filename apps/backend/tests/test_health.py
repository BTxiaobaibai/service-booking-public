"""后端测试：直接测试 app，通过独立进程检查不同配置，不需要启动服务器。"""

import os
from pathlib import Path
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from config.app_config import APP_ENV
from main import app


# 为每个测试提供请求客户端，不监听真实端口，也不需要手动启动Uvicorn。
@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


# 检查存活接口返回当前服务信息，不能把未连接数据库误认为数据库就绪。
def test_health_returns_current_service(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "service-booking-api",
        "version": "0.1.2",
        "environment": APP_ENV,
    }


# 参数化分别验证两端开发来源，复用同一段测试逻辑。
@pytest.mark.parametrize("port", [5173, 5174])
def test_local_frontend_can_read_health(client, port):
    origin = f"http://127.0.0.1:{port}"
    response = client.get("/health", headers={"Origin": origin})
    assert response.headers["access-control-allow-origin"] == origin


# 未登记来源不能获得浏览器跨域许可；这不是JWT权限测试。
def test_unlisted_origin_is_not_allowed(client):
    response = client.get("/health", headers={"Origin": "https://unlisted.example"})
    assert "access-control-allow-origin" not in response.headers


# 健康检查只支持GET，错误方法应返回405。
def test_health_rejects_post(client):
    assert client.post("/health").status_code == 405


# 尚未实现的路由应返回404，不能返回占位的成功响应。
def test_unknown_route_is_not_fake_success(client):
    assert client.get("/appointments").status_code == 404


# 每组错误配置都用独立进程重新导入应用，确认启动阶段就能发现错误。
@pytest.mark.parametrize(
    "environment, origin, error_field",
    [
        ("unknown", "", "APP_ENV"),
        ("production", "", "CORS_ORIGINS"),
        ("production", "*", "CORS_ORIGINS"),
        ("production", "https://example.com/path", "CORS_ORIGINS"),
        ("production", "http://example.com", "CORS_ORIGINS"),
    ],
)
def test_invalid_configuration_prevents_startup(environment, origin, error_field):
    # 配置在导入模块时读取，用独立进程验证，避免相互修改当前测试应用。
    env = os.environ.copy()
    env["APP_ENV"] = environment
    env["CORS_ORIGINS"] = origin
    result = subprocess.run(
        [sys.executable, "-B", "-c", "import main"],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
    )
    assert result.returncode != 0
    assert error_field in result.stderr


# 未指定环境时按本地开发启动；子进程继承测试隔离标记，不读真实.env。
def test_missing_environment_defaults_to_development():
    env = os.environ.copy()
    env.pop("APP_ENV", None)
    env.pop("CORS_ORIGINS", None)
    result = subprocess.run(
        [sys.executable, "-B", "-c", "import main; from config.app_config import APP_ENV; print(APP_ENV)"],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "development"


# 生产明确提供HTTPS来源后才允许启动，不悄悄改用开发跨域来源。
def test_production_configuration_does_not_fall_back():
    env = os.environ.copy()
    env["APP_ENV"] = "production"
    env["CORS_ORIGINS"] = "https://admin.example.com"
    result = subprocess.run(
        [sys.executable, "-B", "-c", "import main; from config.app_config import APP_ENV; print(APP_ENV)"],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "production"


# 检查迁移联动：Swagger使用新地址、正确分组和中文摘要，授权框也指向新登录入口。
def test_confirmed_route_contract_and_swagger(client):
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]
    expected = {
        "/api/admin/auth/login": "post",
        "/api/admin/auth/me": "get",
        "/api/admin/auth/change-password": "post",
        "/api/admin/auth/logout": "post",
        "/api/bookings": "post",
    }
    for path, method in expected.items():
        assert method in paths[path]
    assert "get" in paths["/api/bookings"]
    flow = schema["components"]["securitySchemes"]["OAuth2PasswordBearer"]["flows"]["password"]
    assert flow["tokenUrl"] == "/api/admin/auth/login"
    assert paths["/api/services/{service_id}/time-slots"]["get"]["tags"] == ["服务项目"]
    assert paths["/api/services/categories"]["get"]["tags"] == ["服务项目"]
    for operations in paths.values():
        for operation in operations.values():
            assert any("\u4e00" <= character <= "\u9fff" for character in operation["summary"])


# 检查旧入口已移除：不保留旧地址别名，也不提前开放顾客认证接口。
@pytest.mark.parametrize("method,path", [
    ("POST", "/api/auth/login"),
    ("GET", "/api/auth/me"),
    ("POST", "/api/auth/change-password"),
    ("POST", "/api/auth/logout"),
    ("POST", "/api/appointments"),
    ("GET", "/api/appointments/mine"),
])
def test_replaced_routes_are_not_exposed(client, method, path):
    assert client.request(method, path).status_code == 404
