# 시스템 장애 분석 및 이슈 리포트

`agent-leak-app`을 Docker에서 실행하며 장애 3종을 재현하고, 관제 데이터와 로그로 원인을 분석했다.

| 리포트 | Before → After | 결과 |
|---|---|---|
| [OOM Crash](reports/01-oom.md) | `MEMORY_LIMIT` 100 → 256 → 512 | 11초 종료 → 32초 종료 → 300초 생존 |
| [CPU Latency](reports/02-cpu.md) | `CPU_MAX_OCCUPY` 100 → 50 | 31초 종료 → 300초 생존 |
| [Deadlock](reports/03-deadlock.md) | `MULTI_THREAD_ENABLE` true → false | 멈춤 → 계속 실행 |

보너스: [스케줄링 알고리즘 추론](reports/04-scheduling.md) - 9회 실행 모두 B → C → A 순서로 하나씩 완료되어 Priority로 추론했다.

생존 시간은 관측한 시간까지만 확인한 값이다.

## 실행 방법

```bash
docker compose up -d --build
docker compose exec -e MEMORY_LIMIT=100 -e CPU_MAX_OCCUPY=50 -e MULTI_THREAD_ENABLE=false agent /scripts/run.sh my-run
docker compose down
```

결과는 `logs/<실행 이름>/`에 저장된다. CPU 실험에는 `-e INTERVAL=0.1`을 추가한다.

| 경로 | 내용 |
|---|---|
| `Dockerfile`, `compose.yaml` | 실행 환경 (Ubuntu 22.04, 일반 계정, 필수 경로와 키 파일) |
| `scripts/monitor.sh` | 프로세스 단위 CPU, 메모리, 스레드 관제 |
| `scripts/run.sh` | 앱과 관제를 함께 실행하고 기록 저장 |
| `logs/` | 리포트의 원본 증거 (`probe-*`는 예비 실행, `sched-*`는 보너스용 반복 실행) |
