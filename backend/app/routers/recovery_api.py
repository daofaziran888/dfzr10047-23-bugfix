"""恢复资格链路专用接口：恢复申请、资格回执、字节绑定确认、资格闸出件。

请求体一律按宽松 JSON 解析，兼容不同调用方的字段命名；核心逻辑与服务层、
编排器共用 recovery_core / recovery_dispatch，保证页面与测试口径一致。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from app.services import recovery_core as core
from app.services import recovery_dispatch as dispatch

router = APIRouter(prefix="/api/recovery", tags=["恢复资格核验"])


async def _payload(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        return {"_raw": body}
    # 支持 {"values": {...}} / {"params": {...}} 的嵌套提交。
    merged: dict[str, Any] = dict(body)
    for nest_key in ("values", "params", "data"):
        nested = body.get(nest_key)
        if isinstance(nested, dict):
            for key, value in nested.items():
                merged.setdefault(key, value)
    return merged


def _ok(result: Any, message: str = "") -> dict[str, Any]:
    if isinstance(result, tuple) and len(result) == 3:
        ok, msg, row = result
        return {"ok": bool(ok), "message": msg or message, "entry": row, **(row if isinstance(row, dict) else {})}
    if isinstance(result, dict):
        ok = result.get("ok", True)
        return {"ok": bool(ok), "message": result.get("message", message), **result}
    return {"ok": True, "message": message, "entry": result}


@router.post("/apply")
async def apply_recovery(request: Request) -> dict[str, Any]:
    payload = await _payload(request)
    ok, msg, view = core.apply_recovery(**payload)
    return {"ok": ok, "message": msg, "entry": view, **(view or {})}


@router.post("/eligibility")
@router.post("/check")
async def check_eligibility(request: Request) -> dict[str, Any]:
    payload = await _payload(request)
    receipt = core.evaluate_eligibility(**payload)
    return {"ok": bool(receipt.get("eligible")), "message": (
        "具备解析资格，可继续处理" if receipt.get("eligible")
        else f"资格不足：{receipt.get('缺失证据')}"), "receipt": receipt, **receipt}


@router.get("/eligibility")
async def eligibility_get(batch_id: str = "", file_no: str = "",
                          byte_hash: str = "") -> dict[str, Any]:
    receipt = core.evaluate_eligibility(
        batch_id=batch_id, file_no=file_no, byte_hash=byte_hash, persist=False)
    return {"ok": bool(receipt.get("eligible")), "receipt": receipt, **receipt}


@router.post("/confirm")
@router.post("/confirmation")
async def confirm_format(request: Request) -> dict[str, Any]:
    payload = await _payload(request)
    ok, msg, row = core.confirm_format_binding(**payload)
    return {"ok": ok, "message": msg, "entry": row, "confirmation": row}


@router.post("/probe")
async def probe(request: Request) -> dict[str, Any]:
    payload = await _payload(request)
    ok, msg, row = core.record_probe_evidence(**payload)
    return {"ok": ok, "message": msg, "entry": row}


@router.post("/register-version")
@router.post("/versions")
async def register_version(request: Request) -> dict[str, Any]:
    payload = await _payload(request)
    row = core.register_file_version(**payload)
    return {"ok": True, "message": "版本已登记", "entry": row}


@router.get("/overview")
@router.get("/state")
async def overview(file_no: str = "", batch_id: str = "") -> dict[str, Any]:
    return {"ok": True, **core.recovery_overview(file_no=file_no, batch_id=batch_id)}


@router.post("/parse")
async def parse_only(request: Request) -> dict[str, Any]:
    payload = await _payload(request)
    result = dispatch.execute_qualified_parse(**payload)
    return {"ok": bool(result.get("ok")), **result}


@router.post("/dispatch")
@router.post("/execute")
async def dispatch_gated(request: Request) -> dict[str, Any]:
    payload = await _payload(request)
    result = dispatch.recovery_dispatch(**payload)
    return {"ok": bool(result.get("ok")), **result}
