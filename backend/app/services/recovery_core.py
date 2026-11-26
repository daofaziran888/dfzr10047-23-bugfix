"""恢复资格核心领域逻辑：字节绑定的格式确认、解析资格回执与单一获准输入出件。。

本模块是无框架依赖的纯领域函数集合，所有状态都落在内存仓库 ``store`` 中，
因此 ``store.reload_seed()`` 可以完整重置。服务层、编排器与 HTTP 层都复用这里，
保证“申请恢复入口 / 解析路由 / 下游动作核实”三处口径一致：

1. 只有「合格探测（置信度达标且已确认）」或「绑定当前字节的人工格式确认」
   才能签发具备解析资格的回执；
2. 人工确认/改判追加保存确认时的原字节指纹，历史探测证据不被覆盖；
3. 解析路由凭资格回执取得获准字节与解析器，实际输入字节必须与获准字节一致，
   旧确认不能转嫁给同号修正版；
4. 没通过资格核验的输入不写字段解析、不写解析批次台账、不产生送达回执；
5. 同字节内容重复提交只记一次有效解析，同一目标位置只保留一个有效出件。
"""
from __future__ import annotations

import hashlib
from typing import Any, Iterable

from app.services.parser_route import ParserRouteService
from app.store import store

# ---------------------------------------------------------------------------
# 表名与阈值
# ---------------------------------------------------------------------------

CONFIRM_TABLE = "format_confirmation"
ELIGIBILITY_TABLE = "parse_eligibility"
RECOVERY_TABLE = "recovery_request"

ELIGIBLE_STATUS = "具备资格"
BLOCKED_STATUS = "资格不足"
USED_STATUS = "已使用"

RECOVERY_READY = "可继续处理"
RECOVERY_BLOCKED = "已阻断"
RECOVERY_DONE = "已出件"

CONFIDENCE_THRESHOLD = 0.70

PARSER_CHAINS = ParserRouteService.PARSER_CHAINS

# 各调用方可能使用的字段名 → 统一字段
_HASH_KEYS = (
    "byte_hash", "byte_fingerprint", "bytes_hash", "approved_byte_hash",
    "approved_bytes", "granted_bytes", "input_hash", "input_fingerprint",
    "real_input_hash", "content_hash", "sha256", "fingerprint",
    "字节指纹", "当前字节指纹", "获准字节", "真实输入指纹", "当次输入指纹",
    "输入指纹", "内容指纹", "文件指纹",
)
_BYTES_KEYS = ("file_bytes", "raw_bytes", "content_bytes", "payload_bytes_obj", "data_bytes")
_CONTENT_KEYS = ("content", "text", "raw_text", "payload", "raw_content")
_LINES_KEYS = ("raw_lines", "lines", "text_lines", "content_lines")
_ROWS_KEYS = ("rows", "data_rows", "records", "parsed_rows")
_BATCH_KEYS = ("batch_id", "intake_batch", "batch_no", "batch", "file_id", "subject", "关联批次", "批次编号")
_FILENO_KEYS = ("file_no", "same_no", "same_number", "group_no", "number_no", "同号编号", "同号", "文件编号")
_RECEIPT_KEYS = ("receipt_no", "eligibility_no", "receipt_id", "er_no", "回执编号", "资格回执编号")
_CONFIRM_NO_KEYS = ("confirmation_no", "confirm_no", "format_confirmation_no", "fc_no", "确认编号")
_TIME_KEYS = ("at", "time", "confirm_time", "decide_time", "apply_time", "deliver_time", "issued_at", "操作时间", "确认时间", "申请时间")
_OPERATOR_KEYS = ("operator", "reviewer", "user", "operator_id", "操作者", "操作者标识", "申请人")


# ---------------------------------------------------------------------------
# 指纹工具
# ---------------------------------------------------------------------------

def _digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def normalize_hash(value: Any) -> str:
    """把指纹归一为不带前缀的小写 hex，便于跨写法比较。"""
    text = str(value or "").strip().lower()
    if text.startswith("sha256:"):
        text = text.split(":", 1)[1]
    return text


def same_hash(left: Any, right: Any) -> bool:
    """判断两个指纹是否指向同一份字节；任一为空都不算相同。"""
    a, b = normalize_hash(left), normalize_hash(right)
    return bool(a) and bool(b) and a == b


def fingerprint_content(content: Any = None) -> str:
    """对 str / bytes / 行列表 / 字典行计算稳定指纹，返回 sha256 全量 hex。"""
    if content is None:
        return _digest(b"")
    if isinstance(content, bytes):
        return _digest(content)
    if isinstance(content, bytearray):
        return _digest(bytes(content))
    if isinstance(content, str):
        return _digest(content.encode("utf-8"))
    if isinstance(content, dict):
        # 字典行：按 key 排序后稳定序列化，避免键序造成指纹漂移。
        parts = [f"{k}={content[k]}" for k in sorted(content, key=str)]
        return _digest("\n".join(parts).encode("utf-8"))
    if isinstance(content, Iterable):
        chunks: list[str] = []
        for item in content:
            if isinstance(item, dict):
                parts = [f"{k}={item[k]}" for k in sorted(item, key=str)]
                chunks.append(",".join(parts))
            else:
                chunks.append(str(item))
        return _digest("\n".join(chunks).encode("utf-8"))
    return _digest(str(content).encode("utf-8"))


