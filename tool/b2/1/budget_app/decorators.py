"""공통 관심사: 예외를 원인+힌트 출력과 종료 코드로 바꿔 명령 함수는 성공 경로만 쓰게 함"""
from __future__ import annotations

import functools
import sys
from collections.abc import Callable

from .models import AppError


def cli_command(func: Callable[..., None]) -> Callable[..., int]:
    @functools.wraps(func)
    def wrapper(*args, **kwargs) -> int:
        try:
            func(*args, **kwargs)
            return 0
        except AppError as e:
            print(f"오류: {e}\n힌트: {e.hint}", file=sys.stderr)
        except OSError as e:
            print(f"오류: 파일 처리 실패 ({e.strerror}: {e.filename})\n"
                  "힌트: 경로와 권한, --data-dir 설정을 확인하세요", file=sys.stderr)
        except (KeyboardInterrupt, EOFError):
            print("\n취소되었습니다.", file=sys.stderr)
            return 130
        except Exception as e:
            print(f"오류: 예상치 못한 문제 ({type(e).__name__}: {e})\n"
                  "힌트: --data-dir의 jsonl 파일 형식이 올바른지 확인하세요", file=sys.stderr)
        return 1

    return wrapper
