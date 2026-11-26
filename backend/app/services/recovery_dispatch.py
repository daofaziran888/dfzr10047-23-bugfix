"""获准输入的解析执行与出件：资格闸 → 字节一致核对 → 幂等解析 → 台账 → 送达回执。。"""
from __future__ import annotations

from typing import Any

from app.services import recovery_core as core
from app.services.field_parse import FieldParseService
from app.services.result_deliver import ResultDeliverService
from app.store import store


def _coerce(value: Any, field_def: dict[str, Any] | None) -> tuple[Any, bool, str]:
    """按模板定义做轻量转型；未给定义时原样保留，保证“解析值来自真实输入”。"""
    raw = "" if value is None else str(value)
    if not field_def:
        return raw, True, ""
    ftype = str(field_def.get("type") or "str")
    try:
        if ftype in ("int", "int64", "integer"):
            return int(float(raw)), True, ""
        if ftype in ("float", "float64", "double", "number"):
            return float(raw), True, ""
        if ftype in ("bool", "boolean"):
            return raw.lower() in ("1", "true", "yes", "是"), True, ""
        return raw, True, ""
    except (TypeError, ValueError):
        return raw, False, f"无法解析为{ftype}"


def _find_existing_valid_parse(input_hash: str, batch_id: str) -> dict[str, Any] | None:
    """同字节内容只允许一次有效解析：跨批次按输入指纹查找台账。"""
    if not input_hash:
        return None
    for row in store.rows("parse_batch"):
        if row.get("输入指纹") and core.same_hash(row.get("输入指纹"), input_hash) \
                and row.get("批次状态") not in ("已作废",):
            return row
    # 兼容只在本批次记录指纹的情况。
    for row in store.rows("parse_batch"):
        if row.get("关联投递批次") == batch_id and row.get("真实输入指纹") \
                and core.same_hash(row.get("真实输入指纹"), input_hash):
            return row
    return None