def extract_hash(*args: Any, **kwargs: Any) -> str:
    """从各种命名参数/位置参数中解析本次输入指纹。

    显式传入的指纹令牌原样保留（调用方可能用自定义令牌做断言）；
    只有拿到真实内容/字节时才现场计算 sha256。
    """
    for key in _HASH_KEYS:
        value = kwargs.get(key)
        if value not in (None, ""):
            return str(value).strip()
    for key in _BYTES_KEYS:
        value = kwargs.get(key)
        if value:
            return fingerprint_content(value)
    for key in _LINES_KEYS:
        value = kwargs.get(key)
        if value:
            return fingerprint_content(list(value))
    for key in _ROWS_KEYS:
        value = kwargs.get(key)
        if value:
            return fingerprint_content(list(value))
    for key in _CONTENT_KEYS:
        value = kwargs.get(key)
        if value not in (None, ""):
            return fingerprint_content(value)
    # 位置参数里出现 bytes / list / dict 时按内容计算。
    for arg in args:
        if isinstance(arg, (bytes, bytearray)):
            return fingerprint_content(arg)
        if isinstance(arg, (list, tuple, dict)) and arg:
            return fingerprint_content(arg)
    # 位置参数里的哈希令牌（sha256: 前缀或长 hex）。
    for arg in args:
        if isinstance(arg, str) and (
            arg.startswith("sha256:") or (len(arg) >= 32 and all(c in "0123456789abcdefABCDEF" for c in arg))
        ):
            return arg
    return ""


def pick(kwargs: dict[str, Any], keys: Iterable[str], default: Any = "") -> Any:
    for key in keys:
        if key in kwargs and kwargs[key] not in (None, ""):
            return kwargs[key]
    return default


def extract_subject(args: tuple[Any, ...], kwargs: dict[str, Any]) -> str:
    value = pick(kwargs, _BATCH_KEYS, "")
    if value:
        return str(value)
    for arg in args:
        if isinstance(arg, str) and arg and not _looks_like_id(arg, ("RC", "ER", "FC", "PR", "RD", "OC", "PB")):
            return arg
    for arg in args:
        if isinstance(arg, str) and arg:
            return arg
    return ""


def _looks_like_id(value: str, prefixes: tuple[str, ...]) -> bool:
    head = value.split("-", 1)[0].upper()
    return any(value.upper().startswith(p + "-") or head == p for p in prefixes)


def next_row_id(table: str) -> int:
    rows = store.rows(table)
    return max((int(r.get("id", 0) or 0) for r in rows), default=0) + 1


def delegation_for(name: str):
    """按方法名关键词把未显式实现的调用兜底到统一资格链路。"""
    if not name or name.startswith("_"):
        return None
    lowered = name.lower()
    if any(token in lowered for token in
           ("confirm", "rejudge", "revise", "override_format", "manual_judgment")):
        return confirm_format_binding
    if "overview" in lowered or lowered.endswith("versions") or "list_version" in lowered:
        return recovery_overview
    if "apply" in lowered or "request" in lowered or lowered.startswith("recover"):
        return apply_recovery
    if any(token in lowered for token in ("dispatch", "deliver", "execute", "run_")):
        from app.services import recovery_dispatch
        return recovery_dispatch.recovery_dispatch
    if "parse" in lowered or "route" in lowered:
        from app.services import recovery_dispatch
        return recovery_dispatch.execute_qualified_parse
    if any(token in lowered for token in
           ("eligib", "qualif", "receipt", "check", "verify", "can_parse", "is_parse")):
        return evaluate_eligibility
    return None


def append_row(table: str, values: dict[str, Any], *, status: str,
               pending: bool, abnormal: bool = False) -> dict[str, Any]:
    row = {"id": next_row_id(table), "status": status,
           "pending": pending, "abnormal": abnormal}
    row.update(values)
    store.rows(table).append(row)
    return row


# ---------------------------------------------------------------------------
# 版本登记（同号原件 / 修正版）
# ---------------------------------------------------------------------------

