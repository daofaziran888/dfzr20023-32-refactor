"""巡塘记录领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

撤回记录若已交接设备维护，改由现场处置交接回执统一核验实际现场动作，
登记、确认、撤回的输入输出与状态响应保持不变。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.field_handover import ACTION_PATROL_WITHDRAW, FieldHandoverService
from app.store import store


class PatrolService(BaseModuleService):
    MODULE = "patrol"
    ENTITY = "巡塘日志"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["巡塘日期", "巡塘区域", "异常现象", "处理措施", "巡塘员", "水温", "备注"]
    REQUIRED_FIELDS = ["巡塘日期", "巡塘区域", "异常现象"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交巡塘日志": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def __init__(self) -> None:
        self.handover = FieldHandoverService()

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        # 撤回可能同时落到巡塘、设备、回执三表，放进同一跨模块事务
        modules = [self.MODULE]
        if action == "撤回记录":
            modules += ["field_handover_receipts", "equip_maint"]
        with store.edit(*modules):
            return self._run_action(entry_id, action)

    def _run_action(
        self, entry_id: int, action: str
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        if action == "撤回记录":
            receipt, note = self.handover.mark_patrol_withdrawn(entry_id)
            # 保持旧巡塘的提交动作和状态响应：撤回后仍是「已撤回」，
            # 已发生的设备完工保留在回执与巡塘待办字段中，不被撤掉
            entry["status"] = target
            entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
            entry["abnormal"] = action in self.NEGATIVE_ACTIONS
            if receipt is not None:
                return entry, f"{self.ENTITY}已撤回记录；{note}"
            return entry, f"{self.ENTITY}已{action}"
        return super()._run_action(entry_id, action)
