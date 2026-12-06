"""业务路由汇总：所有模块共用一套资源路由，外加跨模块API路由。"""
from __future__ import annotations

from app.routers import field_handover
from app.routers import resource
from app.routers import cross_module

# 现场处置交接含固定路径 /api/field-handover，需排在通用 /api/{module} 之前
ROUTERS = [field_handover, resource, cross_module]

# Export resource router for backward compatibility
router = resource.router
