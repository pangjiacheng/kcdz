# -*- coding: utf-8 -*-
"""
跨区多级库存对账与智能归因系统 —— 基础配置存储模块
V3.0：新增别名库、用户库、配置项三张表，用于支撑字段自动映射、账号管理与阈值配置
"""
import os
import sqlite3
import datetime

DB_PATH = os.environ.get("KCDZ_DB") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "kcdz.db")

# 默认阈值配置（可在系统管理页修改）
DEFAULT_CONFIG = {
    "阈值_单位换算差异": "1000",
    "阈值_时点错配差异": "100",
    "阈值_系统未同步差异": "5",
    "阈值_允许误差": "2",
    "阈值_大额差异": "500",
    "库存_安全系数": "1.65",
    "库存_提前期天数": "7",
    "库存_ABC_A类占比": "80",
    "库存_ABC_B类占比": "95",
}

# 默认别名（标准字段 -> 常见写法）
DEFAULT_ALIAS = [
    ("字段", "仓库", "仓别"), ("字段", "库房", "仓别"), ("字段", "仓库名称", "仓别"),
    ("字段", "库别", "仓别"), ("字段", "库房名称", "仓别"),
    ("字段", "物料号", "物料编码"), ("字段", "物料代码", "物料编码"),
    ("字段", "料号", "物料编码"), ("字段", "编码", "物料编码"),
    ("字段", "品名", "物料名称"), ("字段", "物料描述", "物料名称"),
    ("字段", "库存数量", "数量"), ("字段", "结存数量", "数量"),
    ("字段", "实盘数量", "数量"), ("字段", "现存量", "数量"),
    ("字段", "计量单位", "单位"),
    ("字段", "业务日期", "日期"), ("字段", "入库日期", "日期"), ("字段", "盘点日期", "日期"),
]


def connect():
    """建立数据库连接"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_storage():
    """创建配置类三张表并写入默认值"""
    with connect() as conn:
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS t_config (
                cfg_key   TEXT PRIMARY KEY,
                cfg_value TEXT
            )""")
        cur.execute("""
            CREATE TABLE IF NOT EXISTS t_alias (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                kind     TEXT,
                alias    TEXT,
                standard TEXT,
                UNIQUE(kind, alias, standard)
            )""")
        cur.execute("""
            CREATE TABLE IF NOT EXISTS t_user (
                username   TEXT PRIMARY KEY,
                pwd_hash   TEXT,
                role       TEXT,
                created_at TEXT
            )""")
        cur.execute("""
            CREATE TABLE IF NOT EXISTS t_rule (
                code       TEXT PRIMARY KEY,
                name       TEXT,
                reason     TEXT,
                is_custom  INTEGER DEFAULT 0,
                enabled    INTEGER DEFAULT 1,
                field      TEXT,
                op         TEXT,
                value      TEXT,
                seq        INTEGER DEFAULT 0,
                updated_at TEXT
            )""")
        for k, v in DEFAULT_CONFIG.items():
            cur.execute("INSERT OR IGNORE INTO t_config(cfg_key, cfg_value) VALUES (?,?)", (k, v))
        for kind, alias, std in DEFAULT_ALIAS:
            cur.execute("INSERT OR IGNORE INTO t_alias(kind, alias, standard) VALUES (?,?,?)",
                        (kind, alias, std))
        conn.commit()
    _seed_rules()


# ---------------- 配置项 ----------------
def get_config(key, default=""):
    """读取单个配置项"""
    init_storage()
    with connect() as conn:
        row = conn.execute("SELECT cfg_value FROM t_config WHERE cfg_key=?", (str(key),)).fetchone()
    return row["cfg_value"] if row else default


def get_config_float(key, default=0.0):
    """读取数值型配置项"""
    try:
        return float(get_config(key, default))
    except Exception:
        return float(default)


def get_all_config():
    """读取全部配置项"""
    init_storage()
    with connect() as conn:
        rows = conn.execute("SELECT cfg_key, cfg_value FROM t_config ORDER BY cfg_key").fetchall()
    return [dict(r) for r in rows]


def set_config(key, value):
    """写入配置项"""
    init_storage()
    with connect() as conn:
        conn.execute("INSERT INTO t_config(cfg_key, cfg_value) VALUES (?,?) "
                     "ON CONFLICT(cfg_key) DO UPDATE SET cfg_value=excluded.cfg_value",
                     (str(key), str(value)))
        conn.commit()


def reset_config():
    """恢复默认阈值"""
    init_storage()
    with connect() as conn:
        for k, v in DEFAULT_CONFIG.items():
            conn.execute("INSERT INTO t_config(cfg_key, cfg_value) VALUES (?,?) "
                         "ON CONFLICT(cfg_key) DO UPDATE SET cfg_value=excluded.cfg_value", (k, v))
        conn.commit()


