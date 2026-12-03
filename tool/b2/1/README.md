# 콘솔 가계부 (budget_app)

## 실행

```bash
python -m budget_app <command> [options]
python -m budget_app --help            # 전체 명령
python -m budget_app <command> --help  # 명령별 사용법
```

전역 옵션 `--data-dir DIR`(저장 폴더, 기본 `./data`)는 명령 **앞에** 씁니다.

## 저장 파일

형식: **JSONL** (한 줄에 JSON 객체 1개, UTF-8). 위치: `--data-dir` (기본 `./data`).

| 파일 | 한 줄 예시 |
| --- | --- |
| `transactions.jsonl` | `{"date": "2026-12-01", "type": "expense", "category": "food", "amount": 12000, "memo": "점심", "tags": ["lunch"], "id": "55d1a665b3f2"}` |
| `categories.jsonl` | `{"name": "food"}` |
| `budgets.jsonl` | `{"month": "2026-12", "amount": 500000}` |

- 첫 실행 시 폴더와 파일을 자동 생성합니다.
- 카테고리 파일이 비어 있으면 기본 카테고리(`food, transport, rent, salary, etc`)를 자동 생성합니다. `category add`를 먼저 하라고 막지 않고 바로 쓸 수 있게 했습니다 (과제 안 A).
- update/delete/category remove/budget set은 **임시 파일에 전부 쓴 뒤 `os.replace`로 교체**합니다. 중간에 오류가 나도 원본은 그대로이고, 교체 전에 `fsync`로 디스크 기록을 확정합니다.
- 모든 쓰기는 `data/.lock` 잠금 안에서 합니다. 동시에 실행해도 서로의 변경을 지우지 않고, 5초 안에 잠금을 못 얻으면 오류로 끝납니다. 강제 종료로 `.lock`이 남으면 직접 지우세요.

## 명령 예시

```bash
python -m budget_app add                                   # 대화형 입력, 잘못된 값은 재입력 요구
python -m budget_app list --limit 10                       # 최신순, 기본 20건
python -m budget_app search --from 2026-12-01 --to 2026-12-31 --category food --type expense --q 점심 --tag lunch
python -m budget_app summary --month 2026-12 --top 3       # 총수입/총지출/잔액 + 지출 TOP N + 예산 사용률
python -m budget_app budget set --month 2026-12 --amount 500000
python -m budget_app budget get --month 2026-12
python -m budget_app category list
python -m budget_app category add hobby
python -m budget_app category remove hobby                 # 사용 중이면 삭제 거부
python -m budget_app update --id 55d1a665b3f2 --amount 15000 --memo 저녁
python -m budget_app delete --id 55d1a665b3f2
python -m budget_app import --from in.csv
python -m budget_app export --out dec.csv --month 2026-12
python -m budget_app export --out q4.csv --from 2026-10-01 --to 2026-12-31
```

### update 방식: 옵션 기반으로 고정 (대화형 아님, 과제 안 A)

`update --id <id> [--date] [--type] [--category] [--amount] [--memo] [--tags]`
지정한 필드만 바뀝니다. `--tags ""`는 태그를 지웁니다. 없는 id면 "없는 데이터" 오류.

## import/export CSV 스키마

UTF-8, 헤더 포함.

| column | required | 설명 |
| --- | --- | --- |
| date | Y | YYYY-MM-DD |
| type | Y | income / expense |
| category | Y | 등록된 카테고리 |
| amount | Y | 양수 정수 |
| memo | N | 문자열 |
| tags | N | 쉼표(,) 구분 문자열 (예: `"lunch,work"`) |

import는 모든 행을 먼저 검증합니다. 한 행이라도 틀리면 **아무것도 추가하지 않고** 행 번호와 함께 오류를 냅니다. 엑셀의 BOM 붙은 UTF-8 CSV도 읽습니다.

export는 `--out` 파일이 이미 있으면 덮어쓰지 않고 오류를 냅니다. `= + - @ '`로 시작하는 값은 앞에 `'`를 붙여 엑셀이 수식으로 실행하지 않게 하고, import 때 다시 떼므로 왕복해도 값이 같습니다.

## 구조

| 모듈 | 책임 |
| --- | --- |
| `models.py` | `Transaction` dataclass, 값 검증, `AppError(원인, 힌트)` |
| `storage.py` | `JsonlFile`: 제너레이터 읽기, append, 원자적 재작성 |
| `service.py` | `BudgetService`: CRUD/검색/요약/예산/카테고리/CSV |
| `decorators.py` | `@cli_command`: 예외 → 원인+힌트 출력 + 종료 코드 |
| `cli.py` | argparse, 대화형 입력, 출력 |

- **스트리밍**: `JsonlFile.__iter__`가 한 줄씩 `yield`합니다. `list`는 `heapq.nlargest(limit, ...)`로 상위 N개만 메모리에 유지하고, `search`/`summary`는 필터·집계를 스트림 위에서 처리합니다.
- **종료 코드**: 정상 0, 사용자/파일 오류 1, Ctrl+C 130. 스택트레이스는 출력하지 않습니다.
