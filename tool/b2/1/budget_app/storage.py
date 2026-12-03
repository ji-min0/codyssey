"""JSONL 파일 I/O: 제너레이터로 읽고, 잠금 + 임시 파일 + os.replace(원자적 교체)로 씀"""
from __future__ import annotations

import json
import os
import tempfile
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

from .models import AppError

LOCK_TIMEOUT = 5.0


@contextmanager
def write_lock(data_dir: Path) -> Iterator[None]:
    """data_dir 단위 쓰기 잠금, O_EXCL 생성이라 모든 OS에서 동작"""
    lock = data_dir / ".lock"
    deadline = time.monotonic() + LOCK_TIMEOUT
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except FileExistsError:
            if time.monotonic() > deadline:
                raise AppError("다른 가계부 프로세스가 데이터를 쓰는 중입니다",
                               f"잠시 후 다시 시도하세요. 실행 중인 프로세스가 없다면 {lock} 파일을 지우세요")
            time.sleep(0.05)
    try:
        yield
    finally:
        lock.unlink()


class JsonlFile:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch(exist_ok=True)

    def __iter__(self) -> Iterator[dict]:
        # 한 줄씩 yield해 파일 크기와 무관하게 메모리 사용량 일정
        with self.path.open(encoding="utf-8") as f:
            for lineno, line in enumerate(f, 1):
                if not line.strip():
                    continue
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    raise AppError(f"{self.path} {lineno}번째 줄이 손상되었습니다",
                                   "해당 줄을 수정/삭제하거나 백업에서 복구하세요")

    def append(self, rows: Iterable[dict]) -> None:
        with write_lock(self.path.parent), self.path.open("a", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def rewrite(self, rows: Iterable[dict]) -> None:
        """rows를 임시 파일에 다 쓴 뒤 교체해 도중에 실패해도 원본은 그대로 남음
        rows가 이 파일을 읽는 제너레이터면 읽기-수정-쓰기 전체가 잠금 안에서 일어남"""
        with write_lock(self.path.parent):
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    for row in rows:
                        f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    f.flush()
                    os.fsync(f.fileno())  # 디스크 기록을 확정한 뒤 교체
                os.replace(tmp, self.path)
            except BaseException:
                os.unlink(tmp)
                raise