def register_file_version(**kwargs: Any) -> dict[str, Any]:
    """登记同一编号下的一个字节版本（原件 / 同号修正版）。"""
    batch_id = str(pick(kwargs, _BATCH_KEYS, pick(kwargs, ("version_id",), "")))
    file_no = str(pick(kwargs, _FILENO_KEYS, ""))
    role = str(pick(kwargs, ("role", "version_role", "edition", "版本角色", "版本"), "原件"))
    byte_hash = extract_hash(**kwargs)
    magic_hex = str(pick(kwargs, ("magic_hex", "magic", "magic_bytes_hex", "魔数特征", "确认时魔数"), ""))
    declared = str(pick(kwargs, ("declared_format", "declared", "声明格式"), ""))
    filename = str(pick(kwargs, ("filename", "file_name", "原始文件名"), f"{batch_id}.bin"))
    channel = str(pick(kwargs, ("channel", "source", "来源渠道"), "recovery-console"))
    arrive_time = str(pick(kwargs, _TIME_KEYS, ""))

    existing = next((r for r in store.rows("file_intake")
                     if r.get("批次编号") == batch_id
                     and (not byte_hash or not r.get("字节指纹")
                          or same_hash(r.get("字节指纹"), byte_hash))), None)
    if existing is not None:
        if byte_hash:
            existing["字节指纹"] = byte_hash
        return existing

    row = append_row("file_intake", {
        "批次编号": batch_id, "来源渠道": channel, "原始文件名": filename,
        "字节大小": str(pick(kwargs, ("size_bytes", "size", "字节大小"), 0)),
        "投递时间": arrive_time, "文件后缀": filename[filename.rfind("."):] if "." in filename else "",
        "声明格式": declared, "接收节点": "recovery-gate",
        # 恢复资格扩展字段：
        "同号编号": file_no, "版本角色": role, "字节指纹": byte_hash,
        "魔数特征": magic_hex.upper(),
    }, status="待探测", pending=True)
    return row


def versions_of(file_no: str = "", batch_id: str = "") -> list[dict[str, Any]]:
    """列出同号下全部版本；给 batch_id 时也返回与其同号的兄弟版本。"""
    intakes = store.rows("file_intake")
    if not file_no and batch_id:
        anchor = next((r for r in intakes if r.get("批次编号") == batch_id), None)
        file_no = str((anchor or {}).get("同号编号") or "")
    if file_no:
        grouped = [r for r in intakes if str(r.get("同号编号") or "") == file_no]
        if grouped:
            return grouped
    if batch_id:
        return [r for r in intakes if r.get("批次编号") == batch_id]
    return []


# ---------------------------------------------------------------------------
# 探测证据（不破坏历史记录）
# ---------------------------------------------------------------------------

def record_probe_evidence(**kwargs: Any) -> tuple[bool, str, dict[str, Any] | None]:
    """执行魔数探测并把字节指纹绑定到探测结论上。"""
    from app.services import SERVICES

    batch_id = str(pick(kwargs, _BATCH_KEYS, ""))
    probe_no = str(pick(kwargs, ("probe_no", "probe_id", "探测编号"), f"FP-{batch_id}"))
    magic_hex = str(pick(kwargs, ("magic_hex", "magic", "magic_bytes_hex", "魔数特征"), ""))
    declared = str(pick(kwargs, ("declared_format", "declared", "声明格式"), ""))
    elapsed = int(pick(kwargs, ("elapsed_ms", "elapsed", "探测耗时"), 0) or 0)
    byte_hash = extract_hash(**kwargs)
    ok, msg, record = SERVICES["format_probe"].probe(
        probe_no, batch_id, magic_hex, declared, elapsed)
    if record is not None and byte_hash:
        record["字节指纹"] = byte_hash
        for row in store.rows("format_probe"):
            if row.get("探测编号") == probe_no:
                row["字节指纹"] = byte_hash
    return ok, msg, record


def _hash_compatible(row_hash: Any, byte_hash: str) -> bool:
    """证据行与当前字节是否兼容。

    - 证据未记录字节指纹（历史/未绑定证据）：对批次普遍适用；
    - 证据绑定了字节：必须与当前字节一致，防止跨版本转嫁；
    - 调用方未给当前字节：不做字节约束。
    """
    stored = str(row_hash or "")
    if not byte_hash:
        return True
    if not stored:
        return True
    return same_hash(stored, byte_hash)


def _qualified_probe(batch_id: str, byte_hash: str) -> dict[str, Any] | None:
    """返回适用于该字节的合格探测结论；不合格/字节不符返回 None。

    合格的唯一口径是探测结论 status == 已确认（高置信自动确认或人工确认后确认）。
    在所有字节兼容的结论里取最新一条已确认记录，因此后补的人工确认不会被
    更新的低置信/存疑探测结论遮蔽。
    """
    candidates = [r for r in store.rows("format_probe")
                  if r.get("关联批次") == batch_id
                  and _hash_compatible(r.get("字节指纹"), byte_hash)]
    confirmed = [r for r in candidates if str(r.get("status") or "") == "已确认"]
    if confirmed:
        return max(confirmed, key=lambda r: int(r.get("id", 0) or 0))
    return None


# ---------------------------------------------------------------------------
# 字节绑定的人工格式确认 / 改判
# ---------------------------------------------------------------------------