# ---------------- 别名库 ----------------
def list_alias(kind=None):
    """查询别名"""
    init_storage()
    with connect() as conn:
        if kind:
            rows = conn.execute("SELECT * FROM t_alias WHERE kind=? ORDER BY standard, alias",
                                (kind,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM t_alias ORDER BY kind, standard").fetchall()
    return [dict(r) for r in rows]


def add_alias(kind, alias, standard):
    """新增别名"""
    init_storage()
    with connect() as conn:
        conn.execute("INSERT OR IGNORE INTO t_alias(kind, alias, standard) VALUES (?,?,?)",
                     (str(kind), str(alias), str(standard)))
        conn.commit()


def delete_alias(alias_id):
    """删除别名"""
    init_storage()
    with connect() as conn:
        conn.execute("DELETE FROM t_alias WHERE id=?", (int(alias_id),))
        conn.commit()


def alias_map(kind="字段"):
    """返回 {别名: 标准名} 的字典，供字段自动映射使用"""
    out = {}
    for r in list_alias(kind):
        out[str(r["alias"])] = str(r["standard"])
    return out


# ---------------- 用户库 ----------------
def list_users():
    """查询用户列表"""
    init_storage()
    with connect() as conn:
        rows = conn.execute("SELECT username, role, created_at FROM t_user ORDER BY username").fetchall()
    return [dict(r) for r in rows]


def add_user(username, pwd_hash, role):
    """新增用户"""
    init_storage()
    with connect() as conn:
        conn.execute("INSERT OR REPLACE INTO t_user(username, pwd_hash, role, created_at) VALUES (?,?,?,?)",
                     (str(username), str(pwd_hash), str(role),
                      datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        conn.commit()


def delete_user(username):
    """删除用户"""
    init_storage()
    with connect() as conn:
        conn.execute("DELETE FROM t_user WHERE username=?", (str(username),))
        conn.commit()


def find_user(username):
    """按用户名查询用户（含口令摘要）"""
    init_storage()
    with connect() as conn:
        row = conn.execute("SELECT * FROM t_user WHERE username=?", (str(username),)).fetchone()
    return dict(row) if row else None


# ---------------- 归因规则配置 ----------------
def _seed_rules():
    """把内置 15 条规则写入规则表（已存在则跳过）"""
    import rules as _rules
    with connect() as conn:
        for seq, (code, cond, reason) in enumerate(_rules.RULES):
            conn.execute(
                "INSERT OR IGNORE INTO t_rule(code, name, reason, is_custom, enabled, seq) "
                "VALUES (?,?,?,0,1,?)", (code, cond, reason, seq))
        conn.commit()


def list_rules(only_enabled=False):
    """查询规则列表（内置 + 自定义）"""
    init_storage()
    with connect() as conn:
        sql = "SELECT * FROM t_rule"
        if only_enabled:
            sql += " WHERE enabled=1"
        sql += " ORDER BY is_custom, seq, code"
        rows = conn.execute(sql).fetchall()
    return [dict(r) for r in rows]


def enabled_map():
    """返回 {规则编号: 是否启用}"""
    return {r["code"]: bool(r["enabled"]) for r in list_rules()}


def set_rule_enabled(code, enabled):
    """启用/停用某条规则"""
    init_storage()
    with connect() as conn:
        conn.execute("UPDATE t_rule SET enabled=?, updated_at=? WHERE code=?",
                     (1 if enabled else 0, _now(), str(code)))
        conn.commit()


def set_rules_enabled(mapping):
    """批量设置启停，mapping 为 {规则编号: bool}"""
    init_storage()
    ts = _now()
    with connect() as conn:
        for code, en in mapping.items():
            conn.execute("UPDATE t_rule SET enabled=?, updated_at=? WHERE code=?",
                         (1 if en else 0, ts, str(code)))
        conn.commit()


def _next_custom_code():
    """生成下一个自定义规则编号 C1、C2……"""
    codes = [r["code"] for r in list_rules() if str(r["code"]).startswith("C")]
    nums = []
    for c in codes:
        try:
            nums.append(int(str(c)[1:]))
        except Exception:
            continue
    return "C%d" % ((max(nums) + 1) if nums else 1)


def add_custom_rule(field, op, value, reason, name=""):
    """新增一条自定义规则，返回规则编号"""
    init_storage()
    code = _next_custom_code()
    with connect() as conn:
        seq = conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM t_rule").fetchone()[0]
        conn.execute(
            "INSERT INTO t_rule(code, name, reason, is_custom, enabled, field, op, value, seq, updated_at) "
            "VALUES (?,?,?,1,1,?,?,?,?,?)",
            (code, str(name or reason), str(reason), str(field), str(op), str(value), seq, _now()))
        conn.commit()
    return code


def delete_custom_rule(code):
    """删除一条自定义规则（内置规则不可删除）"""
    init_storage()
    with connect() as conn:
        conn.execute("DELETE FROM t_rule WHERE code=? AND is_custom=1", (str(code),))
        conn.commit()


def custom_rules():
    """返回启用中的自定义规则列表，供归因引擎调用"""
    out = []
    for r in list_rules(only_enabled=True):
        if not r["is_custom"]:
            continue
        out.append({"code": r["code"], "field": r["field"], "op": r["op"],
                    "value": r["value"], "reason": r["reason"],
                    "name": r["name"], "enabled": bool(r["enabled"])})
    return out


def export_rules():
    """导出规则配置为 JSON 文本（便于迁移到客户现场）"""
    import json
    data = {
        "enabled": {r["code"]: bool(r["enabled"]) for r in list_rules()},
        "custom": [{"field": r["field"], "op": r["op"], "value": r["value"],
                    "reason": r["reason"], "name": r["name"]}
                   for r in list_rules() if r["is_custom"]],
    }
    return json.dumps(data, ensure_ascii=False, indent=2)


def import_rules(text):
    """从 JSON 文本恢复规则配置，返回 (成功条数, 提示信息)"""
    import json
    init_storage()
    try:
        data = json.loads(text)
    except Exception as e:
        return 0, "文件不是有效的规则配置：%s" % e
    n = 0
    if isinstance(data.get("enabled"), dict):
        set_rules_enabled({k: bool(v) for k, v in data["enabled"].items()})
        n += len(data["enabled"])
    for item in data.get("custom", []) or []:
        if not item.get("field") or not item.get("reason"):
            continue
        add_custom_rule(item.get("field"), item.get("op", ""), item.get("value", ""),
                        item["reason"], item.get("name", ""))
        n += 1
    return n, "已导入 %d 项规则配置" % n


def _now():
    """当前时间字符串"""
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
