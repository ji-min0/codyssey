# [Bug] OOM Crash - 메모리가 해제되지 않고 쌓여 MemoryGuard가 프로세스를 강제 종료

## 1. Description (현상 설명)

| 항목 | 내용 |
|---|---|
| 언제 | 2026-12-16 14:14:31 시작, 14:14:42 종료 (약 11초) |
| 어디서 | Docker 컨테이너(Ubuntu 22.04, arm64), 일반 계정 `agent-admin` |
| 무엇이 | `agent-leak-app` (PID 2879) |
| 어떤 조건 | `MEMORY_LIMIT=100`, `CPU_MAX_OCCUPY=50`, `MULTI_THREAD_ENABLE=false` |
| 어떻게 | 물리 메모리(RSS)가 16MB에서 116MB까지 늘어난 뒤 프로세스가 사라짐 |
| 왜 | 힙 사용량이 `MEMORY_LIMIT`에 도달해 앱의 MemoryGuard가 스스로 종료함 |

재현 방법:

```bash
docker compose up -d --build
docker compose exec -e MEMORY_LIMIT=100 -e CPU_MAX_OCCUPY=50 -e MULTI_THREAD_ENABLE=false agent /scripts/run.sh <실행 이름>
```

## 2. Evidence & Logs (증거 자료)

### monitor.sh 관제 로그 ([logs/oom-before/monitor.log](../logs/oom-before/monitor.log))

```
[2026-12-16 14:14:33.102] PID:2879 CPU:0.0% RSS:16MB THREADS:1 STATE:S CPU_TICKS:3 PORT:LISTEN
[2026-12-16 14:14:34.130] PID:2879 CPU:1.0% RSS:41MB THREADS:1 STATE:S CPU_TICKS:4 PORT:LISTEN
[2026-12-16 14:14:41.287] PID:2879 CPU:0.0% RSS:91MB THREADS:1 STATE:S CPU_TICKS:7 PORT:LISTEN
[2026-12-16 14:14:42.296] PID:2879 CPU:1.0% RSS:116MB THREADS:1 STATE:S CPU_TICKS:8 PORT:LISTEN
[2026-12-16 14:14:43.301] [ERROR] Process 'agent-leak-app' (PID:2879) terminated
```

### 프로그램 실행 로그 ([logs/oom-before/app.out](../logs/oom-before/app.out))

```
2026-12-16 14:14:33,196 [INFO] [MemoryWorker] Current Heap: 25MB
2026-12-16 14:14:36,227 [INFO] [MemoryWorker] Current Heap: 50MB
2026-12-16 14:14:39,258 [INFO] [MemoryWorker] Current Heap: 75MB
2026-12-16 14:14:42,288 [INFO] [MemoryWorker] Current Heap: 100MB
2026-12-16 14:14:42,291 [CRITICAL] [MemoryGuard] Memory limit exceeded (100MB >= 100MB) / (Recommend Over 256MB)
2026-12-16 14:14:42,292 [CRITICAL] [MemoryGuard] Self-terminating process 2879 to prevent system instability.
```

### top 출력 ([logs/oom-before/top.txt](../logs/oom-before/top.txt), 시간순 중 3개)

```
    PID USER      PR  NI    VIRT    RES    SHR S  %CPU  %MEM     TIME+ COMMAND
   2879 agent-a+  30  10   47688  42384   8508 S   0.0   1.1   0:00.04 agent-l+
   2879 agent-a+  30  10   73292  67988   8508 S   0.5   1.7   0:00.05 agent-l+
   2879 agent-a+  30  10   98896  93592   8508 S   1.0   2.3   0:00.07 agent-l+
```

종료 코드: `137` (128 + 9, SIGKILL로 종료됨)

## 3. Root Cause Analysis (원인 분석)

