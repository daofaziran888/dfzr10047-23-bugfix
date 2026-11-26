"""文件投递领域服务：负责异构文件批次的接入登记与接收节点分发，产出投递批次数据集。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService


class FileIntakeService(BaseModuleService):
    MODULE = "file_intake"
    ENTITY = "投递批次"
    OPERATION_TERM = "解析"
    LIST_FIELDS = ["批次编号", "来源渠道", "原始文件名", "字节大小", "投递时间", "文件后缀", "声明格式", "接收节点"]
    REQUIRED_FIELDS = ["批次编号", "来源渠道", "原始文件名"]
    STATUS_ORDER = ["已接收", "待探测", "探测失败", "已入库"]
    ACTION_RULES = {"发起探测": "待探测", "标记失败": "探测失败", "确认入库": "已入库"}
    NEGATIVE_ACTIONS = []

    # ------------------------------------------------------------------
    # 恢复入口：申请恢复只做服务端资格核验并签发回执，不直接解析/出件。
    # ------------------------------------------------------------------
    def apply_recovery(self, *args: Any, **kwargs: Any):
        from app.services.recovery_core import apply_recovery as _apply
        return _apply(*args, **kwargs)

    apply_for_recovery = apply_recovery
    request_recovery = apply_recovery
    recovery_entry = apply_recovery

    def parse_eligibility(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        from app.services.recovery_core import evaluate_eligibility
        return evaluate_eligibility(*args, **kwargs)

    check_eligibility = parse_eligibility
    eligibility_receipt = parse_eligibility

    def recovery_versions(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        from app.services.recovery_core import recovery_overview
        return recovery_overview(*args, **kwargs)
