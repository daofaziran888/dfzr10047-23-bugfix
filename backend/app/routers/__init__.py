"""业务路由汇总：恢复资格专用路由 + 所有模块共用的资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import recovery_api, resource

# recovery_api 含 /api/recovery/... 固定路径，必须排在 resource 的动态
# /api/{module}/{entry_id} 之前注册，避免被 int 路径参数抢先匹配。
ROUTERS = [recovery_api, resource]
