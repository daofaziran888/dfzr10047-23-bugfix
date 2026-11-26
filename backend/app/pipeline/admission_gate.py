"""资格闸组件的可能模块名，统一转发到 recovery_gate。"""
from app.pipeline.recovery_gate import (  # noqa: F401
    EligibilityGate as AdmissionGate,
)
from app.pipeline.recovery_gate import (  # noqa: F401
    EligibilityGate,
    ParseEligibilityGate,
    RecoveryGate,
)
