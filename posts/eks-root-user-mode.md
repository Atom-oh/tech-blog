---
title: "EKS에서 같은 노드의 Pod가 같은 경로를 열었는데 왜 다른 ConfigMap 파일이 보일까요?"
date: 2026-12-17
description: "리눅스 심화 · root로 띄운 앱도 시스템 콜로 커널에 파일을 부탁합니다. 같은 /config/color.txt를 연 두 앱이 BLUE와 GOLD를 출력한 이유를 파일 디스크립터, fork, mount namespace 실험으로 확인하고 EKS Pod의 ConfigMap 볼륨에 적용합니다."
tags: eks, security, linux
---

# EKS에서 같은 노드의 Pod가 같은 경로를 열었는데 왜 다른 ConfigMap 파일이 보일까요?

<p class="lead">주문 앱을 두 벌 띄우고 하나에는 운영용, 다른 하나에는 시험용 ConfigMap을 붙였다고 해 보겠습니다. 두 Pod가 우연히 같은 EC2 노드에 잡혔습니다. 이미지도 같고 실행 사용자도 같고 둘 다 <code>/config/color.txt</code>를 엽니다. 파일을 열어 주는 Linux 커널까지 하나인데, 어떻게 한쪽에서만 운영용 설정을 읽을 수 있을까요? 로컬 Linux에서 같은 프로그램을 두 벌 띄워 경로를 똑같이 맞춘 뒤, 파일을 열 때 받은 번호와 읽어 온 값부터 비교해 봤습니다.</p>

프로세스나 파일 번호가 낯설다면 [cat으로 파일 한 줄을 읽을 때 리눅스 커널은 무슨 일을 할까요?](/linux-file-read/)부터 읽어 보세요. 터미널에서 파일 하나를 열어 번호를 받고 화면에 글자를 내보내는 과정을 따라갑니다.

로컬에서 두 앱은 나란히 3번을 받았습니다. 첫 번째 앱은 `BLUE`, 두 번째 앱은 `GOLD`를 출력했습니다. 두 앱이 바라보는 `/config`에 서로 다른 디렉터리를 붙였기 때문입니다. 그런데 파일을 여는 순서를 바꾸면 조금 재미있습니다. 먼저 파일을 열어 놓고 프로세스를 둘로 나눴더니 이번에는 한쪽이 읽은 만큼 다른 쪽에서 읽을 분량이 줄었습니다. 그러면서도 먼저 읽은 다섯 바이트는 다른 쪽 메모리에 보이지 않았습니다.

<div class="callout"><strong>어디까지 직접 해 봤나</strong>파일 권한을 바꿔 다시 열기, 파이프에서 기다리는 프로세스 보기, 부모와 자식의 버퍼와 파일 위치 비교, 서로 다른 마운트에서 같은 경로 열기까지 네 가지를 Amazon Linux 2023에서 실행했습니다. EKS 부분은 일반 Linux EC2 워커 노드에서 containerd와 runc로 컨테이너를 실행하는 경우를 기준으로 AWS와 Kubernetes 문서를 적용한 예입니다. 이번에는 클러스터를 만들지 않았습니다.</div>

<nav class="toc" markdown="1">

**목차**

