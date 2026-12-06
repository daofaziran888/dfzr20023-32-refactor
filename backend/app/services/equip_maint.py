"""设备维护领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

设备完工（提交养殖设备）若关联了巡塘交接，使用现场处置交接回执签工，
完工事实与确认时刻由回执统一持有；登记、确认、撤回的输入输出不变。
"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.field_handover import FieldHandoverService
from app.store import store


class EquipMaintService(BaseModuleService):
    MODULE = "equip_maint"
    ENTITY = "养殖设备"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["设备名称", "安装位置", "型号", "上次维护", "下次维护", "维护人员", "状态"]
    REQUIRED_FIELDS = ["设备名称", "安装位置", "型号"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交养殖设备": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def __init__(self) -> None:
        self.handover = FieldHandoverService()

    def run_action(self, entry_id: int, action: str) -> tuple[dict | None, str]:
        # 完工签工会同时写设备、回执、巡塘处置待办，放进同一跨模块事务
        modules = [self.MODULE]
        if action == "提交养殖设备":
            modules += ["field_handover_receipts", "patrol"]
        with store.edit(*modules):
            return self._run_action(entry_id, action)

    def _run_action(self, entry_id: int, action: str) -> tuple[dict | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        if action == "提交养殖设备":
            receipt, note = self.handover.mark_equip_finished(entry_id)
            target = self.ACTION_RULES[action]
            entry["status"] = target
            entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
            entry["abnormal"] = action in self.NEGATIVE_ACTIONS
            if receipt is not None:
                return entry, f"{self.ENTITY}已{action}，交接回执签工完成；{note}"
            return entry, f"{self.ENTITY}已{action}"
        return super()._run_action(entry_id, action)