**직접 원인: 메모리를 할당만 하고 해제하지 않는다.**
힙이 약 3초마다 25MB씩 일정하게 늘었고, 종료될 때까지 한 번도 줄지 않았다. 앱이 기록한 힙 값과 `monitor.sh`, `top`이 잰 RSS가 같은 폭으로 늘었으므로 실제 물리 메모리가 쌓인 것이다. RSS가 힙보다 약 16MB 큰 것은 시작 시점에 이미 쓰고 있던 실행 코드와 라이브러리 몫이다.

**종료 주체: 커널 OOM Killer가 아니라 앱 내부의 MemoryGuard다.**
종료 코드 137은 커널 OOM Killer가 종료했을 때도 나오므로 코드만으로는 구분할 수 없다. 다음 두 가지로 판단했다.

- 종료 직전 앱이 `Memory limit exceeded`, `Self-terminating process 2879`를 직접 기록했다.
- 같은 환경의 `top`에서 여유 메모리가 약 3.4GB였고 컨테이너에 메모리 제한도 걸지 않았다. 커널이 개입할 상황이 아니었다.

**관련 OS 동작**

- 프로세스의 메모리는 코드, 데이터, 힙, 스택 영역으로 나뉜다. 실행 중 크기가 정해지는 데이터는 힙에 할당되고, 프로그램이 참조를 놓거나 해제해야 다시 쓸 수 있다.
- RSS(Resident Set Size)는 그 프로세스가 실제로 점유한 물리 메모리다. 누수 여부는 RSS가 시간이 지나도 줄지 않는지로 확인한다.
- 누수를 방치하면 시스템의 여유 메모리가 줄어 커널이 캐시를 회수하고 스왑을 쓰면서 다른 프로세스까지 느려진다. 그래도 부족하면 커널 OOM Killer가 프로세스를 골라 종료하는데, 누수와 무관한 프로세스가 대상이 될 수도 있다. MemoryGuard는 그 전에 자기 프로세스만 종료해 피해 범위를 제한한다.

## 4. Workaround & Verification (조치 및 검증)

`MEMORY_LIMIT`만 바꾸고 나머지 두 변수는 그대로 두었다.

| 항목 | Before | After 1 | After 2 |
|---|---|---|---|
| `MEMORY_LIMIT` | 100 | 256 | 512 |
| 종료 시 힙 | 100MB | 275MB | 종료 안 됨 |
| 최대 RSS (monitor.sh) | 116MB | 266MB | 541MB |
| 생존 시간 | 약 11초 | 약 32초 | 관측한 300초 동안 생존 |
| 종료 코드 | 137 | 137 | 관측 후 직접 종료 |
| 증거 | `logs/oom-before` | `logs/oom-after` | `logs/cpu-after` |

After 1의 최대 RSS가 종료 시 힙보다 작은 것은 1초 간격 관제가 마지막 25MB 할당 직후의 종료를 잡지 못했기 때문이다.

**256MB는 해결이 아니라 지연이다.** 같은 속도로 늘다가 똑같이 종료됐다.

**512MB에서는 동작이 달라졌다.** 한도에 닿으면 종료하지 않고 메모리를 비운 뒤 계속 실행했다. 300초 동안 4번 반복됐다.

```
2026-12-16 14:17:31,652 [WARNING] [MemoryWorker] Memory Usage Reached Limit (525MB). Starting cleanup...
2026-12-16 14:17:31,672 [INFO] [System] Memory Cache Flushed. Process Stabilized.
```

```
[2026-12-16 14:17:31.549] PID:5303 CPU:0.0% RSS:516MB ...
[2026-12-16 14:17:31.776] PID:5303 CPU:8.9% RSS:16MB ...
```

**근본적 해결 제안**

- 정상 모드에 있는 정리(cleanup) 동작을 `MEMORY_LIMIT`이 낮을 때도 종료보다 먼저 실행한다.
- 한도의 80% 정도에서 경고를 남겨 종료 전에 대응할 시간을 확보한다.
- 쌓이는 데이터에 최대 개수나 보관 시간을 둔다.
