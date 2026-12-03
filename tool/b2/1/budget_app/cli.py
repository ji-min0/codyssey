"""CLI 계층: 인자 파싱, 대화형 입력, 출력"""
from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from .decorators import cli_command
from .models import AppError, Transaction, check_amount, check_date, check_month, check_type, parse_tags
from .service import BudgetService

T = TypeVar("T")


def ask(prompt: str, check: Callable[[str], T]) -> T:
    """검증을 통과할 때까지 재입력 요구"""
    while True:
        try:
            return check(input(prompt).strip())
        except AppError as e:
            print(f"  ✗ {e} — {e.hint}")


def show(rows: list[Transaction]) -> None:
    if not rows:
        print("결과 없음")
        return
    row = "{:12}  {:10}  {:7}  {:10}  {:>10}  {}"
    print(row.format("id", "date", "type", "category", "amount", "memo [tags]"))
    for t in rows:
        tags = f" [{', '.join(t.tags)}]" if t.tags else ""
        print(row.format(t.id, t.date, t.type, t.category, f"{t.amount:,}", t.memo + tags))


def cmd_add(svc: BudgetService, a: argparse.Namespace) -> None:
    print(f"카테고리: {', '.join(svc.categories())}")
    t = Transaction(
        date=ask("날짜(YYYY-MM-DD): ", check_date),
        type=ask("타입(income/expense): ", check_type),
        category=ask("카테고리: ", svc.check_category),
        amount=ask("금액: ", check_amount),
        memo=input("메모(선택): ").strip(),
        tags=parse_tags(input("태그(쉼표 구분, 선택): ")),
    )
    svc.add(t)
    print(f"저장했습니다. id={t.id}")


def cmd_list(svc: BudgetService, a: argparse.Namespace) -> None:
    if a.limit <= 0:
        raise AppError("--limit은 1 이상이어야 합니다", "예: list --limit 10")
    show(svc.latest(a.limit))


def cmd_search(svc: BudgetService, a: argparse.Namespace) -> None:
    show(svc.search(a.date_from, a.date_to, a.category, a.type, a.q, a.tag))


def cmd_summary(svc: BudgetService, a: argparse.Namespace) -> None:
    s = svc.summary(a.month, a.top)
    if s is None:
        print(f"{a.month}: 데이터 없음")
        return
    print(f"[{a.month} 요약]\n총수입 {s['income']:,}\n총지출 {s['expense']:,}\n잔액   {s['balance']:,}")
    print(f"지출 TOP {a.top}:")
    for i, (cat, amt) in enumerate(s["top"], 1):
        print(f"  {i}. {cat:10} {amt:>10,}")
    if s["budget"]:
        rate = s["expense"] / s["budget"] * 100
        print(f"예산 {s['budget']:,} / 사용률 {rate:.1f}%")
        if rate > 100:
            print(f"⚠ 경고: 예산을 {s['expense'] - s['budget']:,}원 초과했습니다!")


def cmd_budget(svc: BudgetService, a: argparse.Namespace) -> None:
    if a.action == "set":
        if a.amount is None:
            raise AppError("--amount가 필요합니다", "예: budget set --month 2026-12 --amount 500000")
        svc.set_budget(a.month, a.amount)
        print(f"{a.month} 예산을 {a.amount:,}원으로 저장했습니다.")
    else:
        b = svc.get_budget(a.month)
        print(f"{a.month} 예산: {b:,}원" if b else f"{a.month} 예산 미설정")


def cmd_category(svc: BudgetService, a: argparse.Namespace) -> None:
    if a.action == "list":
        print("\n".join(svc.categories()) or "카테고리 없음")
        return
    if not a.name:
        raise AppError("카테고리 이름이 필요합니다", f"예: category {a.action} hobby")
    if a.action == "add":
        svc.add_category(a.name)
        print(f"카테고리 {a.name!r}를 추가했습니다.")
    else:
        svc.remove_category(a.name)
        print(f"카테고리 {a.name!r}를 삭제했습니다.")


