# -*- coding: utf-8 -*-
"""单元测试：配置存储模块（阈值配置、别名库、用户库）"""
import os
import sys
import shutil
import hashlib
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import storage               # noqa: E402


def hp(text):
    """测试用口令摘要"""
    return hashlib.md5(str(text).encode("utf-8")).hexdigest()


class TestStorage(unittest.TestCase):
    """使用独立测试库，避免污染真实数据"""

    @classmethod
    def setUpClass(cls):
        cls.tmpdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_tmpdb")
        if not os.path.isdir(cls.tmpdir):
            os.makedirs(cls.tmpdir)
        storage.DB_PATH = os.path.join(cls.tmpdir, "test_kcdz.db")
        if os.path.exists(storage.DB_PATH):
            os.remove(storage.DB_PATH)
        storage.init_storage()

    @classmethod
    def tearDownClass(cls):
        try:
            os.remove(storage.DB_PATH)
        except Exception:
            pass
        shutil.rmtree(cls.tmpdir, ignore_errors=True)

    # ---------- 配置项 ----------
    def test_default_config(self):
        self.assertEqual(storage.get_config("阈值_单位换算差异"), "1000")

    def test_set_and_get(self):
        storage.set_config("阈值_时点错配差异", "200")
        self.assertEqual(storage.get_config("阈值_时点错配差异"), "200")

    def test_get_float(self):
        storage.set_config("阈值_允许误差", "3")
        self.assertEqual(storage.get_config_float("阈值_允许误差"), 3.0)

    def test_bad_float_fallback(self):
        storage.set_config("库存_安全系数", "abc")
        self.assertEqual(storage.get_config_float("库存_安全系数", 1.65), 1.65)

    def test_all_config_not_empty(self):
        rows = storage.get_all_config()
        self.assertGreater(len(rows), 5)

    def test_reset_config(self):
        storage.set_config("阈值_系统未同步差异", "99")
        storage.reset_config()
        self.assertEqual(storage.get_config("阈值_系统未同步差异"), "5")

    # ---------- 别名库 ----------
    def test_default_alias_present(self):
        amap = storage.alias_map("字段")
        self.assertEqual(amap.get("料号"), "物料编码")

    def test_add_alias(self):
        storage.add_alias("字段", "实测数量", "数量")
        self.assertEqual(storage.alias_map("字段").get("实测数量"), "数量")

    def test_alias_unique(self):
        before = len(storage.list_alias("字段"))
        storage.add_alias("字段", "实测数量", "数量")
        after = len(storage.list_alias("字段"))
        self.assertEqual(before, after)

    def test_delete_alias(self):
        storage.add_alias("字段", "待删除别名", "单位")
        rows = [r for r in storage.list_alias("字段") if r["alias"] == "待删除别名"]
        self.assertTrue(rows)
        storage.delete_alias(rows[0]["id"])
        left = [r for r in storage.list_alias("字段") if r["alias"] == "待删除别名"]
        self.assertEqual(len(left), 0)

    # ---------- 用户库 ----------
    def test_add_user(self):
        storage.add_user("tester", hp("123456"), "查看者")
        u = storage.find_user("tester")
        self.assertIsNotNone(u)
        self.assertEqual(u["role"], "查看者")

    def test_user_list(self):
        storage.add_user("lister", hp("x"), "查看者")
        names = [u["username"] for u in storage.list_users()]
        self.assertIn("lister", names)

    def test_delete_user(self):
        storage.delete_user("tester")
        self.assertIsNone(storage.find_user("tester"))

    def test_password_not_plain(self):
        storage.add_user("t2", hp("pwd"), "对账员")
        u = storage.find_user("t2")
        self.assertNotEqual(u["pwd_hash"], "pwd")

    # ---------- 归因规则配置 ----------
    def test_rule_seeded(self):
        """内置 15 条规则应已写入规则表"""
        rows = [r for r in storage.list_rules() if not r["is_custom"]]
        self.assertEqual(len(rows), 15)

    def test_rule_default_enabled(self):
        """规则默认全部启用"""
        emap = storage.enabled_map()
        self.assertEqual(len(emap), 15)
        self.assertTrue(all(emap.values()))

    def test_rule_toggle(self):
        """停用后应读回 False，批量设置也应生效"""
        storage.set_rule_enabled("R3", False)
        self.assertFalse(storage.enabled_map()["R3"])
        storage.set_rules_enabled({"R3": True, "R4": False})
        emap = storage.enabled_map()
        self.assertTrue(emap["R3"])
        self.assertFalse(emap["R4"])
        storage.set_rule_enabled("R4", True)

    def test_custom_rule_add_and_delete(self):
        """自定义规则可新增、可删除，编号从 C1 递增"""
        code = storage.add_custom_rule("物料名称", "包含", "样品", "样品未入账（自定义）", "样品")
        self.assertTrue(code.startswith("C"))
        got = [r for r in storage.custom_rules() if r["code"] == code]
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["field"], "物料名称")
        storage.delete_custom_rule(code)
        self.assertEqual([r for r in storage.custom_rules() if r["code"] == code], [])

    def test_builtin_rule_cannot_be_deleted(self):
        """内置规则不允许删除"""
        storage.delete_custom_rule("R1")
        codes = [r["code"] for r in storage.list_rules()]
        self.assertIn("R1", codes)

    def test_export_import_rules(self):
        """导出后再导入，自定义规则应能恢复"""
        code = storage.add_custom_rule("金额", "大于等于", "5000", "大额差异（自定义）", "大额")
        text = storage.export_rules()
        self.assertIn("enabled", text)
        storage.delete_custom_rule(code)
        self.assertEqual([r for r in storage.custom_rules() if r["code"] == code], [])
        n, msg = storage.import_rules(text)
        self.assertGreater(n, 0)
        reasons = [r["reason"] for r in storage.custom_rules()]
        self.assertIn("大额差异（自定义）", reasons)
        for r in storage.custom_rules():
            if r["reason"] == "大额差异（自定义）":
                storage.delete_custom_rule(r["code"])

    def test_import_bad_json(self):
        """非法 JSON 应返回 0 条而不是抛异常"""
        n, msg = storage.import_rules("{不是json")
        self.assertEqual(n, 0)
        self.assertIn("不是", msg)


if __name__ == "__main__":
    unittest.main(verbosity=2)