def execute_qualified_parse(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """凭解析资格回执执行真实解析并同步已解析批次台账。

    关键闸口：
    - 回执必须 eligible；
    - 当次 raw_lines/file_bytes 的真实指纹必须等于回执获准字节；
    - 同指纹已有有效解析时幂等返回，不重复写字段明细。
    """
    batch_id = str(core.pick(kwargs, core._BATCH_KEYS, core.extract_subject(args, kwargs)))
    if not batch_id and kwargs.get("file_no"):
        effective = core.resolve_effective_input(**kwargs)
        if effective:
            batch_id = str(effective["batch_id"])
            kwargs["batch_id"] = batch_id
            kwargs.setdefault("receipt_no", effective["receipt"].get("回执编号"))
            kwargs.setdefault("input_hash", effective["byte_hash"])
    template_id = str(core.pick(kwargs, ("template_id", "template_no", "模板编号", "命中模板"), "ET-RECOVERY"))
    field_defs = kwargs.get("field_defs") or kwargs.get("fields") or []
    raw_lines = kwargs.get("raw_lines")
    if raw_lines is None:
        raw_lines = kwargs.get("data_rows") or kwargs.get("rows") or []
    parser_name = str(core.pick(kwargs, ("parser", "selected_parser", "parser_id", "命中解析器"), ""))
    decision_no = str(core.pick(kwargs, ("decision_id", "decision_no", "决策编号"), f"PR-{batch_id}"))
    decide_time = str(core.pick(kwargs, core._TIME_KEYS, ""))

    input_hash = core.extract_hash(*args, **kwargs) or core.fingerprint_content(list(raw_lines))

    gate_kwargs = dict(kwargs)
    gate_kwargs["input_hash"] = input_hash
    receipt, err = core.ensure_eligible(*args, **gate_kwargs)
    if err:
        return {"ok": False, "stage": "eligibility", "message": err,
                "receipt": receipt, "fields": [], "duplicate": False}

    approved_format = str((receipt or {}).get("认定格式") or kwargs.get("resolved_format") or "")
    if not parser_name:
        parser_name = str((receipt or {}).get("命中解析器") or "")
        if not parser_name and approved_format:
            chain = core.PARSER_CHAINS.get(approved_format) or []
            parser_name = chain[0] if chain else ""

    # 解析路由留痕：路由依据明确引用格式确认/资格回执取得的获准字节与解析器。
    decision = _write_route_decision(
        decision_no, batch_id, approved_format, parser_name,
        str((receipt or {}).get("回执编号") or ""), input_hash, decide_time)

    existing = _find_existing_valid_parse(input_hash, batch_id)
    if existing is not None and kwargs.get("allow_duplicate") is not True:
        return {
            "ok": True, "stage": "field_parse", "duplicate": True,
            "message": f"字节 {core.short_hash(input_hash)} 已有有效解析 "
                       f"{existing.get('批次记录编号')}，同内容重复提交只记一次有效解析",
            "batch": existing, "decision": decision, "receipt": receipt,
            "input_hash": input_hash, "success_rows": int(existing.get("成功行数") or 0),
            "fields": None,
        }

    field_svc = FieldParseService()
    defs_by_name = {str(d.get("name") or d.get("field_name")): d for d in field_defs if isinstance(d, dict)}
    written = 0
    success_rows = 0
    failed_rows = 0
    parse_no_seq = core.next_row_id("field_parse")
    for offset, raw in enumerate(raw_lines):
        row_num = offset + 1
        row_ok = True
        if isinstance(raw, dict):
            items = list(raw.items())
        elif isinstance(raw, str):
            columns = kwargs.get("column_names") or list(defs_by_name.keys())
            values = raw.split(",")
            items = [(columns[i] if i < len(columns) else f"col-{i}", v)
                     for i, v in enumerate(values)]
        else:
            items = [(k, raw[k]) for k in dir(raw) if not k.startswith("_")]
        for field_name, raw_value in items:
            fdef = defs_by_name.get(str(field_name))
            parsed_value, ok, reason = _coerce(raw_value, fdef)
            if fdef and fdef.get("nullable") is False and (raw_value in (None, "")):
                ok, reason = False, "不可为空"
            row_ok = row_ok and ok
            parse_no = f"FP-{batch_id}-{parse_no_seq}"
            parse_no_seq += 1
            entry = field_svc.record_parsed_field(
                parse_no, batch_id, template_id, str(field_name),
                "" if raw_value is None else str(raw_value),
                "" if parsed_value is None else str(parsed_value),
                1, row_num, ok)
            entry["输入指纹"] = input_hash
            if not ok:
                entry["error_reason"] = reason
        written += 1
        if row_ok:
            success_rows += 1
        else:
            failed_rows += 1

    batch_row = _sync_parse_batch(
        batch_id, parser_name, len(raw_lines), success_rows, failed_rows,
        input_hash, decision_no)

    if receipt is not None:
        receipt["使用状态"] = f"已用于{batch_row.get('批次记录编号')}"
        receipt["status"] = core.USED_STATUS
        # 回执保存当次解析实际使用的真实输入指纹。
        receipt["当次使用输入指纹"] = input_hash
        receipt["真实输入指纹"] = input_hash
        receipt["used_input_hash"] = input_hash

    return {
        "ok": True, "stage": "field_parse", "duplicate": False,
        "message": f"批次 {batch_id} 使用获准字节 {core.short_hash(input_hash)} "
                   f"经 {parser_name} 解析 {len(raw_lines)} 行",
        "batch": batch_row, "decision": decision, "receipt": receipt,
        "input_hash": input_hash, "success_rows": success_rows,
        "quarantined": failed_rows, "total_rows": len(raw_lines),
    }


def _write_route_decision(decision_no: str, batch_id: str, fmt: str, parser: str,
                          receipt_no: str, input_hash: str, decide_time: str) -> dict[str, Any]:
    rows = store.rows("parser_route")
    existing = next((r for r in rows if r.get("决策编号") == decision_no), None)
    if existing is not None:
        return existing
    entry = core.append_row("parser_route", {
        "决策编号": decision_no, "关联批次": batch_id,
        "推断格式": fmt, "命中解析器": parser,
        "备选解析器": "",
        "路由依据": (f"凭格式确认/资格回执 {receipt_no} 取得获准字节 "
                   f"{core.short_hash(input_hash)} 与解析器 {parser}"),
        "资格回执编号": receipt_no, "获准字节": input_hash,
        "回退次数": "0", "决策时间": decide_time,
    }, status="已选定" if parser else "路由失败", pending=False, abnormal=not parser)
    return entry


def _sync_parse_batch(batch_id: str, parser: str, total: int, success: int,
                      failed: int, input_hash: str, decision_no: str) -> dict[str, Any]:
    row = next((r for r in store.rows("parse_batch") if r.get("关联投递批次") == batch_id), None)
    status = "已闭合" if failed == 0 else "存在隔离"
    if row is None:
        row = core.append_row("parse_batch", {
            "批次记录编号": f"PB-{batch_id}", "关联投递批次": batch_id,
            "解析器标识": parser, "总行数": str(total),
            "成功行数": str(success), "隔离行数": str(failed),
            "批次状态": status, "完成时间": "",
            "输入指纹": input_hash, "真实输入指纹": input_hash,
            "路由决策编号": decision_no,
        }, status=status, pending=failed > 0, abnormal=failed > 0)
    else:
        row.update({
            "解析器标识": parser or row.get("解析器标识"),
            "总行数": str(total), "成功行数": str(success),
            "隔离行数": str(failed), "批次状态": status,
            "status": status, "pending": failed > 0, "abnormal": failed > 0,
            "输入指纹": input_hash, "真实输入指纹": input_hash,
            "路由决策编号": decision_no,
        })
    return row


def deliver_qualified(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """资格闸后的真实出件：送达回执保存当次使用的真实输入指纹。"""
    batch_id = str(core.pick(kwargs, core._BATCH_KEYS, core.extract_subject(args, kwargs)))
    if not batch_id and kwargs.get("file_no"):
        effective = core.resolve_effective_input(**kwargs)
        if effective:
            batch_id = str(effective["batch_id"])
            kwargs["batch_id"] = batch_id
            kwargs.setdefault("receipt_no", effective["receipt"].get("回执编号"))
            kwargs.setdefault("input_hash", effective["byte_hash"])
    deliver_no = str(core.pick(kwargs, ("deliver_id", "deliver_no", "record_id", "投递记录编号"),
                               f"RD-{batch_id}"))
    contract_no = str(core.pick(kwargs, ("contract_id", "contract_no", "关联契约"),
                                f"OC-{batch_id}"))
    target_path = str(core.pick(kwargs, ("target_path", "target", "目标位置"),
                                f"/data/recover/{batch_id}/"))
    output_format = str(core.pick(kwargs, ("output_format", "format", "投递格式"), "parquet"))
    deliver_time = str(core.pick(kwargs, ("deliver_time",) + core._TIME_KEYS, ""))
    row_count = int(kwargs.get("row_count") or kwargs.get("success_rows") or 0)

    input_hash = core.extract_hash(*args, **kwargs)

    # 若尚未解析，先执行资格闸解析（调用方也可先调 execute_qualified_parse）。
    parse_result = None
    if kwargs.get("skip_parse") is not True:
        parse_result = execute_qualified_parse(*args, **kwargs)
        if not parse_result.get("ok"):
            return {"ok": False, "stage": parse_result.get("stage", "eligibility"),
                    "message": parse_result.get("message"),
                    "receipt": parse_result.get("receipt"), "deliver": None}
        input_hash = parse_result.get("input_hash") or input_hash
        row_count = row_count or int(parse_result.get("success_rows") or 0)

    # 解析阶段已经过同一道资格闸时直接复用其回执，避免重复签发；
    # 显式 skip_parse 或调用方自带回执时再独立核验一次。
    receipt = (parse_result or {}).get("receipt") if parse_result else None
    err = ""
    if receipt is None:
        gate_kwargs = dict(kwargs)
        gate_kwargs["input_hash"] = input_hash
        receipt, err = core.ensure_eligible(*args, **gate_kwargs)
    elif kwargs.get("receipt_no") or kwargs.get("eligibility_no"):
        gate_kwargs = dict(kwargs)
        gate_kwargs["input_hash"] = input_hash
        checked, err = core.ensure_eligible(*args, **gate_kwargs)
        if checked is not None:
            receipt = checked
    if err:
        return {"ok": False, "stage": "eligibility", "message": err,
                "receipt": receipt, "deliver": None}

    svc = ResultDeliverService()
    ok, msg, record = svc.create_deliver_record(
        deliver_no, contract_no, target_path, row_count, output_format)

    if not ok and record is None and "不得被覆盖" in msg:
        existing = next((r for r in store.rows("result_deliver")
                         if r.get("目标位置") == target_path and r.get("status") == "已送达"), None)
        return {"ok": True, "stage": "result_deliver", "skipped": True,
                "message": msg, "deliver": existing, "input_hash": input_hash,
                "receipt": receipt, "parse": parse_result}
    if not ok:
        return {"ok": False, "stage": "result_deliver", "message": msg,
                "deliver": record, "receipt": receipt, "parse": parse_result}

    assert record is not None
    live = svc._find(deliver_no) or record
    live["资格回执编号"] = (receipt or {}).get("回执编号")
    live["获准字节"] = (receipt or {}).get("获准字节") or input_hash
    live["真实输入指纹"] = input_hash
    live["当次输入指纹"] = input_hash
    live["input_hash"] = input_hash
    live["关联批次"] = batch_id

    delivered, dmsg = svc.confirm_delivered(deliver_no, deliver_time)
    record = svc._find(deliver_no) or live
    if core.pick(kwargs, ("recovery_no", "恢复单号"), ""):
        rc_no = str(core.pick(kwargs, ("recovery_no", "恢复单号"), ""))
        rc = next((r for r in store.rows(core.RECOVERY_TABLE) if r.get("恢复单号") == rc_no), None)
        if rc is not None and delivered:
            rc["status"] = core.RECOVERY_DONE
            rc["实际投递编号"] = deliver_no
            rc["完成时间"] = deliver_time
    return {"ok": delivered, "stage": "result_deliver", "skipped": False,
            "message": dmsg, "deliver": record, "input_hash": input_hash,
            "receipt": receipt, "parse": parse_result}


def recovery_dispatch(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """端到端：资格核实 → 解析台账 → 单一获准输入出件。"""
    result = deliver_qualified(*args, **kwargs)
    result.setdefault("link", "recovery-eligibility-dispatch")
    return result
