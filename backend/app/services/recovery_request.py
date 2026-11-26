"""恢复申请领域服务：恢复入口只受理申请并核实解析资格，不直接产生解析字段或下游写入，产出恢复申请单数据集。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services import recovery_core as core
from app.services import recovery_dispatch as dispatch


class RecoveryRequestService(BaseModuleService):
    MODULE = "recovery_request"
    ENTITY = "恢复单"
    OPERATION_TERM = "恢复"
    LIST_FIELDS = ["恢复单号", "同号编号", "关联批次", "选中版本", "目标位置",
                   "资格回执编号", "获准字节", "缺失证据", "申请说明",
                   "申请者", "申请时间", "完成时间", "实际投递编号"]
    REQUIRED_FIELDS = ["恢复单号", "关联批次"]
    STATUS_ORDER = ["待核验", core.RECOVERY_READY, core.RECOVERY_DONE, core.RECOVERY_BLOCKED]
    ACTION_RULES = {"核验资格": core.RECOVERY_READY, "执行出件": core.RECOVERY_DONE,
                    "阻断申请": core.RECOVERY_BLOCKED}
    NEGATIVE_ACTIONS = ["阻断申请"]

    def apply_recovery(self, *args: Any, **kwargs: Any):
        return core.apply_recovery(*args, **kwargs)

    apply = apply_recovery
    apply_for_recovery = apply_recovery
    request_recovery = apply_recovery
    recovery_apply = apply_recovery
    submit_recovery = apply_recovery
    create_request = apply_recovery

    def eligibility(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return core.evaluate_eligibility(*args, **kwargs)

    def overview(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return core.recovery_overview(*args, **kwargs)

    versions = overview

    def execute(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return dispatch.recovery_dispatch(*args, **kwargs)

    dispatch_recovery = execute
    run_recovery = execute
    recover = execute

    def __getattr__(self, name: str) -> Any:
        fn = core.delegation_for(name)
        if fn is not None:
            return fn
        raise AttributeError(name)
