"""在临时 MySQL 中检查空库初始化、历史结构升级和重复执行。"""

import argparse
from pathlib import Path
import subprocess


BACKEND = Path(__file__).resolve().parents[2]
BOOTSTRAP = BACKEND / "sql" / "init.sql"
LEGACY_SEED = Path(__file__).with_name("legacy_booking.sql")
# 已发布的旧版建表脚本缺少快捷查码字段和索引，可触发真实的增量升级。
LEGACY_SCHEMA = "00500039755a775e6083c1bbed81f480c2be5e09:apps/backend/sql/init.sql"
TEST_DB = "test_booking_ci"
UPGRADE_DB = "test_booking_ci_upgrade"
SAMPLE_BOOKING = (
    "31", "21", "11", "CI sample service", "9900", "confirmed", "000031", "2030-01-02 03:00:00",
)


# 执行指定临时数据库中的 SQL，用批处理输出核对脚本返回值和结构。
def mysql_rows(command, database, sql):
    result = subprocess.run(
        [*command, "--batch", "--skip-column-names", "--default-character-set=utf8mb4", f"--database={database}"],
        input=sql.encode("utf-8") if isinstance(sql, str) else sql, stdout=subprocess.PIPE, check=True,
    )
    return [tuple(row.split("\t")) for row in result.stdout.decode("utf-8").splitlines()]


# 校验本次初始化或升级结果，确保命中正确库名及对应分支。
def apply_schema(command, database, status):
    rows = mysql_rows(command, database, BOOTSTRAP.read_bytes())
    if len(rows) != 1 or len(rows[0]) != 4 or rows[0][:2] != (database, status):
        raise RuntimeError(f"{database} 预期 {status}，实际返回 {rows!r}。")
    print(f"{database}: {status} (tables_created={rows[0][2]}, changes_applied={rows[0][3]})", flush=True)


# 读取列与索引定义，核对升级库能提供空库新建的全部列及索引。
def schema_objects(command, database):
    columns = mysql_rows(command, database, """
        SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE
        FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
    """)
    indexes = mysql_rows(command, database, """
        SELECT TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX, COLUMN_NAME, NON_UNIQUE, IS_VISIBLE
        FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = DATABASE()
    """)
    return set(columns), set(indexes)


# 读取样本预约及其外键、价格和状态快照，验证升级过程完整保留原记录。
def verify_sample(command):
    rows = mysql_rows(command, UPGRADE_DB, """
        SELECT a.id, u.id, s.id, a.service_name_snapshot, a.price_cent_snapshot, a.status, a.check_in_code, a.start_at
        FROM appointments a JOIN users u ON a.user_id = u.id JOIN service_item s ON a.service_id = s.id
    """)
    if rows != [SAMPLE_BOOKING]:
        raise RuntimeError(f"升级样本预约不完整或已发生变化：{rows!r}。")


# 先初始化 MySQL 专项所用的空库，SQL 改动时另外核对升级和幂等性。
def check_schema(command, *, check_upgrade):
    tables = mysql_rows(command, TEST_DB, """
        SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()
    """)
    if tables != [("0",)]:
        raise RuntimeError(f"{TEST_DB} 必须是本轮创建的空库。")
    apply_schema(command, TEST_DB, "initialized")
    if not check_upgrade:
        return

    fresh_columns, fresh_indexes = schema_objects(command, TEST_DB)
    if not fresh_columns or not fresh_indexes:
        raise RuntimeError("空库初始化后缺少表结构或索引。")
    apply_schema(command, TEST_DB, "up_to_date")
    if schema_objects(command, TEST_DB) != (fresh_columns, fresh_indexes):
        raise RuntimeError("空库初始化重复执行后结构发生变化。")

    # 单独创建升级库，保留并发专项所需的空白数据。
    mysql_rows(command, TEST_DB, f"CREATE DATABASE {UPGRADE_DB} CHARACTER SET utf8mb4")
    legacy = subprocess.check_output(["git", "show", LEGACY_SCHEMA], cwd=BACKEND)
    mysql_rows(command, UPGRADE_DB, legacy)
    mysql_rows(command, UPGRADE_DB, LEGACY_SEED.read_bytes())
    verify_sample(command)

    apply_schema(command, UPGRADE_DB, "upgraded")
    upgraded_columns, upgraded_indexes = schema_objects(command, UPGRADE_DB)
    if fresh_columns - upgraded_columns or fresh_indexes - upgraded_indexes:
        raise RuntimeError("旧库缺少新库定义的列或索引："
                           f"{fresh_columns - upgraded_columns!r}，{fresh_indexes - upgraded_indexes!r}。")

    apply_schema(command, UPGRADE_DB, "up_to_date")
    if schema_objects(command, UPGRADE_DB) != (upgraded_columns, upgraded_indexes):
        raise RuntimeError("旧库升级重复执行后结构发生变化。")
    verify_sample(command)
    print("旧库样本预约、字段和索引验证通过。", flush=True)


# 接收由 CI 提供的临时 mysql 客户端命令，支持在本地隔离实例复跑。
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-upgrade", action="store_true")
    parser.add_argument("mysql", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.mysql[1:] if args.mysql[:1] == ["--"] else args.mysql
    if not command:
        parser.error("必须提供连接临时 MySQL 的客户端命令")
    check_schema(command, check_upgrade=args.check_upgrade)


if __name__ == "__main__":
    main()
