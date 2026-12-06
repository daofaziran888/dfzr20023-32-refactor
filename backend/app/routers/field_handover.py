"""现场处置交接回执 API：接续派单、现场动作核验与处置待办查询。

巡塘与设备两侧的现场动作统一在此核实，页面凭回执看到现场是否已结、
谁还需要办现场复核；动作接口统一返回 ``{ok, message}``。
"""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services.field_handover import (
    ACTION_EQUIP_FINISH,
    ACTION_PATROL_SIGNOFF,
    ACTION_PATROL_WITHDRAW,
    FIELD_ACTIONS,
    FieldHandoverService,
)

router = APIRouter(prefix="/api/field-handover", tags=["现场处置交接"])

handover_svc = FieldHandoverService()


class DispatchPayload(BaseModel):
    patrol_id: int = Field(gt=0)
    equip_id: int = Field(gt=0)


class FieldActionPayload(BaseModel):
    action: Literal[
        ACTION_PATROL_WITHDRAW,  # type: ignore[valid-type]
        ACTION_EQUIP_FINISH,
        ACTION_PATROL_SIGNOFF,
    ]
    patrol_id: int | None = Field(default=None, gt=0)
    equip_id: int | None = Field(default=None, gt=0)
    operator: str | None = None
    remark: str | None = None


@router.get("/receipts")
def list_receipts(
    status: str | None = None,
    patrol_id: int | None = None,
    equip_id: int | None = None,
    only_pending: bool = False,
) -> dict[str, Any]:
    """办理完成后查询两笔实际回执，可按状态/任一侧单据过滤。"""
    rows = handover_svc.list_receipts(
        status=status, patrol_id=patrol_id, equip_id=equip_id, only_pending=only_pending,
    )
    return {"ok": True, "total": len(rows), "items": rows}


@router.get("/receipts/{receipt_id}")
def get_receipt(receipt_id: int) -> dict[str, Any]:
    receipt = handover_svc.get_receipt(receipt_id)
    if receipt is None:
        return {"ok": False, "message": f"交接回执 {receipt_id} 不存在"}
    return {"ok": True, "item": receipt}


@router.get("/todos")
def field_todos() -> dict[str, Any]:
    """巡塘处置待办：仍需现场办理或复核的回执及明确经办。"""
    rows = handover_svc.list_receipts(only_pending=True)
    return {"ok": True, "total": len(rows), "items": rows}


@router.post("/dispatch")
def dispatch(payload: DispatchPayload) -> dict[str, Any]:
    """接续办理：巡塘单把现场异常交给设备维护，建立交接回执。"""
    receipt, message = handover_svc.dispatch(payload.patrol_id, payload.equip_id)
    return {"ok": receipt is not None, "message": message, "entry": receipt}


@router.post("/field-actions")
def field_action(payload: FieldActionPayload) -> dict[str, Any]:
    """登记现场动作（撤回/完工/签认）并核实两边实际动作，幂等不结两份。"""
    if payload.patrol_id is None and payload.equip_id is None:
        return {"ok": False, "message": "需提供 patrol_id 或 equip_id 以定位交接回执"}
    receipt, message = handover_svc.record_field_action(
        payload.action,
        patrol_id=payload.patrol_id,
        equip_id=payload.equip_id,
        operator=payload.operator,
        remark=payload.remark,
    )
    return {"ok": receipt is not None, "message": message, "entry": receipt}
