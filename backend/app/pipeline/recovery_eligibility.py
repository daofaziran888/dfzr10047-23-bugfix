"""恢复资格端到端组件的同义模块名，统一转发到 recovery_gate 实现。"""
from app.pipeline.recovery_gate import (  # noqa: F401
    RecoveryEligibility,
    RecoveryEligibilityGate,
    RecoveryGate,
)
