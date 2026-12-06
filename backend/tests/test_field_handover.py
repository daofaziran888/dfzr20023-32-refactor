"""现场处置交接回执测试：收拢巡塘处置与设备完工的现场动作核验。

覆盖：P6/E9 在途冲突的两种到达次序、离线补传、撤回不抹完工、
跨区同名设备分开、回执幂等不结两份、P5 撤回历史可查、待办同步。
"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient


class FieldHandoverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # app.store 单例首次导入后用 reset_store() 就地重建，拿到干净种子数据。
        cls.db_path = str(Path(tempfile.gettempdir()) / "workbench_test_handover.sqlite3")
        Path(cls.db_path).unlink(missing_ok=True)
        cls._patcher = patch.dict(os.environ, {"WORKBENCH_DB": cls.db_path})
        cls._patcher.start()
        from app.main import app
        from app.store import reset_store
        reset_store()
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        cls._patcher.stop()
        Path(cls.db_path).unlink(missing_ok=True)

    def receipt(self, patrol_id: int) -> dict:
        resp = self.client.get(f"/api/field-handover/receipts?patrol_id={patrol_id}")
        items = resp.json()["items"]
        self.assertEqual(len(items), 1)
        return items[0]

    def test_01_seed_p6_e9_in_flight(self):
        # 种子已把 P6 交给维修 E9，回执在途、待办明确到维修员
        data = self.client.get("/api/field-handover/receipts").json()
        self.assertTrue(data["ok"])
        receipt = next(item for item in data["items"] if item["回执编号"] == "FH-6-9")
        self.assertEqual(receipt["巡塘单"], 6)
        self.assertEqual(receipt["设备维护单"], 9)
        self.assertEqual(receipt["现场状态"], "待现场处置")
        self.assertEqual(receipt["待办经办"], "吴工程师")
        self.assertIsNone(receipt["完结时间"])

    def test_02_withdraw_first_then_offline_finish_closes_once(self):
        # 巡塘撤回先被服务端收到
        resp = self.client.post("/api/patrol/6/actions", json={"action": "撤回记录"})
        data = resp.json()
        self.assertTrue(data["ok"])
        # 保持旧巡塘的提交动作和状态响应
        self.assertEqual(data["entry"]["status"], "已撤回")
        self.assertIn("已撤回记录", data["message"])
        receipt = self.receipt(6)
        self.assertEqual(receipt["现场状态"], "已撤回")
        self.assertIsNone(receipt["待办经办"])
        self.assertIsNone(self.client.get("/api/patrol/6").json()["设备完工时刻"])

        # 维修员离线确认完成后再上传，从维修工作台补交真实完工
        resp = self.client.post("/api/equip_maint/9/actions", json={"action": "提交养殖设备"})
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["entry"]["status"], "已确认")
        receipt = self.receipt(6)
        self.assertEqual(receipt["现场状态"], "现场已结")
        self.assertIsNotNone(receipt["完结时间"])
        self.assertIsNone(receipt["待办经办"])

    def test_03_same_fact_and_confirmation_time_visible_both_sides(self):
        # 两边可查到同一事实及其确认时刻
        patrol = self.client.get("/api/patrol/6").json()
        equip = self.client.get("/api/equip_maint/9").json()
        receipt = self.receipt(6)
        finish_time = next(
            event["确认时刻"] for event in receipt["现场动作"] if event["动作"] == "设备完工"
        )
        self.assertEqual(patrol["设备完工时刻"], finish_time)
        self.assertEqual(equip["现场完工时刻"], finish_time)
        self.assertEqual(patrol["设备完工结论"], "已完工")
        self.assertEqual(equip["现场完工结论"], "已完工")
        # 完工不得因撤回巡塘报告而变成未完工
        self.assertEqual(patrol["status"], "已撤回")
        self.assertEqual(equip["status"], "已确认")
        self.assertFalse(patrol["现场处置待办"])

    def test_04_duplicate_finish_is_idempotent_no_double_close(self):
        resp = self.client.post(
            "/api/field-handover/field-actions",
            json={"action": "设备完工", "equip_id": 9},
        )
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertIn("无需重复办理", data["message"])
        receipt = self.receipt(6)
        # 派单 + 撤回 + 完工各一份，不结两份
        self.assertEqual(len(receipt["现场动作"]), 3)
        self.assertEqual(
            sum(1 for event in receipt["现场动作"] if event["动作"] == "设备完工"), 1
        )

    def test_05_cross_zone_same_name_equipment_rejected(self):
        # 同名离心泵在 AQUA-001（设备6）与 AQUA-004（设备10），不能借回执结案
        resp = self.client.post(
            "/api/field-handover/dispatch", json={"patrol_id": 7, "equip_id": 6}
        )
        data = resp.json()
        self.assertFalse(data["ok"])
        self.assertIn("跨区同名设备需分别建单", data["message"])
        self.assertIsNone(data["entry"])

    def test_06_dispatch_within_zone_and_no_redispatched_after_withdraw(self):
        # 本区设备 10 可以接续 P7
        resp = self.client.post(
            "/api/field-handover/dispatch", json={"patrol_id": 7, "equip_id": 10}
        )
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["entry"]["回执编号"], "FH-7-10")
        # 已发维修不得因撤单再派
        again = self.client.post(
            "/api/field-handover/dispatch", json={"patrol_id": 7, "equip_id": 10}
        ).json()
        self.assertTrue(again["ok"])
        self.assertIn("不得重复派单", again["message"])
        # 同一维修回执不能结案无关的另一处巡塘异常：新巡塘不能再挂设备10
        other = self.client.post(
            "/api/field-handover/dispatch", json={"patrol_id": 3, "equip_id": 10}
        ).json()
        self.assertFalse(other["ok"])
        self.assertIn("同一维修回执不能再结案另一处巡塘异常", other["message"])

    def test_07_finish_first_withdraw_later_requires_field_review(self):
        # 维修在途先完工
        first = self.client.post(
            "/api/field-handover/field-actions",
            json={"action": "设备完工", "equip_id": 10},
        ).json()
        self.assertEqual(first["entry"]["现场状态"], "待现场复核")
        self.assertEqual(first["entry"]["待办经办"], "王明辉")
        # 巡塘撤回后到，不能自动结案，仍由明确经办复核
        self.client.post("/api/patrol/7/actions", json={"action": "撤回记录"})
        receipt = self.receipt(7)
        self.assertEqual(receipt["现场状态"], "待现场复核")
        self.assertEqual(receipt["待办经办"], "王明辉")
        self.assertIsNone(receipt["完结时间"])
        # 巡塘处置待办同步挂起且经办明确
        patrol = self.client.get("/api/patrol/7").json()
        self.assertTrue(patrol["现场处置待办"])
        self.assertEqual(patrol["现场处置经办"], "王明辉")
        todos = self.client.get("/api/field-handover/todos").json()
        self.assertEqual(todos["total"], 1)
        self.assertEqual(todos["items"][0]["回执编号"], "FH-7-10")

    def test_08_patrol_operator_signoff_closes_review(self):
        # 由巡塘经办签认现场结果，复核完成、待办清零
        resp = self.client.post(
            "/api/field-handover/field-actions",
            json={"action": "现场签认", "patrol_id": 7, "operator": "王明辉",
                  "remark": "现场复核设备已恢复"},
        ).json()
        self.assertTrue(resp["ok"])
        self.assertEqual(resp["entry"]["现场状态"], "现场已结")
        self.assertIsNotNone(resp["entry"]["完结时间"])
        self.assertIsNone(resp["entry"]["待办经办"])
        patrol = self.client.get("/api/patrol/7").json()
        self.assertFalse(patrol["现场处置待办"])
        self.assertIsNotNone(patrol["现场复核时刻"])
        self.assertEqual(self.client.get("/api/field-handover/todos").json()["total"], 0)

    def test_09_withdrawn_p5_history_still_queryable(self):
        # 原 P5 已撤回的单仍能查到当时处置和人员
        patrol = self.client.get("/api/patrol/5").json()
        self.assertEqual(patrol["status"], "已撤回")
        self.assertEqual(patrol["处理措施"], "重新定位并加固浮标")
        self.assertEqual(patrol["巡塘员"], "刘大勇")

    def test_10_legacy_patrol_actions_and_statuses_unchanged(self):
        # 未交接维修的巡塘单，登记/确认/撤回输入输出与旧行为一致
        created = self.client.post("/api/patrol", json={
            "values": {"巡塘日期": "2026-12-06", "巡塘区域": "AQUA-002", "异常现象": "例行巡查"}
        }).json()
        self.assertTrue(created["ok"])
        new_id = created["entry"]["id"]
        self.assertEqual(created["entry"]["status"], "草稿")
        first = self.client.post(
            f"/api/patrol/{new_id}/actions", json={"action": "提交确认"}
        ).json()
        self.assertEqual(first["entry"]["status"], "待确认")
        second = self.client.post(
            f"/api/patrol/{new_id}/actions", json={"action": "提交巡塘日志"}
        ).json()
        self.assertEqual(second["entry"]["status"], "已确认")
        withdrawn = self.client.post(
            f"/api/patrol/{new_id}/actions", json={"action": "撤回记录"}
        ).json()
        self.assertEqual(withdrawn["entry"]["status"], "已撤回")
        self.assertIn("已撤回记录", withdrawn["message"])

    def test_11_unknown_action_and_missing_link_are_rejected(self):
        bad_action = self.client.post(
            "/api/field-handover/field-actions",
            json={"action": "设备完工", "patrol_id": 999},
        ).json()
        self.assertFalse(bad_action["ok"])
        self.assertIn("未找到对应", bad_action["message"])
        no_side = self.client.post(
            "/api/field-handover/field-actions", json={"action": "设备完工"}
        ).json()
        self.assertFalse(no_side["ok"])
        missing_patrol = self.client.post(
            "/api/field-handover/dispatch", json={"patrol_id": 999, "equip_id": 9}
        ).json()
        self.assertFalse(missing_patrol["ok"])

    def test_12_equip_finish_persists_even_after_patrol_withdrawn(self):
        # 独立再建一组：撤回后补完工，设备侧完工事实与时刻持久可查
        created_p = self.client.post("/api/patrol", json={
            "values": {"巡塘日期": "2026-12-06", "巡塘区域": "AQUA-003", "异常现象": "备用泵跳闸"}
        }).json()["entry"]
        created_e = self.client.post("/api/equip_maint", json={
            "values": {"设备名称": "备用潜水泵", "安装位置": "AQUA-003备用泵房", "型号": "QB-3KW"}
        }).json()["entry"]
        self.client.post(
            "/api/field-handover/dispatch",
            json={"patrol_id": created_p["id"], "equip_id": created_e["id"]},
        )
        self.client.post(
            f"/api/patrol/{created_p['id']}/actions", json={"action": "撤回记录"}
        )
        self.client.post(
            f"/api/equip_maint/{created_e['id']}/actions", json={"action": "提交养殖设备"}
        )
        equip = self.client.get(f"/api/equip_maint/{created_e['id']}").json()
        self.assertEqual(equip["status"], "已确认")
        self.assertEqual(equip["现场完工结论"], "已完工")
        self.assertIsNotNone(equip["现场完工时刻"])
        receipt = self.receipt(created_p["id"])
        self.assertEqual(receipt["现场状态"], "现场已结")


if __name__ == "__main__":
    unittest.main()
