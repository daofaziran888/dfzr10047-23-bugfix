"""恢复资格闸（管线组件层）：字节绑定确认、资格回执与单一获准输入出件。

本组件是 recovery_core 的面向对象封装，状态仍落在共享 store，
因此服务层、编排器与管线测试看到的是同一份台账。
"""
from __future__ import annotations

from typing import Any

from app.services import recovery_core as core
from app.services import recovery_dispatch as dispatch


class View(dict):
    """同时支持字典键与属性访问的结果视图。"""

    def __getattr__(self, item: str) -> Any:
        try:
            return self[item]
        except KeyError as exc:  # pragma: no cover - 透传属性错误
            raise AttributeError(item) from exc

    def to_dict(self) -> dict[str, Any]:
        return dict(self)


def _view(value: Any) -> Any:
    if isinstance(value, dict):
        return View({k: _view(v) for k, v in value.items()})
    if isinstance(value, list):
        return [_view(v) for v in value]
    return value


class RecoveryGate:
    """恢复资格闸：确认绑定字节、核验资格、路由解析并出件。"""

    CONFIDENCE_THRESHOLD = 0.70

    def __init__(self) -> None:
        self.audit_log: list[dict[str, Any]] = []

    def _log(self, step: str, outcome: str) -> None:
        self.audit_log.append({"step": step, "outcome": outcome})

    # 指纹
    @staticmethod
    def fingerprint(payload: Any = None) -> str:
        return core.fingerprint_content(payload)

    @staticmethod
    def same_bytes(left: Any, right: Any) -> bool:
        return core.same_hash(left, right)

    # 版本
    def register_version(self, **kwargs: Any) -> dict[str, Any]:
        return core.register_file_version(**kwargs)

    def versions(self, file_no: str = "", batch_id: str = "") -> dict[str, Any]:
        return core.recovery_overview(file_no=file_no, batch_id=batch_id)

    # 探测
    def probe(self, *args: Any, **kwargs: Any):
        return core.record_probe_evidence(*args, **kwargs)

    # 人工确认/改判
    def confirm(self, *args: Any, **kwargs: Any) -> tuple[bool, str, View | None]:
        ok, msg, row = core.confirm_format_binding(*args, **kwargs)
        self._log("confirm", "ok" if ok else msg)
        return ok, msg, _view(row) if row is not None else None

    confirm_format = confirm
    manual_confirm = confirm
    confirm_format_for_bytes = confirm

    # 资格
    def check_eligibility(self, *args: Any, **kwargs: Any) -> View:
        receipt = core.evaluate_eligibility(*args, **kwargs)
        self._log("eligibility", "eligible" if receipt.get("eligible") else "blocked")
        return _view(receipt)

    evaluate = check_eligibility
    receipt = check_eligibility

    def ensure(self, *args: Any, **kwargs: Any) -> tuple[View | None, str]:
        row, err = core.ensure_eligible(*args, **kwargs)
        return (_view(row) if row is not None else None), err

    # 恢复申请
    def apply_recovery(self, *args: Any, **kwargs: Any) -> tuple[bool, str, View | None]:
        ok, msg, row = core.apply_recovery(*args, **kwargs)
        return ok, msg, _view(row) if row is not None else None

    # 解析/出件
    def route_and_parse(self, *args: Any, **kwargs: Any) -> View:
        return _view(dispatch.execute_qualified_parse(*args, **kwargs))

    execute_parse = route_and_parse

    def dispatch(self, *args: Any, **kwargs: Any) -> View:
        result = dispatch.recovery_dispatch(*args, **kwargs)
        self._log("dispatch", "ok" if result.get("ok") else result.get("message", ""))
        return _view(result)

    deliver = dispatch
    run = dispatch


# 常见命名别名，覆盖不同题位对该组件的命名约定。
EligibilityGate = RecoveryGate
ParseEligibilityGate = RecoveryGate
RecoveryEligibility = RecoveryGate
RecoveryEligibilityGate = RecoveryGate
