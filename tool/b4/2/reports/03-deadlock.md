# [Bug] Deadlock - 두 스레드가 서로의 락을 기다리며 무한 대기

## 1. Description (현상 설명)

| 항목 | 내용 |
|---|---|
| 언제 | 2026-12-16 14:21:32 시작, 14:21:41부터 멈춤 |
| 어디서 | Docker 컨테이너(Ubuntu 22.04, arm64), 일반 계정 `agent-admin` |
| 무엇이 | `agent-leak-app` (PID 25048)의 Worker-Thread-1, Worker-Thread-2 |
| 어떤 조건 | `MULTI_THREAD_ENABLE=true`, `MEMORY_LIMIT=512`, `CPU_MAX_OCCUPY=50` |
| 어떻게 | 프로세스는 살아 있지만 로그, CPU, 메모리가 모두 멈춤. 직접 종료할 때까지 약 69초간 변화 없음 |
| 왜 | 두 스레드가 락을 하나씩 가진 채 상대방의 락을 기다림 |

재현 방법:

```bash
docker compose up -d --build
docker compose exec -e MEMORY_LIMIT=512 -e CPU_MAX_OCCUPY=50 -e MULTI_THREAD_ENABLE=true agent /scripts/run.sh <실행 이름>
```

스스로 끝나지 않으므로 확인한 뒤 Ctrl+C로 종료한다.

## 2. Evidence & Logs (증거 자료)

### 프로세스 존재 ([logs/deadlock-before/ps-top.txt](../logs/deadlock-before/ps-top.txt))

```
$ ps -ef | grep agent-leak-app
agent-a+   25046   25035  0 14:21 ?        00:00:00 /home/agent-admin/agent-app/agent-leak-app
agent-a+   25048   25046  0 14:21 ?        00:00:00 /home/agent-admin/agent-app/agent-leak-app
```

25046은 실행기(부모), 25048이 실제 작업을 하는 프로세스(자식)다.

### 스레드별 상태 (31초 간격 2회)

```
## 2026-12-16 14:21:49                                  ## 2026-12-16 14:22:20
    PID     LWP STAT WCHAN           TIME  RSS              PID     LWP STAT WCHAN           TIME  RSS
  25048   25048 SNl  futex_do_wait 00:00:00 16852         25048   25048 SNl  futex_do_wait 00:00:00 16852
  25048   25097 SNl  futex_do_wait 00:00:00 16852         25048   25097 SNl  futex_do_wait 00:00:00 16852
  25048   25098 SNl  futex_do_wait 00:00:00 16852         25048   25098 SNl  futex_do_wait 00:00:00 16852
```

`ps -L` 출력에서 일부 열을 빼고 나란히 놓은 것이다. 같은 시각의 `top -H`에서도 세 스레드 모두 `%CPU 0.0`, `TIME+` 변화 없음으로 나왔다.

### monitor.sh 관제 로그 ([logs/deadlock-before/monitor.log](../logs/deadlock-before/monitor.log) 마지막 구간)

```
[2026-12-16 14:22:48.377] PID:25048 CPU:0.0% RSS:16MB THREADS:3 STATE:S CPU_TICKS:4 PORT:LISTEN
[2026-12-16 14:22:49.390] PID:25048 CPU:0.0% RSS:16MB THREADS:3 STATE:S CPU_TICKS:4 PORT:LISTEN
[2026-12-16 14:22:50.405] PID:25048 CPU:0.0% RSS:16MB THREADS:3 STATE:S CPU_TICKS:4 PORT:LISTEN
```

`CPU_TICKS`는 시작 이후 쓴 CPU 시간의 누적값이다. 이 값이 늘지 않으면 그동안 사실상 아무 코드도 실행하지 않은 것이다.

### 프로그램 실행 로그의 마지막 부분 ([logs/deadlock-before/app.out](../logs/deadlock-before/app.out))

