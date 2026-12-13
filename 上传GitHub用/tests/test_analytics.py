# -*- coding: utf-8 -*-
"""单元测试：库存分析模块（库龄、ABC、安全库存、结构、健康度）"""
import os
import sys
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd          # noqa: E402
import analytics             # noqa: E402


def make_book(n=30):
    """构造带日期的账面数据"""
    rows = []
    for i in range(n):
        rows.append({
            "仓别": "A厂区仓" if i % 2 else "中心库",
            "物料编码": "M%02d" % i,
            "物料名称": "物料%d" % i,
            "数量": 1000 + i * 50,
            "金额": (1000 + i * 50) * (10 + i),
            "日期": (date(2026, 11, 30) - timedelta(days=i * 7)).isoformat(),
        })
    return pd.DataFrame(rows)


def make_stock(book):
    """由账面数据聚合出库存视图"""
    return book.groupby(["仓别", "物料编码", "物料名称"], as_index=False).agg(
        账面数量=("数量", "sum"), 金额=("金额", "sum"))


class TestAging(unittest.TestCase):
    def test_buckets(self):
        agg, detail = analytics.aging_analysis(make_book())
        self.assertEqual(len(agg), 5)
        self.assertEqual(len(detail), 30)

    def test_ratio_sum(self):
        agg, _ = analytics.aging_analysis(make_book())
        self.assertAlmostEqual(float(agg["金额占比(%)"].sum()), 100.0, places=1)

    def test_no_date_column(self):
        df = pd.DataFrame([{"仓别": "A", "物料编码": "M1", "物料名称": "x", "数量": 1, "金额": 2}])
        agg, detail = analytics.aging_analysis(df)
        self.assertEqual(len(agg), 0)


class TestABC(unittest.TestCase):
    def test_class_count(self):
        stock = make_stock(make_book())
        abc = analytics.abc_classify(stock)
        self.assertEqual(len(abc), 30)
        self.assertTrue(set(abc["分类"].unique()) <= {"A", "B", "C"})

    def test_cumulative(self):
        stock = make_stock(make_book())
        abc = analytics.abc_classify(stock)
        self.assertAlmostEqual(float(abc["累计占比(%)"].iloc[-1]), 100.0, places=1)

    def test_summary(self):
        stock = make_stock(make_book())
        sm = analytics.abc_summary(analytics.abc_classify(stock))
        self.assertEqual(list(sm.columns), ["分类", "物料数", "金额", "金额占比(%)"])
        self.assertAlmostEqual(float(sm["金额占比(%)"].sum()), 100.0, places=1)

    def test_empty(self):
        sm = analytics.abc_summary(pd.DataFrame())
        self.assertEqual(len(sm), 0)


class TestSafetyStock(unittest.TestCase):
    def test_columns(self):
        ss = analytics.safety_stock(make_book())
        for c in ["物料编码", "日消耗估算", "安全库存建议", "再订货点"]:
            self.assertIn(c, ss.columns)

    def test_lead_time_effect(self):
        book = make_book()
        s7 = analytics.safety_stock(book, lead_time_days=7)
        s30 = analytics.safety_stock(book, lead_time_days=30)
        self.assertGreaterEqual(float(s30["再订货点"].sum()), float(s7["再订货点"].sum()))

    def test_empty(self):
        ss = analytics.safety_stock(pd.DataFrame())
        self.assertEqual(len(ss), 0)


class TestStructure(unittest.TestCase):
    def test_two_dimensions(self):
        stock = make_stock(make_book())
        by_wh, by_mat = analytics.structure_analysis(stock)
        self.assertEqual(len(by_wh), 2)
        self.assertLessEqual(len(by_mat), 10)

    def test_ratio(self):
        stock = make_stock(make_book())
        by_wh, _ = analytics.structure_analysis(stock)
        self.assertAlmostEqual(float(by_wh["金额占比(%)"].sum()), 100.0, places=1)


class TestHealth(unittest.TestCase):
    def test_keys(self):
        stock = make_stock(make_book())
        diff = pd.DataFrame([
            {"仓别": "中心库", "物料编码": "M01", "账面数量": 1050, "实盘数量": 1000,
             "差异数量": -50, "金额": 300},
        ])
        hm = analytics.health_metrics(stock, diff)
        for k in ["在库金额", "差异条目", "数量差异率(%)", "金额差异率(%)"]:
            self.assertIn(k, hm)
        self.assertEqual(hm["差异条目"], 1)

    def test_empty_diff(self):
        stock = make_stock(make_book())
        hm = analytics.health_metrics(stock, pd.DataFrame())
        self.assertEqual(hm["差异条目"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
