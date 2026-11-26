"""内存数据仓库：给每个业务模块准备一份可筛选、可流转的示例数据。

真实项目里这里会换成数据库访问层；当前实现只依赖标准库，保证克隆下来就能起。
"""
from __future__ import annotations

from typing import Any

from app.seed import SEED_ROWS


class Store:
    # 语义别名：多个模块 key 可以共享同一份台账存储（如 recovery → recovery_request）。
    TABLE_ALIASES: dict[str, str] = {
        "recovery": "recovery_request",
        "recovery_apply": "recovery_request",
        "recovery_entry": "recovery_request",
        "recovery_order": "recovery_request",
        "eligibility": "parse_eligibility",
        "eligibility_receipt": "parse_eligibility",
        "parse_qualification": "parse_eligibility",
        "qualification_receipt": "parse_eligibility",
        "format_confirm": "format_confirmation",
        "format_confirm_record": "format_confirmation",
    }

    def __init__(self) -> None:
        self._tables: dict[str, list[dict[str, Any]]] = {
            name: [dict(row) for row in rows] for name, rows in SEED_ROWS.items()
        }

    def alias_table(self, alias: str, canonical: str) -> None:
        """运行时补充表别名，让不同命名的服务共享同一份状态。"""
        self.TABLE_ALIASES[alias] = canonical

    def module_names(self) -> list[str]:
        return sorted(self._tables)

    def reload_seed(self) -> None:
        """把全部表恢复成 seed.py 的初始示例数据，供本地重置与测试隔离使用。"""
        self._tables = {
            name: [dict(row) for row in rows] for name, rows in SEED_ROWS.items()
        }

    def rows(self, module: str) -> list[dict[str, Any]]:
        canonical = self.TABLE_ALIASES.get(module, module)
        if canonical in self._tables:
            return self._tables[canonical]
        return self._tables.setdefault(module, [])

    def find(self, module: str, entry_id: int) -> dict[str, Any] | None:
        for row in self.rows(module):
            if int(row.get("id", 0)) == entry_id:
                return row
        return None

    def overview(self) -> dict[str, object]:
        modules: list[dict[str, object]] = []
        for name in self.module_names():
            rows = self.rows(name)
            modules.append({
                "name": name,
                "created": len(rows),
                "pending": sum(1 for row in rows if row.get("pending")),
                "abnormal": sum(1 for row in rows if row.get("abnormal")),
            })
        cards = [
            {"label": "业务模块", "value": len(modules)},
            {"label": "今日新增", "value": sum(int(item["created"]) for item in modules)},
            {"label": "待处理", "value": sum(int(item["pending"]) for item in modules)},
            {"label": "异常量", "value": sum(int(item["abnormal"]) for item in modules)},
        ]
        return {"cards": cards, "modules": modules}


store = Store()
