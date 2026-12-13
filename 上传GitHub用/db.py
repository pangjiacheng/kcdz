# -*- coding: utf-8 -*-
"""
跨区多级库存对账与差异归因系统 —— 数据持久化模块
V1.2 新增：使用 SQLite 单文件数据库保存对账批次，实现历史留存与趋势分析
"""
import os
import sqlite3
import datetime

import pandas as pd

DB_PATH = os.environ.get("KCDZ_DB") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "kcdz.db")


def connect():
    """建立数据库连接"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """初始化数据库表结构（三张表）"""
    with connect() as conn:
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS t_batch (
                batch_no      TEXT PRIMARY KEY,
                created_at    TEXT,
                source        TEXT,
                warehouse_cnt INTEGER,
                amount        REAL,
                qty           REAL,
                diff_cnt      INTEGER,
                diff_qty      REAL,
                diff_rate     REAL
            )""")
        cur.execute("""
            CREATE TABLE IF NOT EXISTS t_stock (
                batch_no   TEXT,
                house      TEXT,
                mat_code   TEXT,
                mat_name   TEXT,
                book_qty   REAL,
                amount     REAL
            )""")
        cur.execute("""
            CREATE TABLE IF NOT EXISTS t_diff (
                batch_no  TEXT,
                house     TEXT,
                mat_code  TEXT,
                mat_name  TEXT,
                book_qty  REAL,
                real_qty  REAL,
                diff_qty  REAL,
                reason    TEXT
            )""")
        cur.execute("""
            CREATE TABLE IF NOT EXISTS t_log (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                ts      TEXT,
                action  TEXT,
                detail  TEXT
            )""")
        conn.commit()


def write_log(action, detail=""):
    """写入一条操作日志"""
    init_db()
    with connect() as conn:
        conn.execute("INSERT INTO t_log(ts, action, detail) VALUES (?,?,?)",
                     (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), str(action), str(detail)))
        conn.commit()


def next_batch_no():
    """生成批次号，格式 2026-12-03-01"""
    init_db()
    day = datetime.date.today().strftime("%Y-%m-%d")
    with connect() as conn:
        cur = conn.execute("SELECT COUNT(*) FROM t_batch WHERE batch_no LIKE ?", (day + "%",))
        n = cur.fetchone()[0]
    return "%s-%02d" % (day, n + 1)


def save_batch(source, stock_df, diff_df, m):
    """保存一次对账结果：批次汇总 + 库存明细 + 差异明细"""
    init_db()
    batch_no = next_batch_no()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        conn.execute(
            "INSERT INTO t_batch(batch_no, created_at, source, warehouse_cnt, amount, qty, diff_cnt, diff_qty, diff_rate)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (batch_no, now, str(source), int(m.get("仓库数", 0)), float(m.get("在库金额", 0)),
             float(m.get("账面总量", 0)), int(m.get("差异条目", 0)),
             float(diff_df["差异数量"].abs().sum()) if len(diff_df) else 0.0,
             float(m.get("差异率", 0))))
        if len(stock_df):
            conn.executemany(
                "INSERT INTO t_stock(batch_no, house, mat_code, mat_name, book_qty, amount) VALUES (?,?,?,?,?,?)",
                _stock_rows(batch_no, stock_df))
        if len(diff_df):
            conn.executemany(
                "INSERT INTO t_diff(batch_no, house, mat_code, mat_name, book_qty, real_qty, diff_qty, reason)"
                " VALUES (?,?,?,?,?,?,?,?)",
                _diff_rows(batch_no, diff_df))
        conn.commit()
    write_log("保存批次", batch_no)
    return batch_no


def _series(df, col, default=""):
    """取列并转成字符串序列；缺列时用默认值填充"""
    if col in df.columns:
        return df[col].astype(str).tolist()
    return [default] * len(df)


def _num_series(df, col):
    """取列并转成浮点序列；缺列或空值补 0"""
    if col in df.columns:
        return pd.to_numeric(df[col], errors="coerce").fillna(0).astype(float).tolist()
    return [0.0] * len(df)


def _stock_rows(batch_no, df):
    """批量构造库存明细插入元组，避免逐行 iterrows 拖慢大数据量"""
    return list(zip([batch_no] * len(df), _series(df, "仓别"), _series(df, "物料编码"),
                    _series(df, "物料名称"), _num_series(df, "账面数量"), _num_series(df, "金额")))


def _diff_rows(batch_no, df):
    """批量构造差异明细插入元组"""
    return list(zip([batch_no] * len(df), _series(df, "仓别"), _series(df, "物料编码"),
                    _series(df, "物料名称"), _num_series(df, "账面数量"),
                    _num_series(df, "实盘数量"), _num_series(df, "差异数量"),
                    _series(df, "差异成因")))


def list_batches():
    """查询全部批次汇总"""
    init_db()
    with connect() as conn:
        cur = conn.execute("SELECT * FROM t_batch ORDER BY batch_no DESC")
        rows = [dict(r) for r in cur.fetchall()]
    return rows


def load_diff(batch_no):
    """查询某批次的差异明细"""
    init_db()
    with connect() as conn:
        cur = conn.execute("SELECT * FROM t_diff WHERE batch_no = ?", (str(batch_no),))
        rows = [dict(r) for r in cur.fetchall()]
    return rows


def count_records():
    """统计三张表的记录数"""
    init_db()
    with connect() as conn:
        b = conn.execute("SELECT COUNT(*) FROM t_batch").fetchone()[0]
        s = conn.execute("SELECT COUNT(*) FROM t_stock").fetchone()[0]
        d = conn.execute("SELECT COUNT(*) FROM t_diff").fetchone()[0]
    return b, s, d


def clear_all():
    """清空历史数据（保留表结构）"""
    init_db()
    with connect() as conn:
        conn.execute("DELETE FROM t_batch")
        conn.execute("DELETE FROM t_stock")
        conn.execute("DELETE FROM t_diff")
        conn.commit()
    write_log("清空历史", "全部批次已删除")


def list_logs(limit=100):
    """查询最近的操作日志"""
    init_db()
    with connect() as conn:
        cur = conn.execute("SELECT id, ts, action, detail FROM t_log ORDER BY id DESC LIMIT ?",
                           (int(limit),))
        rows = [dict(r) for r in cur.fetchall()]
    return rows