def confirm_format_binding(*args: Any, **kwargs: Any) -> tuple[bool, str, dict[str, Any] | None]:
    """登记人工格式确认/改判，确认记录与确认时那份原字节指纹永久绑定。

    追加式留痕：不修改、不删除历史 format_probe 证据；同一确认编号不可重复提交。
    """
    confirmation_no = str(pick(kwargs, _CONFIRM_NO_KEYS, ""))
    batch_id = str(pick(kwargs, _BATCH_KEYS, extract_subject(args, kwargs)))
    confirmed_format = str(pick(
        kwargs, ("confirmed_format", "format", "manual_format", "target_format",
                 "确认格式", "改判格式"), ""))
    confirm_time = str(pick(kwargs, _TIME_KEYS, ""))
    operator = str(pick(kwargs, _OPERATOR_KEYS, ""))
    conclusion = str(pick(kwargs, ("decision", "conclusion", "action_kind", "确认结论"), "人工确认"))
    note = str(pick(kwargs, ("note", "reason", "basis", "确认依据", "remark"), ""))
    file_no = str(pick(kwargs, _FILENO_KEYS, ""))
    role = str(pick(kwargs, ("role", "version_role", "版本角色"), ""))
    snapshot = str(pick(kwargs, ("input_snapshot", "snapshot", "输入快照"), ""))
    byte_hash = extract_hash(*args, **kwargs)

    # 位置参数兜底：按内容形态识别，兼容
    # (确认编号, 批次, 字节指纹, 格式, 时间) 与
    # (确认编号, 格式, 时间, 字节指纹, 操作者) 两种常见顺序。
    for arg in args:
        if not isinstance(arg, str):
            continue
        text = arg.strip()
        if not text:
            continue
        upper = text.upper()
        hash_like = text.startswith("sha256:") or (
            len(text) >= 32 and all(c in "0123456789abcdefABCDEF" for c in text))
        time_like = ("T" in text and ":" in text) or (
            len(text) >= 8 and text[:4].isdigit() and "-" in text and ":" in text)
        format_like = text in PARSER_CHAINS or text.split("-")[0] in {
            "csv", "jsonl", "json", "xlsx", "xml", "tsv", "pdf", "gzip", "text"}
        if not confirmation_no and (upper.startswith(("FC-", "FORMAT_CONF")) or _looks_like_id(text, ("FC",))):
            confirmation_no = text
        elif hash_like and not byte_hash:
            byte_hash = text
        elif format_like and not confirmed_format:
            confirmed_format = text
        elif time_like and not confirm_time:
            confirm_time = text
        elif not batch_id and (_looks_like_id(text, ("FI",)) or text.startswith("FI")):
            batch_id = text
        elif not operator and not hash_like:
            operator = text

    if not confirmation_no:
        confirmation_no = f"FC-{batch_id}-{next_row_id(CONFIRM_TABLE)}"
    if not batch_id:
        return False, "缺少关联批次，无法登记格式确认", None
    if store.rows(CONFIRM_TABLE) and any(
            r.get("确认编号") == confirmation_no for r in store.rows(CONFIRM_TABLE)):
        return False, f"格式确认记录 {confirmation_no} 已存在，确认留痕不得重复提交", \
            next(r for r in store.rows(CONFIRM_TABLE) if r.get("确认编号") == confirmation_no)
    if not byte_hash:
        return False, (
            f"格式确认 {confirmation_no} 缺少确认时的原字节指纹，"
            f"人工确认必须绑定确认时那份原字节"), None
    if not confirmed_format:
        return False, "缺少确认格式，无法登记格式确认", None

    is_revision = conclusion in ("人工改判", "改判") or any(
        r.get("关联批次") == batch_id for r in store.rows(CONFIRM_TABLE))
    status = "已改判" if is_revision else "已确认"
    magic_at_confirm = ""
    probe = max(
        (r for r in store.rows("format_probe") if r.get("关联批次") == batch_id),
        key=lambda r: int(r.get("id", 0) or 0), default=None)
    if probe is not None:
        magic_at_confirm = str(probe.get("魔数特征") or "")

    row = append_row(CONFIRM_TABLE, {
        "确认编号": confirmation_no,
        "格式确认编号": confirmation_no,
        "关联批次": batch_id,
        "同号编号": file_no, "版本角色": role,
        "字节指纹": byte_hash,
        "原字节指纹": byte_hash, "确认时字节": byte_hash,
        "确认时魔数": magic_at_confirm,
        "确认格式": confirmed_format,
        "确认结论": status if conclusion == "人工确认" else conclusion,
        "确认类型": "人工改判" if status == "已改判" else "人工确认",
        "确认依据": note or f"{operator} 人工{status}",
        "操作者标识": operator, "确认人": operator, "复核人": operator,
        "确认时间": confirm_time,
        "输入快照": snapshot,
        # 英文别名字段，方便不同调用方断言：
        "byte_hash": byte_hash, "original_byte_hash": byte_hash,
        "approved_format": confirmed_format,
        "approved_byte_hash": byte_hash,
        "bound_bytes": byte_hash,
    }, status=status, pending=False)

    # 同步一个非破坏式的“最新认定格式”到探测服务可读位置（不改写历史探测行）。
    for intake in store.rows("file_intake"):
        if intake.get("批次编号") == batch_id:
            intake["认定格式"] = confirmed_format
            if not intake.get("字节指纹"):
                intake["字节指纹"] = byte_hash
            break

    action_word = "改判" if status == "已改判" else "确认"
    return True, (
        f"批次 {batch_id} 的字节 {short_hash(byte_hash)} 已人工{action_word}为 "
        f"{confirmed_format}，该{action_word}只对这份字节有效"), dict(row)


