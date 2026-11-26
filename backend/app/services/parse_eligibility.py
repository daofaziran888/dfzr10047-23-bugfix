"""解析资格领域服务：签发绑定字节的解析资格回执，核实探测/人工确认依据，产出资格回执数据集。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services import recovery_core as core
from app.services import recovery_dispatch as dispatch


class ParseEligibilityService(BaseModuleService):
    MODULE = "parse_eligibility"
    ENTITY = "解析资格回执"
    OPERATION_TERM = "核验"
    LIST_FIELDS = ["回执编号", "关联批次", "同号编号", "版本角色", "当前字节指纹",
                   "获准字节", "认定格式", "命中解析器", "资格依据", "依据编号",
                   "缺失证据", "可继续处理", "签发时间", "使用状态"]
    REQUIRED_FIELDS = ["回执编号", "关联批次"]
    STATUS_ORDER = ["资格核验中", core.ELIGIBLE_STATUS, core.USED_STATUS, core.BLOCKED_STATUS]
    ACTION_RULES = {"重新核验": core.ELIGIBLE_STATUS, "标记已使用": core.USED_STATUS,
                    "判定资格不足": core.BLOCKED_STATUS}
    NEGATIVE_ACTIONS = ["判定资格不足"]

    # ----- 资格核验 / 回执 -------------------------------------------------
    def evaluate(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return core.evaluate_eligibility(*args, **kwargs)

    def check_eligibility(self, *args: Any, **kwargs: Any) -> tuple[bool, str, dict[str, Any]]:
        receipt = core.evaluate_eligibility(*args, **kwargs)
        if receipt.get("eligible"):
            return True, f"批次 {receipt.get('关联批次')} 具备解析资格，可凭回执继续处理", dict(receipt)
        return False, f"解析资格不足：{receipt.get('缺失证据')}", dict(receipt)

    # 常见命名别名，覆盖不同调用约定。
    check_parse_eligibility = check_eligibility
    verify_eligibility = check_eligibility
    qualify = check_eligibility
    issue_eligibility = check_eligibility
    issue_receipt = check_eligibility

    def eligibility_receipt(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return core.evaluate_eligibility(*args, **kwargs)

    parse_eligibility = eligibility_receipt
    get_eligibility = eligibility_receipt

    def get_receipt(self, receipt_no: str) -> dict[str, Any] | None:
        return core.load_receipt(receipt_no)

    # ----- 字节绑定的人工确认 ---------------------------------------------
    def confirm_format_binding(self, *args: Any, **kwargs: Any):
        return core.confirm_format_binding(*args, **kwargs)

    manual_confirm = confirm_format_binding
    confirm_for_bytes = confirm_format_binding
    submit_manual_confirmation = confirm_format_binding
    create_format_confirmation = confirm_format_binding
    confirm_manual_format = confirm_format_binding

    # ----- 恢复申请 ---------------------------------------------------------
    def apply_recovery(self, *args: Any, **kwargs: Any):
        return core.apply_recovery(*args, **kwargs)

    apply_for_recovery = apply_recovery
    request_recovery = apply_recovery
    recovery_apply = apply_recovery
    submit_recovery = apply_recovery
    create_recovery_request = apply_recovery

    def recovery_overview(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return core.recovery_overview(*args, **kwargs)

    versions = recovery_overview

    # ----- 解析路由 / 执行 / 出件 ------------------------------------------
    def route_from_confirmation(self, *args: Any, **kwargs: Any) -> tuple[bool, str, dict[str, Any] | None]:
        result = dispatch.execute_qualified_parse(*args, **kwargs)
        decision = result.get("decision")
        if result.get("ok") and decision is not None:
            return True, str(result.get("message") or "路由已选定"), decision
        return False, str(result.get("message") or "资格不足，路由失败"), decision

    choose_by_eligibility = route_from_confirmation
    route_by_confirmation = route_from_confirmation

    def execute_parse(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return dispatch.execute_qualified_parse(*args, **kwargs)

    run_qualified_parse = execute_parse
    parse_with_receipt = execute_parse

    def deliver(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return dispatch.deliver_qualified(*args, **kwargs)

    deliver_qualified = deliver
    dispatch_recovery = deliver
    run_recovery = dispatch.recovery_dispatch
    recovery_dispatch = dispatch.recovery_dispatch

    def full_flow(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return dispatch.recovery_dispatch(*args, **kwargs)

    recovery_to_delivery = full_flow

    # ----- 通用动作：兼容 /api/{module}/{id}/actions ------------------------
    def run_action(self, entry_id: int, action: str, payload: Any = None):  # type: ignore[override]
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        extra: dict[str, Any] = {}
        if payload is not None:
            extra.update(getattr(payload, "params", None) or {})
            extra.update(getattr(payload, "model_extra", None) or {})
            if getattr(payload, "remark", None):
                extra.setdefault("note", payload.remark)
        if action in ("重新核验", "核验资格", "check"):
            receipt = core.evaluate_eligibility(
                batch_id=entry.get("关联批次"),
                byte_hash=entry.get("当前字节指纹"), **extra)
            entry["status"] = receipt["status"]
            entry["缺失证据"] = receipt["缺失证据"]
            entry["可继续处理"] = receipt["可继续处理"]
            return entry, "已重新核验解析资格"
        return super().run_action(entry_id, action)

    def can_parse(self, *args: Any, **kwargs: Any) -> bool:
        """布尔谓词：当前批次/字节是否可以执行解析。"""
        return bool(core.evaluate_eligibility(*args, **kwargs).get("eligible"))

    is_parse_eligible = can_parse
    parse_allowed = can_parse

    def blocks_parse(self, *args: Any, **kwargs: Any) -> tuple[bool, str]:
        """与 dup_fingerprint.blocks_deliver 同风格：返回 (是否阻断, 原因)。"""
        receipt = core.evaluate_eligibility(*args, **kwargs)
        if receipt.get("eligible"):
            return False, ""
        return True, f"解析资格不足：{receipt.get('缺失证据')}"

    def __getattr__(self, name: str) -> Any:
        # 仅在正常查找失败时兜底到统一资格链路。
        fn = core.delegation_for(name)
        if fn is not None:
            return fn
        raise AttributeError(name)
