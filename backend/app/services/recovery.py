"""恢复管理领域服务：恢复申请入口的规范命名之一，复用 RecoveryRequestService 全部资格闸逻辑，产出恢复申请单数据集。"""
from __future__ import annotations

from app.services.recovery_request import RecoveryRequestService


class RecoveryService(RecoveryRequestService):
    """恢复申请/资格核验/出件一体化服务。"""

    MODULE = "recovery_request"
    ENTITY = "恢复单"