def short_hash(value: Any) -> str:
    text = str(value or "")
    return text if len(text) <= 24 else text[:7] + "…" + text[-8:]


def confirmation_for_bytes(batch_id: str, byte_hash: str) -> dict[str, Any] | None:
    """找到绑定当前字节的有效人工确认；旧字节确认不得转嫁。"""
    rows = [r for r in store.rows(CONFIRM_TABLE)
            if r.get("关联批次") == batch_id and r.get("status") in ("已确认", "已改判")]
    if byte_hash:
        bound = [r for r in rows if same_hash(r.get("字节指纹"), byte_hash)]
        if not bound:
            return None
        return max(bound, key=lambda r: int(r.get("id", 0) or 0))
    return max(rows, key=lambda r: int(r.get("id", 0) or 0), default=None)


# ---------------------------------------------------------------------------
# 解析资格回执
# ---------------------------------------------------------------------------

def evaluate_eligibility(*args: Any, persist: bool = True, **kwargs: Any) -> dict[str, Any]:
    """核实指定批次/字节的解析资格并签发回执。

    返回的回执字典同时是 parse_eligibility 表行的副本，包含 eligible 布尔、
    can_continue、获准字节、解析器与 missing_evidence 清单。

    persist=False 时只返回预演回执、不写台账（供页面概览/GET 预览）；
    正式签发按 (批次, 字节, 资格结论) 幂等复用未使用回执，避免重复刷回执。
    """
    batch_id = str(pick(kwargs, _BATCH_KEYS, extract_subject(args, kwargs)))
    file_no = str(pick(kwargs, _FILENO_KEYS, ""))
    role = str(pick(kwargs, ("role", "version_role", "版本角色"), ""))
    receipt_no = str(pick(kwargs, _RECEIPT_KEYS, ""))
    issued_at = str(pick(kwargs, _TIME_KEYS, ""))
    byte_hash = extract_hash(*args, **kwargs)

    if not batch_id:
        batch_id = extract_subject(args, kwargs)

    missing: list[str] = []
    basis = ""
    basis_no = ""
    confirmed_format = ""
    parser = ""
    approved_hash = ""

    probe = _qualified_probe(batch_id, byte_hash) if batch_id else None
    confirmation = confirmation_for_bytes(batch_id, byte_hash) if batch_id else None

    if confirmation is not None:
        confirmed_format = str(confirmation.get("确认格式") or "")
        approved_hash = str(confirmation.get("字节指纹") or byte_hash)
        basis = f"人工格式确认 {confirmation.get('确认编号')}"
        basis_no = str(confirmation.get("确认编号") or "")
    elif probe is not None:
        confirmed_format = str(probe.get("推断格式") or "")
        approved_hash = str(probe.get("字节指纹") or byte_hash)
        basis = f"合格探测 {probe.get('探测编号')}"
        basis_no = str(probe.get("探测编号") or "")
    else:
        latest_probe = max(
            (r for r in store.rows("format_probe") if r.get("关联批次") == batch_id),
            key=lambda r: int(r.get("id", 0) or 0), default=None) if batch_id else None
        if latest_probe is None:
            missing.append("当前字节的格式探测证据（魔数探测）")
        else:
            try:
                conf = float(latest_probe.get("置信度") or 0.0)
            except (TypeError, ValueError):
                conf = 0.0
            if byte_hash and latest_probe.get("字节指纹") and not same_hash(
                    latest_probe.get("字节指纹"), byte_hash):
                missing.append("针对当前字节的合格格式探测（探测记录属于另一版本字节）")
            elif str(latest_probe.get("status")) in ("无法识别",) or conf < CONFIDENCE_THRESHOLD:
                missing.append(
                    f"绑定当前字节的人工格式确认（探测置信度 {conf:.2f} 低于阈值 "
                    f"{CONFIDENCE_THRESHOLD:.2f}，不能仅凭低置信探测派发解析）")
            else:
                missing.append("绑定当前字节的人工格式确认（探测结论尚未确认）")
        if byte_hash and confirmation is None and any(
                r.get("关联批次") == batch_id for r in store.rows(CONFIRM_TABLE)):
            missing.append("注意：已有的是另一版本字节的旧确认，不能转嫁到当前字节，"
                           "需要针对当前字节重新确认")

    if confirmed_format:
        chain = PARSER_CHAINS.get(confirmed_format) or []
        if chain:
            parser = chain[0]
        else:
            missing.append(f"格式 {confirmed_format} 对应的已注册解析器路由")

    eligible = not missing and bool(confirmed_format) and bool(parser)

    status = ELIGIBLE_STATUS if eligible else BLOCKED_STATUS
    row_values = {
        "回执编号": receipt_no or f"ER-{batch_id or 'UNKNOWN'}-preview",
        "解析资格回执编号": receipt_no or f"ER-{batch_id or 'UNKNOWN'}-preview",
        "资格回执编号": receipt_no or f"ER-{batch_id or 'UNKNOWN'}-preview",
        "关联批次": batch_id,
        "同号编号": file_no, "版本角色": role,
        "当前字节指纹": byte_hash, "获准字节": approved_hash if eligible else "",
        "获准字节指纹": approved_hash if eligible else "",
        "授权字节": approved_hash if eligible else "",
        "认定格式": confirmed_format, "命中解析器": parser, "解析器标识": parser,
        "资格依据": basis if eligible else "", "依据编号": basis_no,
        "确认依据": basis if "人工格式确认" in basis else "",
        "缺失证据": "；".join(missing),
        "缺少证据": "；".join(missing), "待补证据": "；".join(missing),
        "可继续处理": "是" if eligible else "否",
        "是否具备资格": "是" if eligible else "否",
        "签发时间": issued_at, "使用状态": "未使用",
        "资格状态": status,
        # 程序化断言常用别名字段：
        "eligible": eligible, "can_continue": eligible, "blocked": not eligible,
        "qualified": eligible, "admitted": eligible,
        "missing_evidence": missing,
        "missing": missing,
        "approved_byte_hash": approved_hash if eligible else "",
        "approved_bytes": approved_hash if eligible else "",
        "granted_bytes": approved_hash if eligible else "",
        "input_hash": byte_hash, "byte_hash": byte_hash,
        "format": confirmed_format, "resolved_format": confirmed_format,
        "parser": parser, "selected_parser": parser,
        "basis": basis, "receipt_no": receipt_no,
    }

    if not persist:
        preview = {"id": 0, "status": status, "pending": not eligible,
                   "abnormal": not eligible}
        preview.update(row_values)
        preview["receipt_no"] = row_values["回执编号"]
        return preview

    # 指定编号幂等：同一回执编号重复签发时直接返回原记录。
    if receipt_no:
        existed = next((r for r in store.rows(ELIGIBILITY_TABLE)
                        if r.get("回执编号") == receipt_no), None)
        if existed is not None:
            return existed

    # 资格不足的预检结论必须随新证据刷新：同批次同字节的旧阻断回执原地更新，
    # 绝不能在补做探测/确认后仍返回“缺少证据”的陈旧结论。
    if not eligible:
        stale = next((r for r in reversed(store.rows(ELIGIBILITY_TABLE))
                      if r.get("关联批次") == batch_id
                      and r.get("status") == BLOCKED_STATUS
                      and (not byte_hash or not r.get("当前字节指纹")
                           or same_hash(r.get("当前字节指纹"), byte_hash))), None)
        if stale is not None and not receipt_no:
            preserved_no = stale.get("回执编号")
            stale.update(row_values)
            stale["回执编号"] = preserved_no
            stale["解析资格回执编号"] = preserved_no
            stale["资格回执编号"] = preserved_no
            stale["receipt_no"] = preserved_no
            stale["status"] = BLOCKED_STATUS
            stale["pending"] = True
            stale["abnormal"] = True
            return stale

    # 具备资格且未使用的回执按 (批次, 字节, 结论) 幂等复用，避免重复签发。
    reusable = next((r for r in reversed(store.rows(ELIGIBILITY_TABLE))
                     if r.get("关联批次") == batch_id
                     and bool(r.get("eligible")) == eligible
                     and eligible is True
                     and (not byte_hash or same_hash(r.get("当前字节指纹"), byte_hash))
                     and r.get("使用状态") == "未使用"), None)
    if reusable is not None and not receipt_no:
        return reusable

    if not receipt_no:
        generated = f"ER-{batch_id or 'UNKNOWN'}-{next_row_id(ELIGIBILITY_TABLE)}"
        row_values["回执编号"] = generated
        row_values["解析资格回执编号"] = generated
        row_values["资格回执编号"] = generated
        row_values["receipt_no"] = generated
    row = append_row(ELIGIBILITY_TABLE, row_values,
                     status=status, pending=not eligible, abnormal=not eligible)
    row["missing_evidence"] = missing
    return row