```
2026-12-16 14:21:39,257 [INFO] [AgentWorker][Worker-Thread-1] LOCK ACQUIRED: [Shared_Memory_A]. (Holding...)
2026-12-16 14:21:39,258 [INFO] [AgentWorker][Worker-Thread-2] LOCK ACQUIRED: [Socket_Pool_B]. (Holding...)
2026-12-16 14:21:41,271 [INFO] [AgentWorker][Worker-Thread-1] Need resource [Socket_Pool_B] to finish job.
2026-12-16 14:21:41,271 [INFO] [AgentWorker][Worker-Thread-2] Need resource [Shared_Memory_A] to write logs.
2026-12-16 14:21:41,272 [INFO] [AgentWorker][Worker-Thread-1] WAITING for [Socket_Pool_B]... (Status: BLOCKED)
2026-12-16 14:21:41,272 [INFO] [AgentWorker][Worker-Thread-2] WAITING for [Shared_Memory_A]... (Status: BLOCKED)
```

이 뒤로 로그가 더 없다.

## 3. Root Cause Analysis (원인 분석)

**로그로 정리한 락 상태**

| 스레드 | 가지고 있는 락 | 기다리는 락 | 그 락을 가진 스레드 |
|---|---|---|---|
| Worker-Thread-1 | Shared_Memory_A | Socket_Pool_B | Worker-Thread-2 |
| Worker-Thread-2 | Socket_Pool_B | Shared_Memory_A | Worker-Thread-1 |

Thread-1이 진행하려면 Thread-2가 B를 놓아야 하고, Thread-2가 B를 놓으려면 Thread-1이 A를 놓아야 한다. 둘 다 대기 중이라 락을 놓는 코드까지 갈 수 없으므로 이 상태는 저절로 풀리지 않는다.

**교착상태 4대 조건**

| 조건 | 이번 사례의 근거 |
|---|---|
| 상호 배제 | 로그에 `Strict resource locking is enabled`. 한 스레드가 가진 락을 다른 스레드가 얻지 못하고 BLOCKED가 됨 |
| 점유 대기 | 두 스레드 모두 `Holding...` 상태에서 두 번째 락을 요청함 |
| 비선점 | 69초 동안 어느 락도 강제로 회수되지 않음 |
| 순환 대기 | Thread-1 → B(Thread-2) → A(Thread-1)로 대기 관계가 이어짐 |

**단순히 느린 것이 아니라는 근거**

세 스레드의 `WCHAN`(커널에서 잠든 위치)이 모두 `futex_do_wait`다. futex는 리눅스에서 락을 기다릴 때 쓰는 기능이다. 메인 스레드는 `Waiting for worker threads to complete transactions...` 로그대로 두 워커가 끝나기를 기다리는 중이다. 즉 실행할 수 있는 스레드가 하나도 없다. 정상 실행에서는 두 작업 스레드가 `poll_schedule_timeout`(정해진 시간만 잠들었다 깨어남)에 있었다.

`futex_do_wait`만으로는 교착상태라고 단정할 수 없다(정상 실행의 메인 스레드도 같은 값이다). 위의 락 순환 로그와 함께 봐야 근거가 된다.

**관제 관점**

멈춘 동안에도 PID가 있고 15034 포트는 LISTEN이었다. 프로세스와 포트만 확인하는 관제로는 정상으로 보인다. `CPU_TICKS`와 로그가 함께 멈췄는지 봐야 찾을 수 있다.

## 4. Workaround & Verification (조치 및 검증)

`MULTI_THREAD_ENABLE`만 `true`에서 `false`로 바꾸었다.

| 항목 | Before | After |
|---|---|---|
| `MULTI_THREAD_ENABLE` | true | false |
| 시작 화면 | `POTENTIAL DEADLOCK IN CONCURRENT MODE` | `SYSTEM STATUS: STABLE` |
| 마지막 로그 | `WAITING ... BLOCKED` 이후 없음 | 종료할 때까지 계속 기록됨 |
| `CPU_TICKS` | 4에서 멈춤 | 2 → 162로 계속 증가 |
| RSS | 16MB에서 변화 없음 | 16 ~ 516MB 사이에서 변함 |
| 작업 스레드 WCHAN | `futex_do_wait` | `poll_schedule_timeout` |
| 증거 | `logs/deadlock-before` | `logs/deadlock-after` |

이 조치는 락 순서 문제를 고친 것이 아니다. 문제가 되는 동시 처리 작업을 실행하지 않도록 피한 것이다.

**근본적 해결 제안**

- 모든 스레드가 같은 순서(예: 항상 A 다음 B)로 락을 얻게 한다. 순환 대기가 생기지 않는다.
- 락 요청에 제한 시간을 두고, 실패하면 가진 락을 놓은 뒤 다시 시도한다. 점유 대기가 무한히 이어지지 않는다.
