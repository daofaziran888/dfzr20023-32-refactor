"""现场处置交接回执：巡塘处置与设备维护共用的现场事实与状态字段。

巡塘记录的处理措施、设备维护的完工都登记到同一张交接回执上，原先在两个
服务里各写一遍的现场动作核验收拢到本模块：

- ``dispatch`` 接续办理：巡塘单把异常交给设备维护，按回执核实两边实际动作；
- ``record_field_action`` 现场动作：巡塘撤回、设备完工、巡塘经办签认现场
  结果都在这里核验并记录确认时刻，同一回执不会结两份；
- 完工结论回写到巡塘处置待办，已发维修不会因撤单再次派单；
- 回执按设备与所在区域分别建档，同一维修回执不能结案无关的另一处异常。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.store import store

MODULE = "field_handover_receipts"

# 共用状态字段：待现场处置 / 待现场复核 / 现场已结 / 已撤回（撤单但无现场完工）
STATUS_PENDING = "待现场处置"
STATUS_REVIEW = "待现场复核"
STATUS_CLOSED = "现场已结"
STATUS_WITHDRAWN = "已撤回"
STATUS_ORDER = [STATUS_PENDING, STATUS_REVIEW, STATUS_CLOSED, STATUS_WITHDRAWN]

# 现场动作类型（回执事件，不改动巡塘、设备原有的提交动作名称）
ACTION_PATROL_WITHDRAW = "巡塘撤回"
ACTION_EQUIP_FINISH = "设备完工"
ACTION_PATROL_SIGNOFF = "现场签认"
FIELD_ACTIONS = (ACTION_PATROL_WITHDRAW, ACTION_EQUIP_FINISH, ACTION_PATROL_SIGNOFF)

PATROL_MODULE = "patrol"
EQUIP_MODULE = "equip_maint"


def now_iso() -> str:
    """确认时刻统一用 UTC ISO 时间，离线补传时记录真实上传时刻。"""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _zone_of(row: dict[str, Any]) -> str:
    return str(row.get("巡塘区域") or "").strip()


def _location_of(row: dict[str, Any]) -> str:
    return str(row.get("安装位置") or "").strip()


class FieldHandoverService:
    """交接回执领域服务：唯一负责现场动作核验与两边状态同步。"""

    MODULE = MODULE
    ENTITY = "现场处置交接回执"
    LIST_FIELDS = [
        "回执编号", "巡塘单", "设备维护单", "设备名称", "所在区域",
        "现场状态", "待办经办", "派单时间", "完结时间",
    ]

    # ---------------- 查询 ----------------

    def list_receipts(
        self,
        *,
        status: str | None = None,
        patrol_id: int | None = None,
        equip_id: int | None = None,
        only_pending: bool = False,
    ) -> list[dict[str, Any]]:
        rows = list(store.rows(self.MODULE))
        if status:
            rows = [row for row in rows if row.get("现场状态") == status]
        if patrol_id is not None:
            rows = [row for row in rows if row.get("巡塘单") == patrol_id]
        if equip_id is not None:
            rows = [row for row in rows if row.get("设备维护单") == equip_id]
        if only_pending:
            rows = [row for row in rows if row.get("现场状态") in (STATUS_PENDING, STATUS_REVIEW)]
        rows.sort(key=lambda row: int(row.get("id", 0)))
        return rows

    def get_receipt(self, receipt_id: int) -> dict[str, Any] | None:
        return store.find(self.MODULE, receipt_id)

    def find_linked(
        self, *, patrol_id: int | None = None, equip_id: int | None = None
    ) -> dict[str, Any] | None:
        """按任一侧单据找到已建立的交接回执，用于撤回/完工时核实实际动作。"""
        for row in store.rows(self.MODULE):
            if patrol_id is not None and row.get("巡塘单") == patrol_id:
                return row
            if equip_id is not None and row.get("设备维护单") == equip_id:
                return row
        return None

    # ---------------- 接续办理：巡塘把异常交给维修 ----------------

    def dispatch(self, patrol_id: int, equip_id: int) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE, PATROL_MODULE, EQUIP_MODULE):
            return self._dispatch(patrol_id, equip_id)

    def _dispatch(
        self, patrol_id: int, equip_id: int
    ) -> tuple[dict[str, Any] | None, str]:
        patrol = store.find(PATROL_MODULE, patrol_id)
        if patrol is None:
            return None, f"巡塘日志 {patrol_id} 不存在或已归档"
        equip = store.find(EQUIP_MODULE, equip_id)
        if equip is None:
            return None, f"养殖设备 {equip_id} 不存在或已归档"
        # 同一巡塘异常只派一次维修：已发维修不得因撤单再派
        existing = self.find_linked(patrol_id=patrol_id)
        if existing is not None:
            return existing, f"巡塘单 {patrol_id} 已派维修，交接回执 {existing['id']} 已在办，不得重复派单"
        linked_equip = self.find_linked(equip_id=equip_id)
        if linked_equip is not None:
            return None, (
                f"设备维护单 {equip_id} 已由巡塘单 {linked_equip['巡塘单']} 交接，"
                "同一维修回执不能再结案另一处巡塘异常"
            )
        # 跨区同名设备必须分开：按区域+安装位置核实，而不是只认设备名称
        zone = _zone_of(patrol)
        location = _location_of(equip)
        if zone and zone != "全部区域" and location and zone not in location:
            return None, (
                f"设备安装位置「{location}」不在巡塘区域「{zone}」内，"
                "跨区同名设备需分别建单，不能接续到本巡塘异常"
            )
        rows = store.rows(self.MODULE)
        receipt = {
            "id": _next_id(rows),
            "回执编号": f"FH-{patrol_id}-{equip_id}",
            "巡塘单": patrol_id,
            "设备维护单": equip_id,
            "设备名称": equip.get("设备名称", ""),
            "所在区域": zone,
            "安装位置": location,
            "现场状态": STATUS_PENDING,
            "待办经办": equip.get("维护人员") or "设备维护员",
            "派单时间": now_iso(),
            "完结时间": None,
            "现场动作": [],
        }
        rows.append(receipt)
        patrol["交接回执"] = receipt["回执编号"]
        equip["交接回执"] = receipt["回执编号"]
        return receipt, f"巡塘单 {patrol_id} 已把现场异常交接给设备维护单 {equip_id}"

    # ---------------- 现场动作核验（收拢点） ----------------

    def record_field_action(
        self, action: str, *, patrol_id: int | None = None, equip_id: int | None = None,
        operator: str | None = None, remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """登记一次现场动作并核验回执实际状态；幂等，不会结两份。"""
        if action not in FIELD_ACTIONS:
            return None, f"现场动作「{action}」不属于交接回执可执行范围"
        with store.edit(self.MODULE, PATROL_MODULE, EQUIP_MODULE):
            receipt = self.find_linked(patrol_id=patrol_id, equip_id=equip_id)
            if receipt is None:
                return None, "未找到对应的现场处置交接回执，无法核实现场动作"
            return self._record_action(receipt, action, operator, remark)

    def _record_action(
        self, receipt: dict[str, Any], action: str,
        operator: str | None, remark: str | None,
    ) -> tuple[dict[str, Any], str]:
        # 幂等：同一现场动作重复提交只回传既有回执，确认时刻保持首次值
        for event in receipt["现场动作"]:
            if event["动作"] == action:
                self._sync_sides(receipt)
                return receipt, f"{action}已登记（{event['确认时刻']}），无需重复办理"

        event = {
            "动作": action,
            "经办": operator or self._fallback_operator(receipt, action),
            "确认时刻": now_iso(),
            "备注": remark or "",
        }
        receipt["现场动作"].append(event)
        message = self._resolve(receipt, action)
        self._sync_sides(receipt)
        return receipt, message

    @staticmethod
    def _fallback_operator(receipt: dict[str, Any], action: str) -> str:
        if action == ACTION_EQUIP_FINISH:
            equip = store.find(EQUIP_MODULE, receipt["设备维护单"])
            return str((equip or {}).get("维护人员") or "设备维护员")
        patrol = store.find(PATROL_MODULE, receipt["巡塘单"])
        return str((patrol or {}).get("巡塘员") or "巡塘经办")

    def _resolve(self, receipt: dict[str, Any], action: str) -> str:
        """按两边实际动作回执核实结论：同一回执只结一次。

        两种冲突次序给出不同结论：
        - 撤回先返回、完工后补传：补传的是此前真实完工，现场以完工为准结案；
        - 完工先回执、撤回后到：原处置尚需查证，留待巡塘经办现场复核签认。
        """
        events = receipt["现场动作"]
        order = [event["动作"] for event in events]
        has_withdraw = ACTION_PATROL_WITHDRAW in order
        has_finish = ACTION_EQUIP_FINISH in order
        has_signoff = ACTION_PATROL_SIGNOFF in order

        if has_signoff:
            # 巡塘经办签认现场结果：无论维修完工是否补传，现场事实以此签认为准
            self._close(receipt)
            return "巡塘经办已签认现场结果，交接回执结案"
        if has_withdraw and has_finish:
            if order.index(ACTION_PATROL_WITHDRAW) < order.index(ACTION_EQUIP_FINISH):
                # 撤回先被服务端收到，维修工作台补交真实完工：撤回不得抹掉完工事实
                self._close(receipt)
                return "巡塘撤回与设备完工均已回执，现场实际已完工，交接回执结案"
            # 维修在途先完工、巡塘撤回后到：冲突留给明确的经办现场复核
            receipt["现场状态"] = STATUS_REVIEW
            patrol = store.find(PATROL_MODULE, receipt["巡塘单"])
            receipt["待办经办"] = str((patrol or {}).get("巡塘员") or "巡塘经办")
            return "设备完工与巡塘撤回冲突，原处置尚需查证，转巡塘经办现场复核"
        if has_withdraw:
            receipt["现场状态"] = STATUS_WITHDRAWN
            receipt["待办经办"] = None
            return "巡塘撤回已返回，现场尚未见维修完工回执，待维修工作台补交确认"
        if has_finish:
            # 维修先完工、撤回尚未到：原处置尚需查证，留给明确的经办做现场复核
            receipt["现场状态"] = STATUS_REVIEW
            patrol = store.find(PATROL_MODULE, receipt["巡塘单"])
            receipt["待办经办"] = str((patrol or {}).get("巡塘员") or "巡塘经办")
            return "设备完工已回执，巡塘处置待办转入现场复核"
        receipt["现场状态"] = STATUS_PENDING
        return f"{action}已登记，现场处置继续在办"

    @staticmethod
    def _close(receipt: dict[str, Any]) -> None:
        if receipt["现场状态"] != STATUS_CLOSED:
            receipt["现场状态"] = STATUS_CLOSED
            receipt["完结时间"] = now_iso()
            receipt["待办经办"] = None

    # ---------------- 两边单据同步：同一事实、同一确认时刻 ----------------

    def _sync_sides(self, receipt: dict[str, Any]) -> None:
        """把回执结论同步到巡塘处置待办与设备维护单，共用同一状态字段。"""
        patrol = store.find(PATROL_MODULE, receipt["巡塘单"])
        equip = store.find(EQUIP_MODULE, receipt["设备维护单"])
        finish_event = next(
            (event for event in receipt["现场动作"] if event["动作"] == ACTION_EQUIP_FINISH),
            None,
        )
        finish_time = finish_event["确认时刻"] if finish_event else None
        review_event = next(
            (event for event in receipt["现场动作"] if event["动作"] == ACTION_PATROL_SIGNOFF),
            None,
        )
        review_time = review_event["确认时刻"] if review_event else None

        if patrol is not None:
            patrol["现场处置状态"] = receipt["现场状态"]
            patrol["交接回执"] = receipt["回执编号"]
            patrol["设备完工结论"] = "已完工" if finish_event else None
            patrol["设备完工时刻"] = finish_time
            patrol["现场复核时刻"] = review_time
            # 完工结论同步到巡塘处置待办：已结的不再挂待办，未结的指定明确经办
            if receipt["现场状态"] in (STATUS_CLOSED, STATUS_WITHDRAWN):
                patrol["现场处置待办"] = False
            else:
                patrol["现场处置待办"] = True
                patrol["现场处置经办"] = receipt["待办经办"]
        if equip is not None:
            equip["现场处置状态"] = receipt["现场状态"]
            equip["交接回执"] = receipt["回执编号"]
            # P6 已发生的设备完工不得因撤回巡塘报告而变成未完工
            equip["现场完工结论"] = "已完工" if finish_event else None
            equip["现场完工时刻"] = finish_time

    def mark_equip_finished(self, equip_id: int) -> tuple[dict[str, Any] | None, str]:
        """设备维护「提交养殖设备」完工时调用，复用统一现场核验。"""
        receipt = self.find_linked(equip_id=equip_id)
        if receipt is None:
            return None, "该设备未关联巡塘交接，按设备维护常规流程确认"
        return self._record_action(receipt, ACTION_EQUIP_FINISH, None, None)

    def mark_patrol_withdrawn(self, patrol_id: int) -> tuple[dict[str, Any] | None, str]:
        """巡塘「撤回记录」时调用，核实维修在途的实际完工回执。"""
        receipt = self.find_linked(patrol_id=patrol_id)
        if receipt is None:
            return None, "该巡塘单未交接维修，按巡塘常规流程撤回"
        return self._record_action(receipt, ACTION_PATROL_WITHDRAW, None, None)
