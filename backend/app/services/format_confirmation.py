"""格式确认领域服务：保存与确认时原字节绑定的人工确认/改判记录，产出格式确认记录数据集。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services import recovery_core as core


class FormatConfirmationService(BaseModuleService):
    MODULE = "format_confirmation"
    ENTITY = "格式确认记录"
    OPERATION_TERM = "确认"
    LIST_FIELDS = ["确认编号", "关联批次", "同号编号", "版本角色", "字节指纹",
                   "确认时魔数", "确认格式", "确认结论", "确认依据",
                   "操作者标识", "确认时间", "输入快照"]
    REQUIRED_FIELDS = ["确认编号", "关联批次", "字节指纹", "确认格式"]
    STATUS_ORDER = ["待确认", "已确认", "已改判"]
    ACTION_RULES = {"确认格式": "已确认", "人工改判": "已改判"}
    NEGATIVE_ACTIONS = []

    def confirm(self, *args: Any, **kwargs: Any):
        return core.confirm_format_binding(*args, **kwargs)

    confirm_format = confirm
    confirm_format_binding = confirm
    manual_confirm = confirm
    submit = confirm
    create_confirmation = confirm

    def for_bytes(self, batch_id: str, byte_hash: str) -> dict[str, Any] | None:
        return core.confirmation_for_bytes(batch_id, byte_hash)

    def history_of(self, batch_id: str) -> list[dict[str, Any]]:
        return [r for r in self.list_entries(filters={"关联批次": batch_id}, size=1000)[0]]
