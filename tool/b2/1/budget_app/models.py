"""데이터 구조와 값 검증"""
from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from datetime import date

TYPES = ("income", "expense")


class AppError(Exception):
    """사용자에게 보여줄 오류: 원인 + 해결 힌트"""

    def __init__(self, message: str, hint: str) -> None:
        super().__init__(message)
        self.hint = hint


def check_date(value: str) -> str:
    try:
        # 문자열 → 날짜 → 문자열로 되돌린 값이 입력과 같을 때만 허용
        # 3.11+ fromisoformat은 '20261201', '2026-W01-1'도 받아서 형식 검사로는 부족함
        if date.fromisoformat(value).isoformat() == value:
            return value
    except ValueError:
        pass
    raise AppError(f"잘못된 날짜: {value!r}", "YYYY-MM-DD 형식으로 입력하세요 (예: 2026-12-01)")


def check_month(value: str) -> str:
    try:
        check_date(value + "-01")
    except AppError:
        raise AppError(f"잘못된 월: {value!r}", "YYYY-MM 형식으로 입력하세요 (예: 2026-12)") from None
    return value


def check_type(value: str) -> str:
    if value not in TYPES:
        raise AppError(f"잘못된 타입: {value!r}", "income 또는 expense 중 하나를 입력하세요")
    return value


def check_amount(value: str | int) -> int:
    try:
        amount = int(value)
    except (TypeError, ValueError):
        raise AppError(f"잘못된 금액: {value!r}", "양의 정수를 입력하세요 (예: 12000)")
    if amount <= 0:
        raise AppError(f"금액은 0보다 커야 합니다: {amount}", "양의 정수를 입력하세요")
    return amount


def parse_tags(value: str) -> list[str]:
    return [t.strip() for t in value.split(",") if t.strip()]


@dataclass
class Transaction:
    date: str
    type: str
    category: str
    amount: int
    memo: str = ""
    tags: list[str] = field(default_factory=list)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    def __post_init__(self) -> None:
        check_date(self.date)
        check_type(self.type)
        self.amount = check_amount(self.amount)

    def to_dict(self) -> dict:
        return asdict(self)
