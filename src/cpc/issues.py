"""校验报错的统一形状。每条规则有稳定的代码，文档锚点为 docs/errors.md#<代码>。"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Issue:
    code: str
    path: str
    record_id: str
    field: str
    actual: str
    expected: str
    fix: str

    def format(self) -> str:
        return (
            f"{self.path}: [{self.code}] 记录 {self.record_id or '?'} 字段 {self.field or '-'}："
            f"实际 {self.actual}；应为 {self.expected}。修改：{self.fix}（docs/errors.md#{self.code.lower()}）"
        )
