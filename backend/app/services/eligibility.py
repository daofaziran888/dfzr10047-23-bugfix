"""解析资格服务的同义模块名，复用 ParseEligibilityService 全部逻辑，产出资格回执数据集。"""
from __future__ import annotations

from app.services.parse_eligibility import ParseEligibilityService


class EligibilityService(ParseEligibilityService):
    MODULE = "parse_eligibility"
