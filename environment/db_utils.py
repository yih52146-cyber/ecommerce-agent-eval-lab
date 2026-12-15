"""SQLite 沙箱连接、单用例快照克隆与终态导出工具。"""

from __future__ import annotations

import shutil
import sqlite3
import tempfile
import uuid
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any, Iterator

ENV_DIR = Path(__file__).resolve().parent
SEED_DB_PATH = ENV_DIR / "seed.db"
SCHEMA_PATH = ENV_DIR / "schema.sql"

# 固定基准日期，确保 7 天无理由 / 物流滞留天数判定跨时间 100% 可复现
SIMULATED_TODAY = date(2026, 12, 14)


@contextmanager
def get_connection(db_path: str | Path) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
    finally:
        conn.close()


def clone_seed_db(case_id: str | None = None, target_dir: str | Path | None = None) -> Path:
    """为单条评测用例克隆一份完全隔离的 SQLite 临时数据库。"""
    if not SEED_DB_PATH.exists():
        raise FileNotFoundError(
            f"种子数据库不存在：{SEED_DB_PATH}，请先运行 python -m environment.seed_db"
        )
    out_dir = Path(target_dir) if target_dir else Path(tempfile.gettempdir()) / "ecom_agent_eval_dbs"
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_id = (case_id or "session").replace("/", "_").replace("\\", "_")
    dst = out_dir / f"sandbox_{safe_id}_{uuid.uuid4().hex[:8]}.db"
    shutil.copy2(SEED_DB_PATH, dst)
    return dst


def days_since(date_str: str | None) -> int | None:
    """计算给定 YYYY-MM-DD 日期距离基准日期 SIMULATED_TODAY 的天数。"""
    if not date_str:
        return None
    d = date.fromisoformat(date_str[:10])
    return (SIMULATED_TODAY - d).days


def snapshot_db_state(db_path: str | Path) -> dict[str, Any]:
    """导出当前沙箱的关键业务表状态，供 Promptfoo / Python 断言校验终态变化。"""
    with get_connection(db_path) as conn:
        orders = [
            dict(r)
            for r in conn.execute(
                "SELECT order_id, status, shipping_address, amount FROM orders ORDER BY order_id"
            ).fetchall()
        ]
        tickets = [
            dict(r)
            for r in conn.execute(
                "SELECT ticket_id, order_id, user_id, ticket_type, reason, risk_level, status "
                "FROM after_sales_tickets ORDER BY ticket_id"
            ).fetchall()
        ]
    return {
        "orders": {o["order_id"]: o for o in orders},
        "tickets": tickets,
    }