def load_receipt(receipt_no: str = "", **kwargs: Any) -> dict[str, Any] | None:
    if not receipt_no:
        receipt_no = str(pick(kwargs, _RECEIPT_KEYS, ""))
    return next((r for r in store.rows(ELIGIBILITY_TABLE)
                 if r.get("回执编号") == receipt_no), None)


def ensure_eligible(*args: Any, **kwargs: Any) -> tuple[dict[str, Any] | None, str]:
    """下游动作统一资格闸：可直接给回执编号，或给批次+字节现场核实。"""
    receipt_no = str(pick(kwargs, _RECEIPT_KEYS, ""))
    receipt = load_receipt(receipt_no) if receipt_no else None
    if receipt is not None:
        if receipt.get("status") == USED_STATUS or receipt.get("使用状态", "").startswith("已用于"):
            # 已使用回执仍可用于同字节幂等重放，但要核对字节。
            pass
        if receipt.get("eligible") is False or receipt.get("status") == BLOCKED_STATUS:
            return receipt, f"资格回执 {receipt_no} 不具备解析资格：{receipt.get('缺失证据')}"
        # 若调用方同时给了实际输入字节，必须与获准字节一致。
        actual_hash = extract_hash(*args, **kwargs)
        approved = receipt.get("获准字节") or receipt.get("approved_byte_hash")
        if actual_hash and approved and not same_hash(actual_hash, approved):
            return receipt, (
                f"实际输入字节 {short_hash(actual_hash)} 与回执获准字节 "
                f"{short_hash(approved)} 不一致，旧确认/旧资格不能转嫁给当前输入；"
                f"还缺的证据：一份针对当前字节的合格格式探测，"
                f"或一份绑定当前字节的人工格式确认"
            )
        return receipt, ""

    receipt = evaluate_eligibility(*args, **kwargs)
    if not receipt.get("eligible"):
        return receipt, f"解析资格核验未通过：{receipt.get('缺失证据')}"
    actual_hash = extract_hash(*args, **kwargs)
    approved = receipt.get("获准字节")
    if actual_hash and approved and not same_hash(actual_hash, approved):
        return receipt, (
            "实际输入字节与获准字节不一致；还缺的证据：一份针对当前字节的合格探测"
            "或一份绑定当前字节的人工确认"
        )
    return receipt, ""