1. [시험 환경과 비교 방법](#env)
2. [root로 띄웠는데도 커널에 부탁하는 일](#mode)
3. [먼저 열어 둔 파일과 다시 연 파일](#path)
4. [읽을 게 없을 때 CPU는 누가 쓰나](#schedule)
5. [같은 주소에 다른 값, 같은 파일에 하나의 읽기 위치](#memory)
6. [두 앱에서 같은 경로를 열어 봤습니다](#mount)
7. [Pod 하나에 컨테이너가 두 개라면](#pod)
8. [CPU와 메모리 한도는 어디에 걸리나](#resources)
9. [설정 파일이 안 읽힐 때 EKS에서 확인할 것](#security)
10. [이번 시험의 한계와 참고 자료](#limits)

</nav>

<h2 id="env">1. 시험 환경과 비교 방법</h2>

| 항목 | 이번에 사용한 값 |
|---|---|
| OS와 CPU | Amazon Linux 2023, Arm 64비트(aarch64) |
| 커널 | `6.18.35-68.127.amzn2023.aarch64` |
| 실행 사용자 | 일반 사용자, 유효 UID 1001 |
| 도구 | Python 3.9.25, strace 6.12, bubblewrap 0.10.0 |
| 기본 페이지 크기 | `getconf PAGESIZE`로 확인한 4,096바이트 |
| 파일 | `blue` 또는 `gold` 뒤에 줄바꿈 하나, 각각 5바이트 |

처음 세 번은 컨테이너도 필요 없습니다. 일반 Linux 셸에서 각 코드 블록을 따로 실행하면 됩니다. 첫 번째는 프로그램이 커널에 보낸 요청을 기록하는 `strace`가 필요하고, 다음 두 번은 Python 3만 씁니다. 마지막은 `bwrap`(bubblewrap)으로 프로세스마다 디렉터리를 다르게 붙입니다. 이 부분은 사용자 namespace 생성이 허용되고 `/usr/bin/python3`가 있는 환경에서 실행했습니다. 회사에서 제공하는 개발 컨테이너처럼 추적이나 namespace 생성을 제한하면 해당 단계에서 멈출 수 있습니다.

비교할 때 이름이 같은 것을 하나씩 늘렸습니다. 처음에는 사용자와 파일을 고정하고 읽기 권한만 바꿨습니다. 다음에는 파일을 연 뒤 프로세스를 복제해 어느 상태가 따라가는지 봤습니다. 마지막에는 두 앱을 처음부터 따로 실행하고 파일을 여는 코드까지 똑같이 맞췄습니다. 이 순서로 해 보면 컨테이너를 띄우기 전부터 Linux가 해 주던 일이 꽤 많습니다.

<h2 id="mode">2. root로 띄웠는데도 커널에 부탁하는 일</h2>

`blue`를 `BLUE`로 바꾸는 코드를 생각해 보겠습니다. 이미 메모리에 들어온 네 글자를 대문자로 바꾸는 데는 CPU가 값을 읽고 계산하고 결과를 써 주면 됩니다. 그런데 값을 가져올 때부터 앱이 저장 장치를 직접 다룬다고 해 보죠. 두 앱이 동시에 파일을 늘리면서 같은 빈 공간을 골랐다면 어느 쪽 데이터를 남겨야 할까요? 한 앱이 다른 앱의 메모리까지 자유롭게 고칠 수 있다면 파일 소유자를 검사하는 코드를 어디에 두어야 할까요?

Linux는 파일이 저장된 위치, 사용 중인 메모리, CPU를 기다리는 작업 목록을 커널이 관리합니다. 규칙을 정한 뒤에는 앱이 그 규칙을 집행하는 코드와 자료를 마음대로 고치지 못하게 해야 합니다. 여기서 CPU가 제공하는 실행 특권을 씁니다. 이번에 쓴 Arm 환경에서는 보통 앱이 EL0(사용자 모드), Linux 커널이 EL1(커널 모드)에서 실행됩니다. x86-64에서 흔히 말하는 ring 3과 ring 0도 이 구분에 해당합니다.

가령 메모리 주소를 바꿔 주는 표를 CPU가 어디서부터 읽을지 정하는 레지스터가 있습니다. 사용자 모드의 앱은 그 레지스터를 임의로 바꿀 수 없습니다. 대신 파일 경로와 읽기 방식처럼 허용된 인수를 준비하고 정해진 진입점으로 커널에 일을 요청합니다. 이 접점이 **시스템 콜**입니다. Arm에서는 `svc` 명령을 거쳐 커널의 예외 처리 코드로 들어갑니다. 커널이 요청을 처리하고 돌아오면 앱이 반환값을 받아 다음 줄을 실행합니다.

그럼 `id -u`가 0인 앱은 어디가 달라질까요? Linux는 실행 중인 프로그램, 즉 프로세스가 누구의 권한으로 일하는지 기록해 둡니다. `id -u`는 그 명령의 유효 사용자 번호(UID)를 보여 줍니다. root라는 이름은 보통 UID 0에 붙습니다. 파일을 열어 달라는 요청을 받은 **커널이 판단에 쓸 정보**입니다. UID를 0으로 지정해도 대문자를 만드는 명령은 여전히 EL0에서 실행됩니다.

이 두 가지를 혼동하기 쉬운 곳이 Kubernetes의 `securityContext.runAsUser`입니다. 이 값으로 앱의 시작 UID를 정할 수 있습니다. 그런데 같은 UID로 실행해도 바로 다음 실험처럼 파일을 여는 시점에 따라 결과가 달라집니다.

<h2 id="path">3. 먼저 열어 둔 파일과 다시 연 파일</h2>

임시 디렉터리에 제가 소유한 파일을 만들고 소유자에게만 읽기를 허용했습니다(`0400`). 한 번 연 뒤 읽기 권한까지 지웁니다(`0000`). 그 상태에서 같은 경로를 한 번 더 열고, 처음 받은 번호로는 먼저 두 바이트를 읽고 이어서 나머지를 요청했습니다.

```bash
(
  set -eu
  work=$(mktemp -d)
  trap 'rm -f "$work/color.txt" "$work/log"; rmdir "$work"' EXIT
  printf 'blue\n' > "$work/color.txt"
  chmod 400 "$work/color.txt"
  strace -o "$work/log" -e trace=openat,read,close -P "$work/color.txt" \
    python3 - "$work/color.txt" <<'PY'
import os
import sys

path = sys.argv[1]
fd = os.open(path, os.O_RDONLY)
try:
    os.chmod(path, 0o000)
    try:
        again = os.open(path, os.O_RDONLY)
    except PermissionError as error:
        print(error.strerror, flush=True)
    else:
        os.close(again)
    first = os.read(fd, 2)
    rest = os.read(fd, 16)
    end = os.read(fd, 16)
finally:
    os.close(fd)
print((first + rest).strip().upper().decode(), repr(end))
PY
  cat "$work/log"
)
```

아래는 실제 출력입니다. 앞의 두 줄이 Python의 출력이고 그 아래가 마지막에 `cat`으로 붙인 기록입니다. 경로와 공백만 줄였습니다.

```text
Permission denied
BLUE b''
openat(AT_FDCWD, "/tmp/…/color.txt", O_RDONLY|O_CLOEXEC) = 3
openat(AT_FDCWD, "/tmp/…/color.txt", O_RDONLY|O_CLOEXEC) = -1 EACCES (Permission denied)
read(3, "bl", 2) = 2
read(3, "ue\n", 16) = 3
read(3, "", 16) = 0
close(3) = 0
+++ exited with 0 +++
```

<figure class="diagram linux-flow"><a href="/assets/eks-root-user-mode-file.svg"><img src="/assets/eks-root-user-mode-file.svg" alt="경로를 처음 열면 3번이 열린 파일을 가리킨다. 권한을 없앤 뒤 새로 열기는 거절되지만 기존 3번을 따라가면 bl과 나머지 세 바이트를 읽는다."></a><figcaption>새로 열기는 거절됐지만 먼저 받은 3번으로는 끝까지 읽었습니다.</figcaption></figure>

### 첫 줄에서 3을 받기까지

Python 코드에는 `os.open`이라고 썼는데 기록에는 `openat`이 나옵니다. 이 환경에서 라이브러리가 실제로 사용한 시스템 콜입니다. `AT_FDCWD`는 상대 경로라면 현재 작업 디렉터리에서 찾으라는 뜻입니다. 이번에는 `/`로 시작하는 절대 경로라서 프로세스의 루트에서 출발합니다.

커널은 `tmp`, 임시 디렉터리, `color.txt`를 차례로 찾아갑니다. 중간 디렉터리에서는 그 안의 이름을 찾아갈 수 있는 검색 권한(`x`)이 필요합니다. 마지막 파일에서는 읽기 전용(`O_RDONLY`)으로 열 수 있는지 확인합니다. 일반적인 Linux 권한 비트만 놓고 보면 파일 소유자와 프로세스의 파일 접근용 UID가 같으므로 소유자 칸의 `4`가 적용됩니다. 이 실험에서는 파일 접근용 UID와 유효 UID가 같습니다.

성공하면 커널은 **이번에 연 파일의 상태**를 만듭니다. 읽기 전용으로 열었다는 사실과 다음에 읽을 위치가 여기에 들어갑니다. Linux 매뉴얼에서는 이를 open file description이라고 부릅니다. 프로세스 쪽에는 이 상태를 찾아갈 수 있도록 표에 한 칸을 잡아 줍니다. 그 칸의 번호가 파일 디스크립터(fd)입니다. 보통 표준 입력, 출력, 오류가 0, 1, 2를 차지해서 이번에는 3이 나왔습니다.

### 거절된 뒤에도 BLUE가 나온 이유

두 번째 `openat`도 똑같이 커널에 들어갔습니다. 이번에는 소유자에게도 읽기 비트가 없어서 `EACCES`가 돌아왔습니다. 바로 위에서 실행한 `chmod`는 기록에 없습니다. `-e trace=`로 세 종류만 골랐기 때문입니다. root 등 일반 파일 권한 검사를 건너뛸 수 있는 권한을 가진 환경에서는 두 번째 열기도 성공할 수 있습니다.

반면 `read`의 첫 번째 인수에는 경로가 없습니다. 3번 칸에서 이미 읽기용으로 열어 둔 파일을 찾습니다. 이 일반 파일에서 `chmod`는 기존에 얻은 읽기 권한을 회수하지 않았습니다. 파일에 대한 접근 정책을 바꿨을 때 오래 떠 있는 앱과 막 재시작한 앱이 서로 다르게 행동할 수 있는 이유이기도 합니다.

| 호출 | 돌려준 데이터 | 다음에 읽을 위치 |
|---|---|---|
| `read(3, …, 2)` | `bl` | 2 |
| `read(3, …, 16)` | `ue\n` | 5 |
| `read(3, …, 16)` | 0바이트, 파일 끝 | 5 |

두 번째에 16을 요청했는데 3만 돌아왔습니다. 16은 버퍼에 받을 수 있는 최대 길이입니다. 짧게 읽은 것만으로 끝을 판단하지 않고 한 번 더 읽었더니 0이 나왔습니다. Python에서 이 값이 빈 바이트열 `b''`입니다. 마지막으로 `close`가 표에서 3번을 비워도 이미 앱이 받아 둔 두 덩어리는 남습니다. 둘을 붙이고 줄바꿈을 떼고 대문자로 바꾼 결과가 `BLUE`입니다.

여기서 한 단계가 기록에서 빠져 있습니다. `read`를 부른 시점에 데이터를 바로 줄 수 없으면 앱은 어디에서 기다릴까요?

<h2 id="schedule">4. 읽을 게 없을 때 CPU는 누가 쓰나</h2>

방금 만든 작은 파일은 쓴 직후 다시 읽었습니다. Linux가 파일 내용을 메모리에 보관하는 **페이지 캐시**에 데이터가 있다면 저장 장치에 다시 요청할 필요가 없습니다. `strace`에 `read` 한 줄이 찍혔다고 디스크를 한 번 읽었다고 세면 안 됩니다. 그래서 이번에는 읽을 데이터가 없는 상황을 직접 만들었습니다.

`os.pipe()`는 한쪽에서 쓴 바이트를 다른 쪽에서 순서대로 읽는 파이프를 만듭니다. `fork()`로 현재 프로세스를 복제한 뒤 자식에게 읽는 쪽을, 부모에게 쓰는 쪽을 남겼습니다. 자식이 한 바이트를 요청해도 부모가 써 줄 때까지는 줄 데이터가 없습니다. 부모가 쓰는 쪽을 열어 둔 덕분에 앞에서 본 파일 끝과도 구별됩니다.

```bash
python3 - <<'PY'
import os
import time
from pathlib import Path

r, w = os.pipe()
pid = os.fork()
if pid == 0:
    os.close(w)
    data = os.read(r, 1)
    print('received', data, flush=True)
    os._exit(0)

os.close(r)
child = Path('/proc') / str(pid)
me = Path('/proc/self')
try:
    for _ in range(100):
        state = (child / 'stat').read_text().rsplit(')', 1)[1].split()[0]
        if state == 'S':
            break
        time.sleep(0.01)
    print('child', pid, state)
    for name in ('mnt', 'pid', 'net'):
        print(name, os.path.samefile(me / 'ns' / name, child / 'ns' / name))
    print('same cgroup', (me / 'cgroup').read_text() ==
          (child / 'cgroup').read_text(), flush=True)
    os.write(w, b'B')
finally:
    os.close(w)
    print('waitpid', os.waitpid(pid, 0))
PY
```

```text
child 639688 S
mnt True
pid True
net True
same cgroup True
received b'B'
waitpid (639688, 0)
```

`/proc`은 커널이 프로세스 정보를 파일처럼 보여 주는 곳입니다. `/proc/639688/stat`에서 읽은 `S`는 깨울 수 있는 대기 상태입니다. 한 글자의 상태만으로는 어디서 잠들었는지 알 수 없으므로, 부모가 바이트를 보내기 전에 상태를 읽고 보낸 뒤에 자식이 받은 값과 종료 상태를 함께 확인했습니다. 마지막 줄의 639688은 부모가 종료를 확인한 자식의 PID(프로세스 번호), 0은 정상 종료를 나타내는 상태값입니다.

프로그램이 일을 하는 실행 흐름을 **스레드**라고 합니다. 이번 프로그램은 부모와 자식에 각각 하나씩 있습니다. Linux 스케줄러는 CPU에서 실행할 수 있는 스레드들 가운데 다음 차례를 고릅니다. 파이프가 비어 잠든 자식은 그동안 차례를 다투지 않습니다. 다른 작업을 실행하거나 할 일이 없으면 CPU가 쉴 수 있습니다. 부모가 `B`를 쓰면 자식은 다시 실행 가능한 상태가 되고, CPU 차례를 받으면 커널 안에서 하던 읽기를 마치고 Python 코드로 돌아옵니다.

여기서 전환이 두 번 등장합니다. `read`에 들어갈 때는 같은 스레드가 사용자 모드에서 커널 모드로 넘어갑니다. 기다리느라 CPU를 내줄 때는 커널이 그 스레드의 실행 위치와 레지스터 등을 보관하고 다른 스레드의 상태를 불러올 수 있습니다. 뒤의 일이 **문맥 교환(context switch)**입니다. 캐시에 있는 파일을 바로 읽고 같은 스레드로 돌아오는 경우처럼 시스템 콜을 해도 다른 작업에 CPU를 넘길 필요가 없는 경우가 있습니다.

가운데 `True` 네 줄도 눈여겨볼 만합니다. 부모와 자식은 PID가 달랐지만 마운트, PID, 네트워크 namespace가 각각 같았고 소속 cgroup도 같았습니다. 서로 다른 번호를 받으면서 같은 번호 체계를 쓴 셈입니다. 그럼 메모리도 같이 쓸까요?

<h2 id="memory">5. 같은 주소에 다른 값, 같은 파일에 하나의 읽기 위치</h2>

이번에는 파이프 대신 앞의 파일로 돌아갑니다. 부모가 `blue\n`을 쓰고 읽기 위치를 처음으로 돌린 뒤 점 다섯 개를 담은 버퍼를 하나 만듭니다. 그 뒤에야 `fork`를 합니다. 자식만 파일을 읽고 부모는 자식이 끝날 때까지 기다립니다. 두 쪽이 동시에 읽어서 순서가 뒤섞일 여지를 없앴습니다.

`os.read`는 새 바이트열을 돌려주므로 이번에는 `os.readv`에 미리 만든 버퍼 한 개를 넘겼습니다. `ctypes`로 찍는 주소도 Python 객체를 관리하는 부분이 아니라 실제 다섯 바이트가 시작하는 주소입니다.

```bash
python3 - <<'PY'
import ctypes
import os
from tempfile import TemporaryFile

def show(who):
    address = ctypes.addressof(ctypes.c_char.from_buffer(buf))
    print(who, os.getpid(), hex(address), bytes(buf), flush=True)

with TemporaryFile() as file:
    file.write(b'blue\n')
    file.seek(0)
    fd = file.fileno()
    buf = bytearray(b'.....')
    show('before')
    pid = os.fork()
    if pid == 0:
        count = os.readv(fd, [buf])
        show('child')
        os._exit(0 if count == 5 else 1)

    _, status = os.waitpid(pid, 0)
    assert status == 0
    show('parent')
    print('offset', os.lseek(fd, 0, os.SEEK_CUR))
    print('next', os.read(fd, 16))
    os.lseek(fd, 0, os.SEEK_SET)
    os.readv(fd, [buf])
    show('reread')
PY
```

```text
before 634584 0xffff9b7bb860 b'.....'
child 634605 0xffff9b7bb860 b'blue\n'
parent 634584 0xffff9b7bb860 b'.....'
offset 5
next b''
reread 634584 0xffff9b7bb860 b'blue\n'
```

주소가 끝까지 `0xffff9b7bb860`으로 같습니다. 자식이 분명히 그 주소에 `blue\n`을 받았는데도 자식이 종료한 다음 부모가 읽어 보니 점 다섯 개가 그대로였습니다. 반대로 부모가 파일을 읽으려고 보니 읽기 위치는 이미 5였습니다. 첫 번째 `read`는 빈 값이었고 위치를 처음으로 되돌려 다시 읽어서야 부모의 점도 바뀌었습니다.

<figure class="diagram linux-flow"><a href="/assets/eks-root-user-mode-fork.svg"><img src="/assets/eks-root-user-mode-fork.svg" alt="자식이 읽은 직후 부모와 자식의 같은 가상 주소에 서로 다른 버퍼 값이 있다. 양쪽 파일 디스크립터는 위치가 5인 열린 파일 하나를 함께 가리킨다."></a><figcaption>자식이 읽은 직후입니다. 부모의 버퍼에는 점 다섯 개가 그대로인데 읽기 위치는 5로 옮겨 갔습니다.</figcaption></figure>

### 주소가 같은데 값이 달라도 되는 이유

프로그램에 보이는 주소는 **가상 주소**입니다. CPU가 메모리를 읽을 때 그 숫자만 들고 곧장 메모리 칩의 위치를 찾으면 두 프로세스의 요구가 충돌합니다. Linux는 프로세스가 쓸 수 있는 주소 공간을 만들고, 그 안의 일정 크기 조각(페이지)을 실제 메모리의 어느 조각에 연결할지 표에 기록합니다. 이 표가 페이지 테이블입니다. 읽기나 쓰기를 허용하는 정보도 여기에 들어갑니다.

이번 환경의 기본 페이지 크기는 4,096바이트, 16진수로 `0x1000`입니다. 기본 페이지로 계산하면 출력에 나온 주소는 `0xffff9b7bb000`에서 시작하는 페이지 안에서 `0x860`만큼 들어간 곳입니다. 주소를 번역할 때 바뀌는 부분은 앞의 페이지이고, 그 안에서의 위치 `0x860`은 따라갑니다.

CPU의 **MMU**(메모리 관리 장치)가 현재 주소 공간에 맞춰 이 번역과 접근 권한 확인을 합니다. 최근 번역을 담는 TLB에 결과가 있으면 매번 표를 처음부터 읽을 필요도 없습니다. 다른 프로세스로 넘어가면 그 프로세스의 주소 공간을 기준으로 번역하므로 똑같이 끝이 `b860`인 주소를 사용해도 각자 자기 데이터를 찾습니다. 한 프로세스에 속한 여러 스레드는 보통 이 주소 공간을 함께 씁니다.

여기까지 오면 `readv`의 양쪽 끝을 연결할 수 있습니다. 자식이 커널에 넘긴 정보에는 fd 외에도 데이터를 받을 가상 주소와 길이가 들어 있습니다. 커널은 fd에서 읽을 파일과 위치를 찾고, 이 일반 파일을 버퍼 방식으로 읽으면서 페이지 캐시의 데이터를 자식의 사용자 공간으로 복사합니다. 복사할 때도 목적지 주소는 자식의 주소 공간에서 쓸 수 있어야 합니다. 파일을 읽을 권한이 있어도 잘못된 버퍼 주소를 주면 `EFAULT`가 돌아올 수 있습니다. 이번에는 다섯 바이트가 들어갔습니다.

### 복사 비용은 언제 드나

`fork`를 부를 때 메모리 전체를 당장 두 벌 만들면 큰 프로그램일수록 부담입니다. Linux는 부모와 자식이 같은 내용을 읽는 동안 사적인 메모리 페이지를 함께 가리킬 수 있게 해 두고, 한쪽이 쓰려 할 때 필요하면 그쪽에 별도 사본을 마련합니다. 이를 copy-on-write(COW)라고 합니다.

쓰기 권한을 잠시 막아 둔 페이지에 쓰기를 시도하면 CPU가 커널에 처리를 맡깁니다. 이런 사건을 페이지 폴트라고 부릅니다. 커널이 정상적인 COW 쓰기로 판단하면 필요한 매핑을 준비하고 명령을 이어갈 수 있습니다. 유효한 매핑이 없는 잘못된 주소라면 앱에 `SIGSEGV` 신호가 갈 수도 있습니다. 페이지 폴트가 났다고 매번 저장 장치를 읽거나 프로그램이 죽는 것은 아닙니다.

이 예에서는 Python이 버퍼 주변의 다른 데이터를 먼저 바꿨을 수도 있습니다. 별도 사본이 생긴 정확한 순간이나 물리 주소는 출력에 없습니다. 직접 확인한 사실은 **같은 가상 주소를 찍고도 자식의 쓰기가 부모의 버퍼 값을 바꾸지 않았다**는 데까지입니다.

### 파일 위치는 왜 따라왔나

`fork`는 부모의 파일 디스크립터 표도 자식에게 복사합니다. 복사된 각 칸이 가리키는 대상은 앞에서 만든 같은 open file description입니다. 자식이 5바이트를 읽으며 움직인 위치를 부모가 그대로 본 이유입니다. 자식이 끝나면서 자기 쪽 번호를 닫아도 부모 쪽 참조가 남아서 부모가 다시 읽을 수 있었습니다.

앞에서는 파일을 한 번 연 뒤 둘로 나눴습니다. 이제 순서를 바꿔, 두 프로그램을 먼저 시작하고 각자 열게 해 보겠습니다.

<h2 id="mount">6. 두 앱에서 같은 경로를 열어 봤습니다</h2>

한 디렉터리 안에 `A/color.txt`와 `B/color.txt`를 만들었습니다. A에는 `blue`, B에는 `gold`를 씁니다. 두 프로그램에 서로 다른 파일명을 넘기면 실험이 너무 간단해집니다. 두 쪽 모두 코드에 절대 경로 `/config/color.txt`를 직접 적고, 실행할 때 어느 디렉터리를 `/config`에 붙일지만 바꿨습니다.

Linux에서는 기존 디렉터리를 다른 경로에도 보이게 붙일 수 있습니다. 이를 bind mount라고 합니다. 그런데 노드 전체의 `/config`에 A를 붙인 뒤 그 위에 다시 B를 붙이면 둘 다 맨 위의 B를 보게 됩니다. 여기서 **mount namespace**가 필요합니다. 프로세스마다 어느 마운트 목록을 따라갈지 다르게 정할 수 있습니다.

`bwrap`이 실행할 앱을 위해 새 mount namespace를 만들고 `--ro-bind`가 지정한 디렉터리를 그 안에 읽기 전용으로 붙입니다. `/usr` 아래의 Python과 라이브러리는 양쪽에 같은 것을 붙였습니다. 출력 뒤의 `input()`은 부모가 두 줄을 다 받을 때까지 양쪽 프로세스를 살려 두기 위한 것입니다. 먼저 끝난 namespace 번호가 재사용되는 경우를 피했습니다.

```bash
python3 - <<'PY'
from pathlib import Path
from subprocess import Popen, PIPE
from tempfile import TemporaryDirectory

app = """
import os
import platform

fd = os.open('/config/color.txt', os.O_RDONLY)
data = os.read(fd, 16)
os.close(fd)
print(platform.release(), os.geteuid(), os.getpid(),
      os.readlink('/proc/self/ns/mnt'), fd,
      data.strip().upper().decode(), flush=True)
input()
"""

with TemporaryDirectory() as tmp:
    def start(name, color):
        directory = Path(tmp) / name
        directory.mkdir()
        (directory / 'color.txt').write_text(color + '\n')
        return Popen([
            'bwrap', '--ro-bind', '/usr', '/usr',
            '--symlink', 'usr/lib64', '/lib64',
            '--symlink', 'usr/lib', '/lib',
            '--proc', '/proc', '--dev', '/dev', '--chdir', '/',
            '--ro-bind', str(directory), '/config',
            '/usr/bin/python3', '-c', app
        ], stdin=PIPE, stdout=PIPE, text=True)

    with start('A', 'blue') as a, start('B', 'gold') as b:
        for proc in (a, b):
            print(proc.stdout.readline().strip())
        for proc in (a, b):
            proc.communicate('\n')
            assert proc.wait() == 0
PY
```

왼쪽부터 커널 릴리스, 유효 UID, PID, mount namespace, 파일 디스크립터, 앱이 출력한 값입니다. 긴 커널 버전까지 그대로 두었습니다.

```text
6.18.35-68.127.amzn2023.aarch64 1001 639702 mnt:[4026533210] 3 BLUE
6.18.35-68.127.amzn2023.aarch64 1001 639705 mnt:[4026533212] 3 GOLD
```

그림의 두 열을 위에서 아래로 따라가 보세요. 커널이 각 앱의 루트에서 출발해 `/config`에 닿는 순간, 따라갈 마운트가 갈립니다. 파일 안에는 소문자가 들어 있습니다. 줄바꿈을 떼고 대문자로 바꾼 건 앱의 `strip().upper()`입니다.

<figure class="diagram linux-flow">
<a href="/assets/eks-root-user-mode-mount.svg"><img src="/assets/eks-root-user-mode-mount.svg" alt="한 노드의 Linux 커널이 /config/color.txt를 앱 A에서는 A/color.txt로, 앱 B에서는 B/color.txt로 찾습니다. 각 앱은 자기 표의 3번으로 blue와 gold를 읽고 BLUE와 GOLD를 출력합니다."></a>
<figcaption>왼쪽 3번은 A가 연 파일을, 오른쪽 3번은 B가 연 파일을 가리킵니다.</figcaption>
</figure>

`/proc/self`의 `self`는 이 경로를 읽고 있는 프로세스 자신입니다. `ns/mnt`에서 얻은 대괄호 안 숫자가 달랐습니다. 4절의 부모와 자식은 이 항목이 같았습니다. 새 프로세스가 생겼다는 사실 하나만으로 파일이 다르게 보이는 게 아니라는 것을 두 결과에서 볼 수 있습니다.

5절에서는 부모가 먼저 연 파일을 자식이 물려받았습니다. 이번에는 A와 B가 각각 `open`을 호출했습니다. 두 표에서 우연히 같은 칸이 비어 있었고, 읽기 위치는 각자 따로 생겼습니다.

그렇다면 마운트 목록이 서로 다르면 꼭 다른 파일을 읽게 될까요? 위 코드에서 `--ro-bind` 뒤의 `str(directory)`를 `str(Path(tmp) / 'A')`로 바꿔 다시 실행했습니다. B도 A의 디렉터리를 보게 한 겁니다. 출력의 마지막 세 항목만 남겼습니다.

```text
mnt:[4026533265] 3 BLUE
mnt:[4026533270] 3 BLUE
```

두 앱의 마운트 목록은 여전히 따로였지만 이번에는 같은 파일을 읽었습니다. 지금까지 파일을 얻은 방법을 나란히 놓으면 읽기 위치까지 비교할 수 있습니다.

| 두 프로세스가 파일을 얻은 방법 | 파일 내용의 출처 | 읽기 위치 |
|---|---|---|
| 한 번 열고 `fork` | 같은 파일 | 공유, 5절에서 확인 |
| 같은 파일을 양쪽이 따로 열기 | 같은 파일 | 각각 0에서 시작, `open(2)`의 동작 |
| 서로 다른 디렉터리를 붙이고 따로 열기 | 서로 다른 파일 | 각자 첫 글자부터 읽음, 6절에서 확인 |

한편 `uname -r` 결과는 서로 다른 두 EC2에 같은 커널 버전을 설치해도 같습니다. 이번에 커널 하나를 썼다고 말할 수 있는 근거는 한 Linux에서 두 프로세스를 직접 만들고 디렉터리를 붙인 실행 방식에 있습니다.

<h2 id="pod">7. Pod 하나에 컨테이너가 두 개라면</h2>

이제 첫 장면의 주문 앱을 EKS에 올린다고 해 보겠습니다. EC2 인스턴스 두 대에 Amazon Linux를 부팅하면 각 인스턴스에 자기 Linux 커널이 올라옵니다. 그중 한 대에 주문 앱 Pod 두 개가 배치되면 해당 노드의 kubelet이 컨테이너 런타임에 실행을 요청합니다. 일반적인 containerd와 runc 구성에서는 이미지의 파일 시스템과 쓰기 계층, Pod에 지정한 볼륨을 준비하고, 필요한 namespace와 자원 제한을 설정해 노드에서 앱 프로세스를 시작합니다.

Ubuntu 기반 이미지를 쓰면 Ubuntu의 `/etc/os-release`와 명령, 라이브러리를 가져옵니다. 그 안에서 Python이 `read`를 호출하면 처리하는 쪽은 EC2에서 부팅한 Linux입니다. ConfigMap을 가져와 파일로 준비하는 단계에는 Kubernetes API가 관여하지만, 준비된 로컬 파일을 열 때마다 앱이 API 서버에 접속할 필요는 없습니다.

아래는 두 Pod 중 하나의 명세에서 설정을 붙이는 부분만 뽑은 예입니다. `orders-blue`라는 ConfigMap에 `color.txt` 키가 있고 그 값이 `blue`라고 가정했습니다. 다른 Pod에서는 `configMap.name`만 `orders-gold`로 바꾸고 그쪽 키에 `gold`를 둡니다.

```yaml
spec:
  containers:
    - name: orders
      image: python:3.12-slim
      command: ["python3", "-c"]
      args:
        - |
          from pathlib import Path
          print(Path("/config/color.txt").read_text().strip().upper())
      volumeMounts:
        - name: settings
          mountPath: /config
          readOnly: true
  volumes:
    - name: settings
      configMap:
        name: orders-blue
```

이 예에서 `settings`가 두 번 나옵니다. 컨테이너 쪽 `volumeMounts`에서 `/config`에 붙일 볼륨을 `settings`로 지정했습니다. 그 이름을 따라 아래쪽 `volumes`로 내려가면 실제 설정의 출처인 `orders-blue`가 나옵니다. kubelet이 그 안의 `color.txt` 키를 같은 이름의 파일로 준비합니다.

두 번째 Pod도 자기 명세 안에서 `settings`라는 이름을 쓸 수 있습니다. 거기서는 이 이름이 `orders-gold`로 이어집니다. 6절에서 A와 B 중 어느 디렉터리를 붙일지 고른 자리에 두 ConfigMap을 대입하면 됩니다. 두 경우 모두 예제 코드는 한 줄을 읽어 출력하고 종료합니다.

이미지에 이미 `/config/defaults.json`이 들어 있었다면 어떻게 될까요? `/config`를 통째로 마운트하면 그 위치에서 보이는 디렉터리가 바뀝니다. 볼륨에 `defaults.json`이 없으면 이미지에 넣어 둔 파일도 그 경로로는 찾지 못합니다. 빌드한 이미지에서 파일을 분명히 확인했는데 Pod에서만 사라졌다면 이런 경우입니다.

### 같은 Pod에서 localhost는 되는데 파일은 안 보일 때

[Istio on EKS에서 비교한 sidecar 모드](/istio-on-eks/#arch)처럼 앱 옆에 프록시 컨테이너가 하나 더 있다고 해 보겠습니다. 프록시가 `localhost`로 앱 포트에 연결할 수 있으니 앱의 설정 파일도 읽을 수 있을 것 같습니다. Linux에서는 이 두 가지를 따로 정합니다.

| 어떤 정보가 보이나 | 일반적인 Pod에서의 범위 |
|---|---|
| network namespace의 인터페이스, IP, 포트 | 같은 Pod의 컨테이너가 공유합니다. 같은 주소와 포트에 두 서버가 동시에 바인딩하려 하면 충돌할 수 있습니다. |
| mount namespace의 마운트 목록 | 컨테이너마다 자기 이미지와 `volumeMounts`를 봅니다. 같은 볼륨을 다른 경로에 붙일 수도 있습니다. |
| PID namespace의 프로세스 번호 | 기본적으로 컨테이너별로 나뉩니다. Pod의 `shareProcessNamespace: true`로 함께 볼 수 있습니다. |
| user namespace의 사용자 번호 매핑 | 별도 매핑을 구성하면 컨테이너 안의 UID와 노드에서 보이는 UID가 다를 수 있습니다. `runAsUser`만 지정해서 매핑이 생기지는 않습니다. |

두 컨테이너가 같은 Pod에 속해도 프록시에서만 파일을 못 찾는다면 위 예의 `volumes`보다 한 단계 더 내려가 프록시 쪽 `volumeMounts`를 봐야 합니다. 반대로 이 둘이 `localhost`를 공유하므로 같은 포트에 서버를 두 개 올릴 때는 어느 쪽이 먼저 사용했는지가 중요합니다. Kubernetes의 `metadata.namespace`를 바꿔 API 객체를 다른 팀의 공간으로 옮기는 일과도 구별해야 합니다. 그 필드는 클러스터 안에서 객체 이름을 구분하는 데 쓰입니다.

<h2 id="resources">8. CPU와 메모리 한도는 어디에 걸리나</h2>

4절에서 파이프에 데이터가 없을 때 자식은 CPU를 기다리는 줄에서 빠졌습니다. 그와 반대로 두 주문 앱이 모두 쉴 새 없이 대문자 변환을 한다면 어떨까요? 각자 자기 파일만 보고 상대방 PID를 볼 수 없어도 CPU 차례를 놓고는 경쟁합니다.

Linux는 프로세스들을 계층적으로 묶어서 사용량을 세고 자원 배분을 조절합니다. 이 묶음이 **control group(cgroup)**입니다. 앞서 `/proc`에서 비교한 `cgroup` 파일은 어느 그룹에 속해 있는지 보여 줍니다. 부모와 자식이 같은 그룹에 있었다고 해서 둘의 사용량이나 현재 남은 예산까지 같은 값으로 측정한 것은 아닙니다.

주문 앱 컨테이너에 아래 값을 준다고 가정하겠습니다.

```yaml
resources:
  requests:
    cpu: 100m
    memory: 64Mi
  limits:
    cpu: 500m
    memory: 128Mi
```

먼저 Kubernetes 스케줄러가 Pod를 어느 노드에 둘지 고를 때 요청량(requests)을 반영합니다. 이미 노드에 올라간 뒤 어느 스레드를 당장 실행할지는 4절에서 본 Linux 스케줄러가 정합니다. CPU 요청량은 경합이 있을 때 실행 시간을 나누는 상대 가중치에도 쓰입니다.

CPU 한도 `500m`은 CPU 한 개의 절반에 해당하는 시간 예산입니다. 예를 들어 cgroup v2에서 `cpu.max`가 `50000 100000`이면 100ms 구간에 그룹 전체가 쓸 수 있는 시간이 50ms입니다. 두 스레드가 서로 다른 CPU에서 25ms씩 동시에 실행해도 그만큼을 다 씁니다. 더 할 일이 있어도 다음 구간까지 실행이 제한될 수 있습니다. 이때 `cpu.stat`의 `nr_throttled` 증가량을 같은 구간의 지연과 대조해 볼 수 있습니다. 4절처럼 입력이 오기를 기다리는 시간과는 원인이 다릅니다.

메모리 한도 `128Mi`를 앞서 출력한 가상 주소와 비교하면 숫자가 맞지 않습니다. 주소는 버퍼가 있는 위치이고 메모리 한도는 그룹에 청구되는 사용량에 걸립니다. cgroup v2의 `memory.current`에는 앱의 사적인 메모리 외에 해당 그룹에 청구된 파일 캐시 등도 들어갑니다. 한도에 이르면 커널이 다시 읽어 올 수 있는 캐시 등을 회수하려고 합니다. 그래도 공간을 확보하지 못하면 그룹 안의 프로세스가 OOM으로 종료될 수 있습니다. Pod의 종료 이유와 `memory.events`의 `oom_kill` 증가를 함께 보는 이유입니다.

<div class="callout"><strong>두 종류의 격리가 만나는 곳</strong>앱 B가 앱 A의 버퍼 주소를 알아도 B의 주소 공간에서 그 숫자를 읽으면 B의 매핑을 따라갑니다. 그런데 A가 메모리를 많이 쓰면 같은 노드에서 B가 쓰던 파일 캐시가 밀려날 수 있습니다. 접근할 수 있는 메모리와 노드 전체에 여유가 있는 메모리는 별개의 문제입니다.</div>

<h2 id="security">9. 설정 파일이 안 읽힐 때 EKS에서 확인할 것</h2>

첫 번째 실험에서는 읽기 비트 하나를 없앴고 기록에서 `EACCES`를 봤습니다. 운영 Pod에서 같은 메시지가 보일 때는 확인할 조건이 더 있습니다. 예를 들어 다음은 주문 앱 컨테이너의 실행 조건입니다.

```yaml
securityContext:
  runAsUser: 1000
  runAsGroup: 1000
  allowPrivilegeEscalation: false
  capabilities:
    drop: ["ALL"]
  seccompProfile:
    type: RuntimeDefault
```

### 경로를 찾았는데도 열 수 없는 경우

볼륨에 놓인 파일이 UID 0, GID 1000 소유라고 해 보겠습니다. 상위 디렉터리를 모두 통과할 수 있고 추가 ACL이나 다른 제한이 없다고 가정합니다. 모드가 `0400`이면 UID 1000인 앱은 소유자가 아니고, 일치하는 그룹 칸에 읽기 권한도 없습니다. `0440`이면 그룹 칸에 읽기 권한이 생겨 같은 앱이 열 수 있습니다. 파일 모드만 같아도 그룹이 다르면 결과가 달라지므로 실제로 마운트된 파일의 숫자 소유자와 프로세스의 보조 그룹까지 봅니다.

Linux는 전통적인 root 권한을 기능별로 잘게 나눠 **capability**로 관리합니다. 예를 들어 `CAP_DAC_READ_SEARCH`는 일반 파일 읽기와 디렉터리 읽기·검색 권한 검사의 일부를 건너뛸 수 있게 합니다. 위 예에서는 시작할 때 capability를 모두 내려놓습니다. UID만 보고 이런 권한의 유무까지 알 수는 없습니다. `allowPrivilegeEscalation: false`는 새 프로그램을 실행하면서 추가 권한을 얻는 일을 제한합니다. 기존 파일의 소유자나 모드를 바꾸는 설정은 아닙니다.

### 시스템 콜 자체와 그 대상에 적용되는 정책

**seccomp** 필터는 시스템 콜 번호와 인수 값 등을 기준으로 요청을 처리할지 정합니다. 예를 들어 `openat` 호출을 제한한다면 일반 파일 권한을 검사하기 전에 오류가 돌아올 수 있습니다. 경로 문자열을 가리키는 포인터는 숫자 인수로 전달됩니다. 일반 seccomp 필터가 그 포인터를 따라가서 `/config/color.txt`라는 문자열을 검사하는 방식은 아닙니다. `RuntimeDefault`는 해당 노드의 런타임이 제공하는 기본 프로필을 쓰므로 실제 규칙은 런타임과 버전에 따라 확인해야 합니다.

또 커널에는 파일을 열거나 사용하는 시점 등에 보안 정책을 적용하는 지점이 있습니다. **Linux Security Modules(LSM)**라는 틀을 통해 SELinux나 AppArmor 같은 모듈이 여기에 참여합니다. SELinux가 적용된 노드라면 프로세스와 파일의 보안 레이블 조합에 따라, AppArmor라면 적용된 프로필의 경로 규칙 등에 따라 읽기가 제한될 수 있습니다. 앞의 `chmod` 실험을 모든 정책 변경과 모든 파일 시스템에 그대로 적용하기 어려운 이유입니다.

| 앱에서 본 현상 | 먼저 맞춰 볼 정보 |
|---|---|
| 같은 이미지인데 다른 색을 출력 | 실제 Pod의 ConfigMap 이름·키, 컨테이너별 마운트 경로, 앱이 파일을 다시 여는 시점 |
| `openat`에서 `ENOENT` | 해당 컨테이너에서 보이는 디렉터리, 볼륨이 가린 이미지 파일, 심볼릭 링크 대상 |
| `openat`에서 `EACCES` 또는 `EPERM` | 실행 UID·그룹, 경로 각 단계의 모드, capability, 적용된 보안 프로필과 거부 기록 |
| 읽기에 성공했는데 응답이 늦음 | 입력 대기, CPU 제한 시간, 메모리 압박과 실제 저장 장치 I/O를 같은 시간대에 비교 |
| S3 요청에서 `AccessDenied` | SDK가 사용한 AWS 역할과 객체에 적용되는 정책 |

마지막으로 주문 앱이 계속 떠 있는 경우를 생각해 보겠습니다. 설정을 바꿨는데 재시작한 Pod만 새 색을 출력합니다. ConfigMap 볼륨의 갱신이 노드에 반영되기까지 시간이 걸릴 수 있습니다. 반영이 끝나도 앱이 시작할 때 한 번 읽어 둔 다섯 바이트는 그대로입니다. 경로가 새 파일로 교체됐다면 열어 둔 fd도 예전 파일을 계속 가리킬 수 있습니다. `subPath`로 붙인 ConfigMap 파일은 자동 갱신도 받지 않습니다. 이때는 **같은 컨테이너에서 지금 그 경로를 새로 열었을 때의 값**과 **이미 떠 있는 앱이 응답하는 값**을 각각 비교하면 어느 쪽을 더 봐야 할지 좁힐 수 있습니다.

설정의 출처를 S3로 옮겨 SDK로 직접 읽는다면 네트워크 패킷을 보내는 데는 여전히 노드 커널이 관여합니다. 객체를 내줄지는 AWS가 서명에 쓰인 자격 증명과 정책으로 판단합니다. 이전에 주문 앱 세 벌을 같은 노드에서 돌리고 노드 역할의 S3 권한을 거뒀을 때 한 벌에서만 거부가 나타난 과정은 [IRSA와 EKS Pod Identity 비교 실험](/eks-workload-identity-migration/#demo)에 따로 정리했습니다.

<h2 id="limits">10. 이번 시험의 한계와 참고 자료</h2>

처음의 주문 앱에서 운영용 설정을 고른 곳은 어디였을까요? **각 Pod가 `/config`에 붙일 볼륨의 출처를 정한 곳**입니다. 운영용 Pod에는 `orders-blue`가, 시험용 Pod에는 `orders-gold`가 연결됩니다. 같은 노드의 커널은 파일을 열어 달라는 프로세스의 마운트를 따라가므로 같은 경로로도 서로 다른 파일을 찾습니다.

로컬에서 본 `3 BLUE`와 `3 GOLD`를 다시 읽어 보면, 3은 각 앱이 파일을 연 뒤에 받은 번호입니다. 두 앱에 A 디렉터리를 붙였더니 그 번호는 그대로인데 출력만 둘 다 `BLUE`로 바뀌었습니다. 그래서 운영용 색이 시험용 Pod에 보이면 저는 그 컨테이너의 `mountPath`부터 볼륨 이름을 따라가 마지막에 적힌 `configMap.name`을 확인합니다.

- **로컬 Linux 한 환경에서의 동작 확인입니다.** PID, namespace 번호, 가상 주소, fd와 대기 상태를 읽는 타이밍은 실행마다 달라질 수 있습니다. 경과 시간이나 격리에 드는 비용은 측정하지 않았습니다.
- **마운트 실험은 디렉터리 두 개만 바꿨습니다.** kubelet의 ConfigMap 갱신, 컨테이너 이미지 계층, CNI 설정, 실제 Pod별 cgroup과 보안 프로필은 재현하지 않았습니다.
- **CPU와 메모리 설명에는 관찰 범위가 있습니다.** 시스템 콜의 인수와 결과, 프로세스 상태와 버퍼 값은 확인했습니다. CPU 특권 레지스터, 문맥 교환 시점, 물리 페이지와 COW 발생 시점, CPU 제한과 OOM은 측정하지 않았습니다.
- **실행 환경에 따라 커널을 공유하는 범위가 달라집니다.** 여기서 다룬 범위는 일반 Linux EC2 워커의 프로세스 기반 컨테이너입니다. Fargate나 Pod별 가상 머신을 두는 런타임은 별도 구조입니다.

### 참고 자료

- 시스템 콜 진입과 경로 탐색 — [Linux Entry/exit handling](https://docs.kernel.org/core-api/entry.html), [path_resolution(7)](https://man7.org/linux/man-pages/man7/path_resolution.7.html), [open(2)](https://man7.org/linux/man-pages/man2/open.2.html), [read(2)](https://man7.org/linux/man-pages/man2/read.2.html)
- 파일과 메모리의 상속 — [fork(2)](https://man7.org/linux/man-pages/man2/fork.2.html), [pipe(7)](https://man7.org/linux/man-pages/man7/pipe.7.html), [Linux Page Tables](https://docs.kernel.org/mm/page_tables.html), [proc_pid_stat(5)](https://man7.org/linux/man-pages/man5/proc_pid_stat.5.html)
- 격리와 자원 관리 — [mount_namespaces(7)](https://man7.org/linux/man-pages/man7/mount_namespaces.7.html), [bubblewrap](https://github.com/containers/bubblewrap), [Control Group v2](https://docs.kernel.org/admin-guide/cgroup-v2.html), [Kubernetes Resource Management](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)
- Pod의 공유 범위와 설정 갱신 — [Pods](https://kubernetes.io/docs/concepts/workloads/pods/), [Share Process Namespace](https://kubernetes.io/docs/tasks/configure-pod-container/share-process-namespace/), [ConfigMaps](https://kubernetes.io/docs/concepts/configuration/configmap/), [Amazon EKS Pod Identity의 보안 고려 사항](https://docs.aws.amazon.com/eks/latest/userguide/pod-identities.html)
- 권한과 보안 프로필 — [capabilities(7)](https://man7.org/linux/man-pages/man7/capabilities.7.html), [Seccomp BPF](https://docs.kernel.org/userspace-api/seccomp_filter.html), [Linux Security Modules](https://docs.kernel.org/security/lsm.html), [Kubernetes Linux kernel security constraints](https://kubernetes.io/docs/concepts/security/linux-kernel-security-constraints/), [Security Context](https://kubernetes.io/docs/tasks/configure-pod-container/security-context/)
