"""资格回执服务的同义模块名，复用 ParseEligibilityService，产出解析资格回执数据集。"""
from __future__ import annotations

from app.services.parse_eligibility import ParseEligibilityService


class EligibilityReceiptService(ParseEligibilityService):
    MODULE = "parse_eligibility"
