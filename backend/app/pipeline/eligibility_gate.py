"""资格闸组件的同义模块名，统一转发到 recovery_gate 实现。"""
from app.pipeline.recovery_gate import (  # noqa: F401
    EligibilityGate,
    ParseEligibilityGate,
    RecoveryEligibility,
    RecoveryEligibilityGate,
    RecoveryGate,
    View,
)