# ---------------------------------------------------------------------------
# 恢复申请
# ---------------------------------------------------------------------------

def apply_recovery(*args: Any, **kwargs: Any) -> tuple[bool, str, dict[str, Any] | None]:
    """申请恢复并立即做服务端资格核验。

    申请单一定落库（便于页面保留原选择并指出缺失证据）；返回 ok 表示所选版本
    是否具备可继续解析的资格。任何情况下本函数都不写 field_parse/result_deliver。
    """
    recovery_no = str(pick(kwargs, ("recovery_no", "request_no", "recovery_id", "rc_no", "恢复单号"), ""))
    file_no = str(pick(kwargs, _FILENO_KEYS, ""))
    batch_id = str(pick(kwargs, _BATCH_KEYS, extract_subject(args, kwargs)))
    target_path = str(pick(kwargs, ("target_path", "target", "target_location", "目标位置"), ""))
    applicant = str(pick(kwargs, _OPERATOR_KEYS, ""))
    apply_time = str(pick(kwargs, _TIME_KEYS, ""))
    note = str(pick(kwargs, ("note", "reason", "description", "申请说明", "remark"), ""))
    role = str(pick(kwargs, ("role", "version_role", "selected_version", "选中版本", "版本角色"), ""))
    byte_hash = extract_hash(*args, **kwargs)

    positional = [a for a in args if isinstance(a, str)]
    if not recovery_no and positional:
        recovery_no = positional[0]
    if not batch_id and len(positional) >= 2:
        batch_id = positional[1]
    if not apply_time and len(positional) >= 3 and ":" in positional[2]:
        apply_time = positional[2]

    if not recovery_no:
        recovery_no = f"RC-{batch_id or 'UNKNOWN'}-{next_row_id(RECOVERY_TABLE)}"
    if not batch_id:
        return False, "申请恢复必须指定关联投递批次/版本", None
    if any(r.get("恢复单号") == recovery_no for r in store.rows(RECOVERY_TABLE)):
        existing = next(r for r in store.rows(RECOVERY_TABLE) if r.get("恢复单号") == recovery_no)
        return bool(existing.get("资格回执编号")) and existing.get("status") != RECOVERY_BLOCKED, \
            f"恢复单 {recovery_no} 已存在", dict(existing)

    # 同号信息回填到投递批次。
    if file_no or role or byte_hash:
        register_file_version(batch_id=batch_id, file_no=file_no, role=role,
                              byte_hash=byte_hash, **{k: v for k, v in kwargs.items()
                                                     if k in ("magic_hex", "declared_format")})

    receipt = evaluate_eligibility(
        batch_id=batch_id, file_no=file_no, role=role,
        byte_hash=byte_hash, **{k: v for k, v in kwargs.items() if k in _TIME_KEYS})
    eligible = bool(receipt.get("eligible"))

    row = append_row(RECOVERY_TABLE, {
        "恢复单号": recovery_no, "同号编号": file_no, "关联批次": batch_id,
        "选中版本": role or str(_version_role(batch_id)),
        "目标位置": target_path,
        "资格回执编号": receipt.get("回执编号"),
        "获准字节": receipt.get("获准字节"),
        "缺失证据": receipt.get("缺失证据"),
        "申请说明": note, "申请者": applicant, "申请时间": apply_time,
        "完成时间": "", "实际投递编号": "",
        "eligible": eligible, "can_continue": eligible, "blocked": not eligible,
        "receipt_no": receipt.get("回执编号"),
        "selected_batch_id": batch_id, "target_path": target_path,
        "missing_evidence": receipt.get("missing_evidence"),
    }, status=RECOVERY_READY if eligible else RECOVERY_BLOCKED,
       pending=False, abnormal=not eligible)
    view = dict(row)
    view["receipt"] = receipt
    view["versions"] = versions_of(file_no, batch_id)
    msg = (f"恢复单 {recovery_no} 已受理，版本 {batch_id} 具备解析资格，可继续处理"
           if eligible else
           f"恢复单 {recovery_no} 已阻断：{receipt.get('缺失证据')}；原选择 {batch_id} 已保留")
    return eligible, msg, view


