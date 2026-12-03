"""비즈니스 로직: 거래/카테고리/예산"""
from __future__ import annotations

import csv
import heapq
from collections import Counter
from collections.abc import Iterator
from itertools import chain
from pathlib import Path

from .models import AppError, Transaction, check_amount, check_date, check_month, check_type, parse_tags
from .storage import JsonlFile

DEFAULT_CATEGORIES = ["food", "transport", "rent", "salary", "etc"]
CSV_COLUMNS = ["date", "type", "category", "amount", "memo", "tags"]
FORMULA_START = ("=", "+", "-", "@", "'")  # 엑셀 수식 시작 문자 + 이스케이프 문자


def _csv_escape(value: object) -> object:
    """'=1+1' → "'=1+1": 엑셀에서 수식 대신 글자로 보이게 함"""
    return "'" + value if isinstance(value, str) and value.startswith(FORMULA_START) else value


def _csv_unescape(value: str) -> str:
    return value[1:] if value[:1] == "'" and value[1:2] in FORMULA_START else value


def _newest(t: Transaction) -> tuple[str, str]:
    return (t.date, t.id)


class BudgetService:
    def __init__(self, data_dir: Path) -> None:
        self.tx = JsonlFile(data_dir / "transactions.jsonl")
        self.cats = JsonlFile(data_dir / "categories.jsonl")
        self.budgets = JsonlFile(data_dir / "budgets.jsonl")
        if not self.categories():
            self.cats.append({"name": c} for c in DEFAULT_CATEGORIES)

    def transactions(self) -> Iterator[Transaction]:
        return (Transaction(**row) for row in self.tx)

    def check_category(self, name: str) -> str:
        if name not in self.categories():
            raise AppError(f"등록되지 않은 카테고리: {name!r}",
                           f"사용 가능: {', '.join(self.categories())} / 새로 만들려면 `category add {name}`")
        return name

    def add(self, t: Transaction) -> Transaction:
        self.check_category(t.category)
        self.tx.append([t.to_dict()])
        return t

    def latest(self, limit: int) -> list[Transaction]:
        # 상위 limit개만 힙에 유지 → 메모리 O(limit)
        return heapq.nlargest(limit, self.transactions(), key=_newest)

    def search(self, date_from: str | None = None, date_to: str | None = None,
               category: str | None = None, type_: str | None = None,
               q: str | None = None, tag: str | None = None) -> list[Transaction]:
        for value, check in ((date_from, check_date), (date_to, check_date), (type_, check_type)):
            if value:
                check(value)

        def match(t: Transaction) -> bool:
            return ((not date_from or t.date >= date_from) and (not date_to or t.date <= date_to)
                    and (not category or t.category == category) and (not type_ or t.type == type_)
                    and (not q or q.lower() in t.memo.lower()) and (not tag or tag in t.tags))
        return sorted(filter(match, self.transactions()), key=_newest, reverse=True)

    def update(self, tid: str, changes: dict) -> Transaction:
        if changes.get("category"):
            self.check_category(changes["category"])
        return self._rewrite_one(tid, lambda t: Transaction(**t.to_dict() | changes))

    def delete(self, tid: str) -> Transaction:
        return self._rewrite_one(tid, lambda t: None)

    def _rewrite_one(self, tid: str, change) -> Transaction:
        """id가 tid인 거래를 change(t) 결과로 교체(None이면 삭제)하며 파일 재작성"""
        found: list[Transaction] = []

        def rows() -> Iterator[dict]:
            for t in self.transactions():
                if t.id == tid:
                    found.append(t)
                    t = change(t)
                    if t is None:
                        continue
                    found[0] = t
                yield t.to_dict()
            if not found:  # 예외로 끝나면 rewrite가 임시 파일을 버려 원본이 유지됨
                raise AppError(f"없는 데이터입니다: id={tid}", "`list` 또는 `search`로 id를 확인하세요")

        self.tx.rewrite(rows())
        return found[0]

    def categories(self) -> list[str]:
        return [row["name"] for row in self.cats]

    def add_category(self, name: str) -> None:
        name = name.strip()
        if not name:
            raise AppError("카테고리 이름이 비어 있습니다", "예: category add hobby")
        if name in self.categories():
            raise AppError(f"이미 있는 카테고리: {name!r}", "`category list`로 확인하세요")
        self.cats.append([{"name": name}])

    def remove_category(self, name: str) -> None:
        self.check_category(name)
        used = sum(1 for t in self.transactions() if t.category == name)
        if used:
            raise AppError(f"{name!r}는 거래 {used}건에서 사용 중이라 삭제할 수 없습니다",
                           f"`search --category {name}`로 찾아 `update --id ... --category 다른값`으로 바꾼 뒤 다시 시도하세요")
        # shortcut: 사용 여부 검사는 잠금 밖, 여러 사용자가 동시에 쓰게 되면 검사까지 잠금 안으로
        self.cats.rewrite(row for row in self.cats if row["name"] != name)

    def set_budget(self, month: str, amount: int) -> None:
        check_month(month)
        amount = check_amount(amount)
        # 제너레이터로 넘겨 읽기까지 잠금 안에서 일어나게 함
        others = (b for b in self.budgets if b["month"] != month)
        self.budgets.rewrite(chain(others, [{"month": month, "amount": amount}]))

    def get_budget(self, month: str) -> int | None:
        check_month(month)
        return next((b["amount"] for b in self.budgets if b["month"] == month), None)

    def summary(self, month: str, top: int) -> dict | None:
        check_month(month)
        income = expense = 0
        by_cat: Counter[str] = Counter()
        for t in self.transactions():
            if not t.date.startswith(month + "-"):
                continue
            if t.type == "income":
                income += t.amount
            else:
                expense += t.amount
                by_cat[t.category] += t.amount
        if not (income or expense):  # 금액은 양수라 둘 다 0이면 거래 없음
            return None
        return {"income": income, "expense": expense, "balance": income - expense,
                "top": by_cat.most_common(top), "budget": self.get_budget(month)}

    def import_csv(self, path: Path) -> int:
        with path.open(encoding="utf-8-sig", newline="") as f:  # utf-8-sig: 엑셀 CSV의 BOM 제거
            reader = csv.DictReader(f)
            missing = set(CSV_COLUMNS[:4]) - set(reader.fieldnames or [])
            if missing:
                raise AppError(f"CSV 필수 컬럼 누락: {', '.join(sorted(missing))}",
                               f"헤더는 {','.join(CSV_COLUMNS)} 이어야 합니다")
            # 전부 검증한 뒤 한 번에 추가해 일부만 들어가는 일을 막음
            # shortcut: 가져올 행을 메모리에 모음, 수백만 행 CSV를 다루게 되면 임시 파일 경유로
            new: list[Transaction] = []
            for lineno, row in enumerate(reader, 2):
                try:
                    row = {c: _csv_unescape(row.get(c) or "") for c in CSV_COLUMNS}
                    t = Transaction(**row | {"tags": parse_tags(row["tags"])})
                    self.check_category(t.category)
                except AppError as e:
                    raise AppError(f"{path} {lineno}행: {e}", e.hint + " (아무 행도 가져오지 않았습니다)")
                new.append(t)
        self.tx.append(t.to_dict() for t in new)
        return len(new)

    def export_csv(self, path: Path, rows: list[Transaction]) -> int:
        try:
            f = path.open("x", encoding="utf-8", newline="")
        except FileExistsError:
            raise AppError(f"이미 있는 파일입니다: {path}", "다른 --out 경로를 쓰거나 기존 파일을 직접 지우세요")
        with f:
            w = csv.DictWriter(f, fieldnames=CSV_COLUMNS, extrasaction="ignore")  # id는 CSV 스키마에 없음
            w.writeheader()
            for t in rows:
                w.writerow({k: _csv_escape(v) for k, v in (t.to_dict() | {"tags": ",".join(t.tags)}).items()})
        return len(rows)
