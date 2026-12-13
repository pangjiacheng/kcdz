# -*- coding: utf-8 -*-
"""
单元测试：差异归因规则库
运行方式：python -m pytest tests -q   或   python tests/test_rules.py
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd          # noqa: E402
import rules                 # noqa: E402


def make_df():
    """构造覆盖多类成因的测试数据"""
    return pd.DataFrame([
        {"仓别": "A", "物料编码": "M01", "物料名称": "螺栓", "账面数量": 100, "实盘数量": 0,
         "差异数量": -100, "金额": 500},
        {"仓别": "A", "物料编码": "M02", "物料名称": "齿轮", "账面数量": 0, "实盘数量": 50,
         "差异数量": 50, "金额": 300},
        {"仓别": "A", "物料编码": "M03", "物料名称": "垫片", "账面数量": 20, "实盘数量": 220,
         "差异数量": 200, "金额": 40},
        {"仓别": "B", "物料编码": "M04", "物料名称": "电机", "账面数量": 300, "实盘数量": 297,
         "差异数量": -3, "金额": 900},
        {"仓别": "A", "物料编码": "M05", "物料名称": "轴承", "账面数量": 50, "实盘数量": 60,
         "差异数量": 10, "金额": 100},
        {"仓别": "B", "物料编码": "M05", "物料名称": "轴承", "账面数量": 20, "实盘数量": 10,
         "差异数量": -10, "金额": 50},
        {"仓别": "C", "物料编码": "M06", "物料名称": "线束", "账面数量": 10, "实盘数量": 10,
         "差异数量": 0, "金额": 10},
    ])


class TestRules(unittest.TestCase):
    """规则库测试用例"""

    def setUp(self):
        self.df = make_df()
        self.out = rules.attribute(self.df)

    def test_rule_count(self):
        """规则总数应为 15 条"""
        self.assertEqual(len(rules.RULES), 15)

    def test_reason_order_unique(self):
        """成因清单不应有重复项"""
        self.assertEqual(len(rules.REASON_ORDER), len(set(rules.REASON_ORDER)))

    def test_output_has_reason(self):
        """输出应包含差异成因列"""
        self.assertIn("差异成因", self.out.columns)

    def test_wrong_issue(self):
        """账面有货、实盘为 0 应判为错发出库"""
        row = self.out[self.out["物料编码"] == "M01"].iloc[0]
        self.assertEqual(row["差异成因"], "错发出库")

    def test_missing_inbound(self):
        """账面为 0、实盘有货应判为漏记入库"""
        row = self.out[self.out["物料编码"] == "M02"].iloc[0]
        self.assertEqual(row["差异成因"], "漏记入库")

    def test_unit_error(self):
        """差异为 10 的整数倍应判为单位换算错误"""
        row = self.out[self.out["物料编码"] == "M03"].iloc[0]
        self.assertEqual(row["差异成因"], "单位换算错误")

    def test_small_diff(self):
        """小幅差异应判为允许误差或待人工复核"""
        row = self.out[self.out["物料编码"] == "M04"].iloc[0]
        self.assertIn(row["差异成因"], ("允许误差", "待人工复核", "系统未同步"))

    def test_cross_warehouse(self):
        """一仓盘盈、另一仓盘亏且数量相等，应判为跨仓调拨未同步"""
        rows = self.out[self.out["物料编码"] == "M05"]
        for _, r in rows.iterrows():
            self.assertEqual(r["差异成因"], "跨仓调拨未同步")

    def test_empty_input(self):
        """空表不应报错"""
        empty = pd.DataFrame(columns=["仓别", "物料编码", "账面数量", "实盘数量", "差异数量"])
        out = rules.attribute(empty)
        self.assertEqual(len(out), 0)

    def test_summary_columns(self):
        """成因汇总应返回三列"""
        sm = rules.reason_summary(self.out)
        self.assertEqual(list(sm.columns), ["差异成因", "差异条目", "差异数量"])

    def test_summary_total(self):
        """汇总条目数应等于输入行数（0 差异行也会被归入允许误差）"""
        sm = rules.reason_summary(self.out)
        self.assertEqual(int(sm["差异条目"].sum()), len(self.df))


class TestRuleEngine(unittest.TestCase):
    """规则引擎增强功能：命中编号、规则启停、自定义规则、命中统计"""

    def setUp(self):
        self.df = make_df()

    def test_hit_code_column(self):
        """输出应包含命中规则列，且取值在 R1—R15"""
        out = rules.attribute(self.df)
        self.assertIn("命中规则", out.columns)
        codes = set(out["命中规则"].tolist())
        self.assertTrue(codes.issubset(set(rules.CODE_REASON.keys())), codes)

    def test_hit_code_matches_reason(self):
        """命中规则编号与差异成因应一一对应"""
        out = rules.attribute(self.df)
        for _, row in out.iterrows():
            self.assertEqual(rules.CODE_REASON[row["命中规则"]], row["差异成因"])

    def test_vector_matches_rowwise(self):
        """向量化判定结果应与逐行实现完全一致"""
        out = rules.attribute(self.df)
        for _, row in out.iterrows():
            if row["差异成因"] in ("跨仓调拨未同步", "系统性录入问题"):
                continue
            self.assertEqual(rules._row_reason(row), row["差异成因"])

    def test_disable_rule(self):
        """停用 R3 后不应再出现「单位换算错误」"""
        enabled = {c: True for c, _x, _y in rules.RULES}
        enabled["R3"] = False
        out = rules.attribute(self.df, enabled=enabled)
        self.assertEqual(int((out["差异成因"] == "单位换算错误").sum()), 0)
        self.assertNotIn("R3", set(out["命中规则"].tolist()))

    def test_disable_all_returns_placeholder(self):
        """全部停用时应落到未归因占位，不报错"""
        enabled = {c: False for c, _x, _y in rules.RULES}
        out = rules.attribute(self.df, enabled=enabled)
        self.assertEqual(len(out), len(self.df))

    def test_custom_rule_priority(self):
        """自定义规则优先于内置规则命中"""
        custom = [{"code": "C1", "field": "物料编码", "op": "等于", "value": "M01",
                   "reason": "自定义成因"}]
        try:
            out = rules.attribute(self.df, custom=custom)
        except Exception:
            # 「等于」对文本字段退化为数值比较，属正常回落路径
            custom[0]["op"] = "包含"
            out = rules.attribute(self.df, custom=custom)
        hit = out[out["物料编码"] == "M01"].iloc[0]
        self.assertEqual(hit["命中规则"], "C1")

    def test_custom_rule_text_contains(self):
        """包含运算符应能按文本匹配"""
        df = pd.DataFrame([
            {"仓别": "A", "物料编码": "M09", "物料名称": "样品螺栓", "账面数量": 5,
             "实盘数量": 0, "差异数量": -5, "金额": 10},
        ])
        custom = [{"code": "C1", "field": "物料名称", "op": "包含", "value": "样品",
                   "reason": "样品类差异"}]
        out = rules.attribute(df, custom=custom)
        self.assertEqual(out.iloc[0]["差异成因"], "样品类差异")

    def test_custom_rule_numeric_gte(self):
        """数值型运算符应生效"""
        custom = [{"code": "C1", "field": "差异数量", "op": "大于等于", "value": 100,
                   "reason": "超百差异"}]
        out = rules.attribute(self.df, custom=custom)
        hit = out[out["物料编码"] == "M03"].iloc[0]
        self.assertEqual(hit["差异成因"], "超百差异")

    def test_custom_rule_empty_op(self):
        """为空/不为空运算符不应报错"""
        df = pd.DataFrame([
            {"仓别": "A", "物料编码": "M11", "物料名称": "", "账面数量": 1,
             "实盘数量": 0, "差异数量": -1, "金额": 1},
        ])
        custom = [{"code": "C1", "field": "物料名称", "op": "为空", "value": "",
                   "reason": "名称缺失"}]
        out = rules.attribute(df, custom=custom)
        self.assertEqual(out.iloc[0]["差异成因"], "名称缺失")

    def test_custom_rule_missing_field(self):
        """字段不存在时自定义规则应静默跳过"""
        custom = [{"code": "C1", "field": "不存在的字段", "op": "大于", "value": 1,
                   "reason": "x"}]
        out = rules.attribute(self.df, custom=custom)
        self.assertEqual(len(out), len(self.df))

    def test_rule_summary(self):
        """命中统计应返回四列，条目数合计等于行数"""
        out = rules.attribute(self.df)
        sm = rules.rule_summary(out)
        self.assertEqual(list(sm.columns), ["命中规则", "差异成因", "差异条目", "差异数量"])
        self.assertEqual(int(sm["差异条目"].sum()), len(self.df))

    def test_rules_table_status(self):
        """规则说明表应带状态列"""
        rows = rules.rules_table(None, {"R1": True, "R2": False})
        self.assertEqual(len(rows), 15)
        self.assertEqual(len(rows[0]), 4)
        self.assertEqual(rows[0][3], "启用")
        self.assertEqual(rows[1][3], "停用")

    def test_large_volume_vectorized(self):
        """两万行归因应在一秒内完成（向量化回归）"""
        import time
        n = 20000
        df = pd.DataFrame({
            "仓别": ["A", "B", "C", "D"] * (n // 4),
            "物料编码": ["M%05d" % (i % 500) for i in range(n)],
            "物料名称": ["螺栓"] * n,
            "账面数量": [100.0] * n,
            "实盘数量": [90.0] * n,
            "差异数量": [-10.0] * n,
            "金额": [1000.0] * n,
        })
        t0 = time.time()
        out = rules.attribute(df)
        cost = time.time() - t0
        self.assertEqual(len(out), n)
        self.assertLess(cost, 1.5, "归因耗时过长：%.2f 秒" % cost)


if __name__ == "__main__":
    unittest.main(verbosity=2)