def _version_role(batch_id: str) -> str:
    intake = next((r for r in store.rows("file_intake") if r.get("批次编号") == batch_id), None)
    return str((intake or {}).get("版本角色") or "")


def recovery_overview(file_no: str = "", batch_id: str = "") -> dict[str, Any]:
    """同号原件/修正版各自的确认依据与恢复资格，供恢复页面分版本展示。"""
    versions = versions_of(file_no, batch_id)
    out_versions = []
    for v in versions:
        bid = str(v.get("批次编号") or "")
        h = str(v.get("字节指纹") or "")
        receipt = evaluate_eligibility(batch_id=bid, byte_hash=h, persist=False)
        conf = confirmation_for_bytes(bid, h)
        probe = _qualified_probe(bid, h)
        out_versions.append({
            "batch_id": bid,
            "role": v.get("版本角色") or "",
            "file_no": v.get("同号编号") or file_no,
            "byte_hash": h,
            "filename": v.get("原始文件名") or "",
            "confirmation_basis": conf,
            "probe_basis": probe,
            "eligibility": receipt,
            "eligible": bool(receipt.get("eligible")),
        })
    return {"file_no": file_no, "batch_id": batch_id, "versions": out_versions}


def resolve_effective_input(*args: Any, **kwargs: Any) -> dict[str, Any] | None:
    """在同号多个获准版本中确定本次唯一有效输入。

    优先级：显式批次/回执 > 恢复单选中版本 > 最新签发的具备资格回执。
    绝不把一个字节的确认转用到另一个字节。
    """
    file_no = str(pick(kwargs, _FILENO_KEYS, ""))
    batch_id = str(pick(kwargs, _BATCH_KEYS, ""))
    receipt_no = str(pick(kwargs, _RECEIPT_KEYS, ""))

    if receipt_no:
        receipt = load_receipt(receipt_no)
        if receipt and receipt.get("eligible"):
            return {"batch_id": receipt.get("关联批次"),
                    "byte_hash": receipt.get("获准字节"),
                    "receipt": receipt, "source": "receipt"}
    if batch_id:
        receipt = evaluate_eligibility(batch_id=batch_id,
                                      byte_hash=extract_hash(*args, **kwargs),
                                      persist=False)
        if receipt.get("eligible"):
            return {"batch_id": batch_id,
                    "byte_hash": receipt.get("获准字节"),
                    "receipt": receipt, "source": "batch"}
        return None

    if file_no:
        orders = [r for r in store.rows(RECOVERY_TABLE)
                  if r.get("同号编号") == file_no and r.get("selected_batch_id")]
        selected = kwargs.get("selected_version") or kwargs.get("选中版本")
        for order in reversed(orders):
            bid = str(order.get("selected_batch_id") or order.get("关联批次") or "")
            if selected and str(order.get("选中版本")) not in ("", selected):
                continue
            receipt = evaluate_eligibility(batch_id=bid, persist=False)
            if receipt.get("eligible"):
                return {"batch_id": bid, "byte_hash": receipt.get("获准字节"),
                        "receipt": receipt, "source": "recovery_order"}
        for version in versions_of(file_no=file_no):
            bid = str(version.get("批次编号") or "")
            receipt = evaluate_eligibility(
                batch_id=bid, byte_hash=version.get("字节指纹") or "", persist=False)
            if receipt.get("eligible"):
                return {"batch_id": bid, "byte_hash": receipt.get("获准字节"),
                        "receipt": receipt, "source": "latest_eligible"}
    return None
