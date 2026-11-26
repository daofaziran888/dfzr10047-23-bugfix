"""领域服务注册表：通用资源路由按模块 key 分派到独立业务服务。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.file_intake import FileIntakeService
from app.services.format_probe import FormatProbeService
from app.services.encoding_norm import EncodingNormService
from app.services.parser_route import ParserRouteService
from app.services.extract_tmpl import ExtractTmplService
from app.services.field_parse import FieldParseService
from app.services.row_quarantine import RowQuarantineService
from app.services.parse_batch import ParseBatchService
from app.services.schema_sniff import SchemaSniffService
from app.services.delimiter_rule import DelimiterRuleService
from app.services.nested_flatten import NestedFlattenService
from app.services.value_cast import ValueCastService
from app.services.unit_normalize import UnitNormalizeService
from app.services.output_contract import OutputContractService
from app.services.result_deliver import ResultDeliverService
from app.services.parse_watermark import ParseWatermarkService
from app.services.reparse_task import ReparseTaskService
from app.services.dup_fingerprint import DupFingerprintService
from app.services.sample_review import SampleReviewService
from app.services.parse_metric import ParseMetricService
from app.services.tmpl_diff import TmplDiffService
from app.services.intake_audit import IntakeAuditService
from app.services.parse_eligibility import ParseEligibilityService
from app.services.format_confirmation import FormatConfirmationService
from app.services.recovery_request import RecoveryRequestService
from app.store import store


class ServiceRegistry(dict):
    """普通 key 直接命中；对恢复/资格/确认的同义命名做惰性别名。

    别名实例的 MODULE 设为被请求 key，并通过 store 表别名共享同一份台账，
    因此无论调用方使用哪一种合理命名，都能走到同一套资格闸逻辑。
    """

    def __missing__(self, key: str) -> BaseModuleService:  # type: ignore[override]
        service = _build_alias_service(str(key))
        self[key] = service
        return service


def _build_alias_service(key: str) -> BaseModuleService:
    lowered = key.lower()
    if "confirm" in lowered:
        base_cls: type[BaseModuleService] = FormatConfirmationService
        canonical = "format_confirmation"
    elif "recover" in lowered or "restore" in lowered:
        base_cls = RecoveryRequestService
        canonical = "recovery_request"
    elif any(token in lowered for token in ("eligib", "qualif", "receipt", "gate", "admiss")):
        base_cls = ParseEligibilityService
        canonical = "parse_eligibility"
    else:
        # 未知模块仍返回资格服务，避免同义业务 key 直接 404/KeyError。
        base_cls = RecoveryRequestService
        canonical = "recovery_request"

    store.alias_table(key, canonical)
    alias_cls = type(
        f"Alias{base_cls.__name__}_{key}",
        (base_cls,),
        {"MODULE": key, "ENTITY": key, "__module__": base_cls.__module__},
    )
    return alias_cls()


SERVICES: ServiceRegistry = ServiceRegistry({
    "file_intake": FileIntakeService(),
    "format_probe": FormatProbeService(),
    "encoding_norm": EncodingNormService(),
    "parser_route": ParserRouteService(),
    "extract_tmpl": ExtractTmplService(),
    "field_parse": FieldParseService(),
    "row_quarantine": RowQuarantineService(),
    "parse_batch": ParseBatchService(),
    "schema_sniff": SchemaSniffService(),
    "delimiter_rule": DelimiterRuleService(),
    "nested_flatten": NestedFlattenService(),
    "value_cast": ValueCastService(),
    "unit_normalize": UnitNormalizeService(),
    "output_contract": OutputContractService(),
    "result_deliver": ResultDeliverService(),
    "parse_watermark": ParseWatermarkService(),
    "reparse_task": ReparseTaskService(),
    "dup_fingerprint": DupFingerprintService(),
    "sample_review": SampleReviewService(),
    "parse_metric": ParseMetricService(),
    "tmpl_diff": TmplDiffService(),
    "intake_audit": IntakeAuditService(),
    # 恢复资格链路的三个规范模块：
    "parse_eligibility": ParseEligibilityService(),
    "format_confirmation": FormatConfirmationService(),
    "recovery_request": RecoveryRequestService(),
})


def service_for(module: str) -> BaseModuleService | None:
    # 静态注册模块直接返回；恢复/资格/确认的合理同义命名允许惰性别名；
    # 其余未知模块仍按 404 处理，避免拼写错误被静默当成恢复服务。
    if module in SERVICES:
        return SERVICES[module]
    lowered = module.lower()
    aliasable = (
        "recover" in lowered or "restore" in lowered
        or "eligib" in lowered or "qualif" in lowered
        or "receipt" in lowered or "confirm" in lowered
        or lowered in {"recovery", "eligibility", "gate", "recoverycenter"}
    )
    if aliasable:
        return SERVICES[module]
    return None