def cmd_update(svc: BudgetService, a: argparse.Namespace) -> None:
    fields = ("date", "type", "category", "amount", "memo", "tags")
    changes = {f: getattr(a, f) for f in fields if getattr(a, f) is not None}
    if "tags" in changes:
        changes["tags"] = parse_tags(changes["tags"])
    if not changes:
        raise AppError("수정할 항목이 없습니다", "예: update --id abcd1234 --amount 15000")
    t = svc.update(a.id, changes)
    print(f"수정했습니다. id={t.id}")
    show([t])


def cmd_delete(svc: BudgetService, a: argparse.Namespace) -> None:
    svc.delete(a.id)
    print(f"삭제했습니다. id={a.id}")


def cmd_import(svc: BudgetService, a: argparse.Namespace) -> None:
    print(f"{svc.import_csv(Path(a.src))}건을 가져왔습니다.")


def cmd_export(svc: BudgetService, a: argparse.Namespace) -> None:
    if a.month:
        start, end = f"{check_month(a.month)}-01", f"{a.month}-31"  # 문자열 비교라 -31이면 모든 월말 포함
    elif a.date_from and a.date_to:
        start, end = a.date_from, a.date_to
    else:
        raise AppError("기간 조건이 필요합니다", "--month YYYY-MM 또는 --from YYYY-MM-DD --to YYYY-MM-DD")
    n = svc.export_csv(Path(a.out), svc.search(start, end))
    print(f"{n}건을 {a.out}에 저장했습니다.")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m budget_app", description="콘솔 가계부")
    p.add_argument("--data-dir", default="./data", help="저장 폴더 (기본: ./data)")
    sub = p.add_subparsers(dest="command", required=True, metavar="<command>")

    def cmd(name: str, func: Callable, help: str) -> argparse.ArgumentParser:
        sp = sub.add_parser(name, help=help, description=help)
        sp.set_defaults(func=func)
        return sp

    cmd("add", cmd_add, "거래 추가 (대화형)")

    cmd("list", cmd_list, "최신순 거래 목록").add_argument("--limit", type=int, default=20, help="출력 개수 (기본 20)")

    sp = cmd("search", cmd_search, "조건 검색 (최신순)")
    sp.add_argument("--from", dest="date_from", help="시작일 YYYY-MM-DD")
    sp.add_argument("--to", dest="date_to", help="종료일 YYYY-MM-DD")
    sp.add_argument("--category")
    sp.add_argument("--type", help="income / expense")
    sp.add_argument("--q", help="메모 키워드")
    sp.add_argument("--tag")

    sp = cmd("summary", cmd_summary, "월별 요약")
    sp.add_argument("--month", required=True, help="YYYY-MM")
    sp.add_argument("--top", type=int, default=3, help="지출 TOP N (기본 3)")

    sp = cmd("budget", cmd_budget, "월 예산 설정/조회")
    sp.add_argument("action", choices=["set", "get"])
    sp.add_argument("--month", required=True, help="YYYY-MM")
    sp.add_argument("--amount", type=int, help="예산 금액 (set 시 필수)")

    sp = cmd("category", cmd_category, "카테고리 관리")
    sp.add_argument("action", choices=["add", "list", "remove"])
    sp.add_argument("name", nargs="?")

    sp = cmd("update", cmd_update, "거래 수정 (옵션 방식, 지정한 필드만 변경)")
    sp.add_argument("--id", required=True)
    for f in ("date", "type", "category", "memo"):
        sp.add_argument(f"--{f}")
    sp.add_argument("--amount", type=int)
    sp.add_argument("--tags", help="쉼표 구분, 빈 문자열이면 태그 제거")

    cmd("delete", cmd_delete, "거래 삭제").add_argument("--id", required=True)
    cmd("import", cmd_import, "CSV 가져오기").add_argument("--from", dest="src", required=True, help="CSV 경로")

    sp = cmd("export", cmd_export, "CSV 내보내기")
    sp.add_argument("--out", required=True, help="CSV 경로")
    sp.add_argument("--month", help="YYYY-MM")
    sp.add_argument("--from", dest="date_from", help="YYYY-MM-DD")
    sp.add_argument("--to", dest="date_to", help="YYYY-MM-DD")
    return p


@cli_command
def run(a: argparse.Namespace) -> None:
    a.func(BudgetService(Path(a.data_dir)), a)


def main(argv: list[str] | None = None) -> int:
    return run(build_parser().parse_args(argv))
