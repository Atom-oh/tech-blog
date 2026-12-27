---
title: "S3 버킷을 폴더로 쓰는 EC2와 Lambda, 저장 뒤의 1분"
date: 2026-12-26
updated: 2026-12-27
order: 17
description: "S3 버킷을 폴더처럼 쓰는 S3 Files로 저장한 파일은 언제 S3에 나타날까요? 큰 파일도 폴더에서 읽으면 빠를까요? 서울 리전의 EC2와 Lambda에서 읽기, 보이기까지의 시간, 함께 고친 파일에 남는 내용, 요금을 쟀습니다."
tags: aws, s3, lambda, ec2, storage, reinvent
---

# S3 버킷을 폴더로 쓰는 EC2와 Lambda, 저장 뒤의 1분

<p class="lead">S3 Files로 마운트한 폴더에 저장한 파일은 먼저 <strong>고성능 저장소</strong>에 들어가고, 고치기를 멈춘 지 60초가 지나야 <strong>S3 버킷</strong>에 객체로 올라갑니다. 읽기도 크기에 따라 갈려서 작은 파일은 고성능 저장소에서, 큰 파일은 S3에서 바로 옵니다. 저장한 파일은 다른 서버와 S3에 언제 보일까요? 큰 파일도 폴더로 읽으면 빠를까요? 2026년 12월 26일 서울 리전의 EC2와 Lambda에서 쟀습니다.</p>

<div class="callout"><strong>먼저 결론</strong><b>파일 크기</b>: 128KiB까지는 두 번째부터 S3에서 내려받기보다 2배쯤 빨랐습니다. 그보다 크면 기본 설정에서는 폴더로 읽어도 S3에서 오고(128KiB와 1MB 사이는 문서 기준), 1MiB 안팎을 하나씩 읽으면 폴더가 오히려 느릴 수 있습니다. <b>보이기까지의 시간</b>: 이미 있던 파일을 고치면 다른 서버의 폴더에는 약 0.01초, S3에서 폴더로는 보통 1~2초, 폴더에서 S3로는 <b>고치기를 멈추고 약 1분</b>입니다. 서버 두 대가 같은 파일을 잠그지 않고 고칠 때, 먼저 저장한 내용이 S3로 나가기 전(약 1분 안)에 덮이면 <b>어디에도 남지 않았습니다.</b> 내 일에 맞는지는 <a href="#choose">7장의 표</a>에서, 직접 해 보려면 <a href="#try">8장</a>에서 시작하세요.</div>

<nav class="toc" markdown="1">

**목차**

1. [고성능 저장소와 S3 버킷](#shelf)
2. [큰 파일도 고성능 저장소에서 올까](#read)
3. [저장한 뒤 남에게 보이기까지](#visible)
4. [함께 고치면 사라지는 파일](#conflict)
5. [Lambda에서 1GiB 파일 읽기](#lambda)
6. [작은 파일의 요금](#price)
7. [내 일에 맞는 방법](#choose)
8. [직접 해 보기](#try)
9. [측정 범위와 비용](#scope)
10. [참고 자료](#refs)

</nav>

<h2 id="shelf">1. 고성능 저장소와 S3 버킷</h2>

먼저 이 글에 나오는 말입니다.

- **S3**: 파일을 객체 하나로 통째로 저장하고 HTTP 요청으로 주고받는 저장소. 객체를 담는 단위를 **버킷**이라고 부릅니다
- **마운트**: 다른 곳의 저장소를 내 서버의 폴더처럼 붙이는 일. 붙인 뒤에는 `cat`, `cp`, `open()`을 그대로 씁니다
- **S3 Files**: S3 버킷을 폴더로 마운트하게 해 주는 AWS 서비스
- **S3 API**: 프로그램이 S3에 직접 요청해 파일을 주고받는 방법. 내려받기 요청은 **GET**, 올리기 요청은 **PUT**입니다
- **EC2, Lambda**: 빌려 쓰는 서버, 그리고 부를 때만 잠깐 실행되는 코드. Lambda가 코드를 돌리려고 띄우는 작은 공간을 **실행 환경**이라고 합니다
- **역할과 정책**: 역할은 서버나 함수에 맡기는 자격이고, 정책은 그 자격으로 무엇을 해도 되는지 적은 목록입니다
- **마운트 도우미**: 폴더를 붙이고 S3와의 연결을 맡는 AWS의 프로그램
- **EFS**: 여러 서버가 함께 쓰는 AWS의 공유 폴더 서비스
- **CloudWatch**: AWS 서비스의 사용량을 숫자(지표)로 모아 보여 주는 서비스
- **버전**: S3가 같은 이름의 파일이 바뀔 때마다 남기는 이전 내용. S3 Files를 쓰려면 이 기능을 꼭 켜야 합니다
- **KiB, MiB, GiB**: 1,024배씩 커지는 크기. 1MiB는 1,048,576바이트입니다
- **중앙값**: 여러 번 잰 값을 크기 순서로 세웠을 때 가운데 값

프로그램은 대개 폴더에 있는 파일을 다룹니다. S3에 있는 파일을 쓰려면 내려받고, 고치고, 다시 올리는 코드가 필요했습니다. S3 Files는 마운트한 폴더와 버킷 사이에 **고성능 저장소**(high-performance storage)를 둡니다. 쓰기와 작은 파일의 읽기는 이 저장소가 맡고, 버킷과의 차이는 S3 Files가 양쪽으로 동기화합니다.

<figure class="diagram" id="fig-shelf">
  <a href="/assets/s3files-shelf.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/s3files-shelf-mobile.svg" width="360" height="514">
    <img class="s3files-figure" src="/assets/s3files-shelf.svg" width="960" height="404" loading="lazy" alt="EC2와 Lambda는 마운트한 폴더로 S3 Files의 고성능 저장소에 저장하고 작은 파일을 읽는다. 고성능 저장소의 새 파일은 고치기를 멈추고 60초 뒤에 S3 버킷으로 복사된다. S3 버킷에서 바뀐 것은 보통 1~2초 뒤 폴더에 보인다. 1MiB 이상을 읽을 때는 고성능 저장소를 거치지 않고 S3 버킷에서 바로 온다.">
  </picture></a>
  <figcaption>쓰기는 고성능 저장소에 먼저 들어가고, 멈춘 뒤 60초가 지나면 S3 버킷으로 복사됩니다. 큰 파일은 S3 버킷에서 바로 가져옵니다. <a href="/assets/s3files-shelf.svg">데스크톱 그림 확대</a> · <a href="/assets/s3files-shelf-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

```bash
# 파일 시스템 이름은 예시
mount -t s3files fs-0123456789abcdef0:/ /mnt/s3files
# 1분쯤 뒤 S3에 demo/memo.txt가 생긴다
echo "우유 2개" > /mnt/s3files/demo/memo.txt
```

이 기능은 [2026년 4월 7일 정식 출시](https://aws.amazon.com/about-aws/whats-new/2026/04/amazon-s3-files/)됐고, [Lambda에서는 4월 21일부터](https://aws.amazon.com/about-aws/whats-new/2026/04/aws-lambda-amazon-s3/) 쓸 수 있습니다. 서울에서도 됩니다(아래 실험이 모두 서울입니다). re:Invent 2026의 [STG303 발표](https://youtu.be/xH2zxbHAUxw)는 "S3 버킷이 계속 데이터의 원본"이라고 소개했습니다. 버킷의 객체가 기준이고 고성능 저장소는 최근에 다룬 파일의 사본과 아직 내보내지 않은 수정을 담는다는 뜻입니다. 그래서 폴더의 수정이 S3로 나가기 전에 S3에서도 같은 파일을 고치면 S3 쪽이 남습니다. 4장에서 직접 확인합니다.

### 마운트한 폴더와 S3 사이의 층

`mount -t s3files`를 실행하면 네 가지가 동작합니다([마운트 문서](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-mounting.html)). 프로그램의 `read()`는 위에서 아래로 내려갑니다.

| 층 | 하는 일 |
|---|---|
| 리눅스의 페이지 캐시, dentry·inode 캐시 | 이미 읽은 내용과 이름을 서버의 메모리에서 답함 |
| 커널의 NFS 클라이언트 | 없으면 NFS 4.2 요청으로 바꿔 `127.0.0.1`로 보냄 |
| `efs-proxy`(마운트 도우미가 띄움) | TLS 1.2로 감싸고 IAM으로 인증해 마운트 대상으로 보내거나, S3에서 바로 읽음 |
| 고성능 저장소 또는 S3 버킷 | 데이터를 돌려줌 |

`efs-proxy`가 종료되면 커널의 연결 대상이 없어지므로 `amazon-efs-mount-watchdog`이 상태를 지켜봅니다. 암호화와 IAM 인증은 끌 수 없습니다. 측정한 서버의 마운트 옵션 중 중요한 것만 옮기면 이렇습니다([원본](/assets/data/s3-files-mount/measured/health.txt)).

```text
/mnt/s3files from 127.0.0.1:/
 … vers=4.2,rsize=1048576,wsize=1048576, … hard, … proto=tcp,port=20771,timeo=600,retrans=2, … local_lock=none …
```

- **`rsize`와 `wsize`가 1MiB**: 요청 하나로 주고받는 최대 크기입니다. S3에서 바로 읽는 경계도 1MiB입니다.
- **`hard`**: 답이 없으면 오류를 내지 않고 [끝없이 다시 보냅니다](https://man7.org/linux/man-pages/man5/nfs.5.html). 연결이 끊기면 `read()`가 실패하는 것이 아니라 **멈춥니다.** 파일을 읽는 쪽에 제한 시간이 따로 없으면 요청이 쌓입니다. 짧게 끊는 `soft`는 오류가 드러나지 않은 채 데이터가 손상될 수 있다고 문서가 경고합니다.
- **`vers=4.2`와 `local_lock=none`**: NFS 4는 파일 잠금이 프로토콜 안에 들어 있어 저장소가 잠금을 관리합니다. 4장에서 `flock`이 서버 두 대 사이에 통한 까닭입니다. `local_lock=none`은 잠금을 이 서버 안에서만 처리하지 않는다는 표시입니다. 문서에서는 NFS 2와 3에만 쓰는 옵션이라, 4.2로 마운트한 여기서는 결과를 바꾸는 설정이 아닙니다.

<h2 id="read">2. 큰 파일도 고성능 저장소에서 올까</h2>

S3에 파일을 올려 두고 EC2 서버의 폴더에서 읽었습니다. 아무도 연 적 없는 새 폴더의 첫 읽기, 30초 이상 지난 두 번째 읽기, 같은 파일을 S3에서 직접 내려받기를 20번씩 견줬습니다.

<figure class="diagram" id="fig-read">
  <a href="/assets/s3files-read.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/s3files-read-mobile.svg" width="360" height="706">
    <img class="s3files-figure" src="/assets/s3files-read.svg" width="960" height="490" loading="lazy" alt="중앙값 20회. 64KiB: 새 폴더의 첫 읽기 218밀리초, 두 번째 읽기 12.5밀리초, S3에서 내려받기 28밀리초. 128KiB: 새 폴더의 첫 읽기 220밀리초, 두 번째 읽기 14.2밀리초, S3에서 내려받기 28밀리초. 1MiB: 새 폴더의 첫 읽기 182밀리초, 두 번째 읽기 84밀리초, S3에서 내려받기 36밀리초. 100MiB: 새 폴더의 첫 읽기 485밀리초, 두 번째 읽기 387밀리초, S3에서 내려받기 1.05초, S3, 동시에 10개 335밀리초. 두 번째 읽기는 128KiB까지 고성능 저장소에서, 1MiB부터는 S3에서 왔다.">
  </picture></a>
  <figcaption>막대는 칸 안에서만 비교하세요. S3에서 내려받기는 미리 맺어 둔 연결로 요청 하나를 보낸 시간입니다. <a href="/assets/s3files-read.svg">데스크톱 그림 확대</a> · <a href="/assets/s3files-read-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**작은 파일은 두 번째 읽기부터 고성능 저장소가 빠릅니다.** 64KiB 파일의 첫 읽기는 218밀리초로, S3에서 내려받기(28밀리초)보다 오히려 느렸습니다. 폴더를 처음 열 때 그 폴더의 작은 파일들을 S3에서 고성능 저장소로 가져오기 때문입니다. 두 번째는 12.5밀리초였습니다. 미리 `ls`로 폴더를 열어 두면 첫 읽기도 12.5밀리초였습니다.

**큰 파일은 고성능 저장소를 거치지 않습니다.** 1MiB와 100MiB는 첫 번째도 두 번째도 S3에서 왔습니다.

**1MiB 파일 하나는 폴더가 더 느렸습니다.** 폴더에서 두 번째로 읽어도 84밀리초로, S3에서 내려받기(36밀리초)의 두 배가 넘었습니다. 첫 읽기 182밀리초보다 준 것은 폴더를 처음 여는 시간이 빠졌기 때문입니다. `ls`로 먼저 열어 두면 첫 번째 80밀리초, 두 번째 89밀리초로 비슷했습니다. 늘 켜 둔 프로그램처럼 서버가 파일의 위치를 기억하고 있으면 39밀리초로, 내려받기와 거의 같았습니다.

100MiB는 `ls`로 폴더를 열어 두면 첫 읽기 384밀리초, 두 번째 402밀리초로 **차이가 없었습니다.** 그래도 요청 하나로 내려받기(1.05초)보다 빠른 것은 여러 조각을 동시에 가져오기 때문입니다. 내려받는 쪽도 동시에 10개씩 받게 하면 335밀리초로 비슷했습니다. 폴더의 장점은 속도가 아니라 **그런 코드를 짜지 않아도 되는 것**입니다.

경계도 확인했습니다. 131,072바이트(딱 128KiB)는 고성능 저장소에서, 1,000,000바이트는 S3에서 왔습니다. 그 사이 크기는 재지 않았지만, 문서가 말하는 기본 경계인 128KiB와 맞습니다. 이 경계는 바꿀 수 있습니다. 200MiB까지 끌어오게 설정한 폴더에서는 1,000,000바이트의 두 번째 읽기가 82밀리초에서 23밀리초로 줄었습니다. 하지만 1MiB 이상을 처음부터 끝까지 읽으면 그 폴더에서도 S3에서 왔습니다.

큰 파일에서 **조금씩 띄엄띄엄** 읽을 때는 이 설정의 효과가 컸습니다. 100MiB 파일의 아무 자리에서 4KiB를 읽는 데 기본 폴더는 25밀리초, S3에 그 부분만 요청하면 29밀리초, 끌어온 폴더는 **3.8밀리초**였습니다(100번씩). 대신 큰 파일을 끌어올 때는 쓰기 요금(GB당 0.07달러)이, 두는 동안에는 저장 요금이 더 붙습니다.

### 읽기가 갈리는 조건

읽기 경로는 두 번 정해집니다. 폴더를 처음 열 때 **무엇을 고성능 저장소로 끌어올지**, 그리고 읽을 때마다 **어디서 가져올지**입니다. 앞의 것은 파일 시스템의 설정입니다. 실험의 [템플릿](/assets/data/s3-files-mount/template.yaml)에 적은 규칙입니다.

```yaml
ImportDataRules:      # 첫 줄이 기본값. tuned/ 아래만 200MiB 미만을 모두 끌어온다
  - {Prefix: "", Trigger: ON_DIRECTORY_FIRST_ACCESS, SizeLessThan: 131072}
  - {Prefix: "tuned/", Trigger: ON_DIRECTORY_FIRST_ACCESS, SizeLessThan: 209715200}
ExpirationDataRules: [{DaysAfterLastAccess: 1}]
```

`ON_DIRECTORY_FIRST_ACCESS`가 64KiB의 첫 읽기 218밀리초를 설명합니다. 파일을 열기 전에 그 폴더의 작은 파일을 끌어오는 일이 먼저 시작됩니다. 설정의 이름은 "미만(`SizeLessThan`)"인데 딱 131,072바이트도 20번 모두 고성능 저장소에서 왔습니다. 경계에 걸친 크기라면 문구를 믿지 말고 재 보세요. 만료는 실험에서만 1일이고 기본값은 30일입니다.

읽을 때의 규칙은 이렇습니다([성능 문서](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-performance.html), [문제 해결 문서](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-troubleshooting.html)).

1. 폴더에서 고쳤고 아직 S3로 나가지 않은 파일이면 크기와 상관없이 **파일 시스템**에서 읽습니다. S3에 있는 것은 옛 내용이기 때문입니다.
2. 고성능 저장소에 없으면 **S3**에서 읽습니다.
3. 있더라도 한 번에 1MiB 이상을 읽으면 **S3**에서 읽습니다.

3번이 "200MiB까지 끌어와도 통째로 읽으면 S3에서 온" 까닭입니다. 기준은 파일의 크기가 아니라 **읽기 요청의 크기**입니다. 그래서 같은 100MiB 파일이라도 4KiB씩 띄엄띄엄 읽으면 끌어온 사본을 씁니다. 끌어오기의 값어치는 파일이 얼마나 큰지가 아니라 어떻게 읽는지로 정하세요.

### 재기 전에 비운 것

리눅스는 한번 읽은 파일을 메모리에 남겨 둡니다(페이지 캐시). 파일의 이름과 위치, 크기 같은 정보도 따로 기억합니다(dentry와 inode 캐시). 이것들을 비우지 않고 두 번째 읽기를 재면 고성능 저장소가 아니라 **서버의 메모리**를 재게 됩니다.

```bash
# 읽기 전마다 페이지 캐시와 dentry·inode 캐시를 비운다
sync; echo 3 > /proc/sys/vm/drop_caches
```

비우지 않으면 100MiB도 9밀리초였습니다. 비운 값의 40분의 1입니다. 그래서 위의 값은 모두 비우고 쟀고, 받은 바이트가 고성능 저장소와 S3 중 어디서 왔는지도 네트워크에서 따로 세어 확인했습니다. 다만 dentry와 inode 캐시까지 비우면 폴더를 다시 찾아가는 시간이 더해집니다. 늘 켜져 있는 프로그램처럼 이 캐시가 남아 있을 때는 더 빨랐습니다. 64KiB 3.2밀리초, 1MiB 39밀리초, 100MiB 219밀리초입니다. 메모리에 남은 파일이 궁금하다면 [리눅스가 파일을 읽는 과정](/linux-file-read/)에서 이어집니다.

바이트의 출처는 서버의 `nftables`로 셌습니다. NFS(2049번 포트)에서 온 것과 S3의 주소(443번 포트)에서 온 것을 따로 세는 규칙입니다.

```text
iifname != "lo" tcp sport 2049 counter
ip saddr { S3의 주소 목록 } tcp sport 443 counter
```

주소 목록은 AWS의 관리형 프리픽스 목록에서 받아 넣습니다([common.py](/assets/data/s3-files-mount/scripts/host/common.py)). `lo`를 빼는 것은 커널과 `efs-proxy`가 주고받은 양까지 두 번 세지 않으려는 것입니다. 64KiB를 읽으면 NFS 쪽이 69,472바이트, 100MiB를 읽으면 S3 쪽이 105,644,025바이트 늘었습니다(각각 첫 시행). 파일 크기의 90% 이상이 한쪽에서 오면 그쪽에서 왔다고 판정했고, 시간만 보고 짐작하지 않았습니다.

값은 크기마다 20번의 중앙값입니다. 흩어진 정도도 봐야 합니다.

| 읽기 | 중앙값 | 최소~최대 |
|---|---|---|
| 64KiB, 첫 읽기 | 218ms | 216~221ms |
| 64KiB, 두 번째 | 12.5ms | 11.5~18.5ms |
| 1MiB, 두 번째 | 84ms | 69~104ms |
| 1MiB, S3에서 내려받기 | 36ms | 29~43ms |
| 100MiB, 두 번째 | 387ms | 344~558ms |
| 100MiB, S3에서 요청 하나로 | 1,054ms | 1,053~1,055ms |
| 100MiB, S3에서 동시에 10개 | 335ms | 287~407ms |

1MiB는 캐시를 비우고 두 번째로 읽은 것 중 가장 빨랐던 값(69ms)도 내려받기의 가장 느린 값(43ms)보다 느렸습니다. 우연으로 보기 어렵습니다. 반대로 100MiB의 폴더와 동시에 10개 받기는 범위가 겹쳐서 어느 쪽이 빠르다고 할 수 없습니다. 요청 하나로 받은 100MiB가 2ms 안에 모인 것은 매번 같은 속도(초당 약 100MB)의 한계에 걸렸다는 뜻으로 보입니다.

<div class="callout"><strong>확인 문제 1</strong>1MiB짜리 사진 1만 장을 폴더로 마운트해 두 번씩 읽습니다. 두 번째는 고성능 저장소 덕분에 빨라질까요?
<details><summary>답 보기</summary>아닙니다. 1MiB는 두 번째도 S3에서 옵니다. 끌어오는 경계를 200MiB로 올린 폴더에서도 통째로 읽으면 마찬가지였습니다. 폴더를 처음 여는 시간만 한 번 아낄 뿐입니다. 메모리에 남아 있다면 빠르지만 그것은 고성능 저장소가 아니라 서버의 메모리 덕분입니다.</details></div>

<h2 id="visible">3. 저장한 뒤 남에게 보이기까지</h2>

이제 이 글의 핵심인 1분입니다. 저장한 파일을 **누가 어디서 보느냐**에 따라 기다리는 시간이 다릅니다.

<figure class="diagram" id="fig-visible">
  <a href="/assets/s3files-visible.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/s3files-visible-mobile.svg" width="360" height="412">
    <img class="s3files-figure" src="/assets/s3files-visible.svg" width="960" height="406" loading="lazy" alt="중앙값. 폴더에서 덮어씀, 다른 서버의 폴더에 보이기까지 약 0.01초. S3에서 덮어씀, 폴더에 보이기까지 1.24초. S3에 새로 올림, 폴더에, 없는 이름을 먼저 찾았다면 보이기까지 60.1초. 폴더에 저장, S3에 보이기까지 62.9초.">
  </picture></a>
  <figcaption>맨 위는 이미 있던 파일을 덮어쓴 경우입니다. 아래 두 막대는 1분입니다. <a href="/assets/s3files-visible.svg">데스크톱 그림 확대</a> · <a href="/assets/s3files-visible-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

그림의 시간은 일정한 간격으로 확인하다가 바뀐 내용이 처음 보인 때까지입니다. 확인하고 다음 확인까지 쉰 시간은 폴더에서 S3로 0.5초, S3에서 폴더로 0.2초, 다른 서버의 폴더로 10밀리초입니다. 실제로 보인 때는 잰 값보다 최대 이 간격에 확인 한 번의 시간을 더한 만큼 이를 수 있습니다.

발표자는 바뀐 내용이 "[파일 시스템에 저장돼 60초 동안 모인다](https://youtu.be/xH2zxbHAUxw)"고 말했습니다. 실제로 파일을 닫은 때부터 S3에서 보일 때까지 16KiB 파일은 61.2~66.0초(20번), 100MiB 파일은 61.4~65.4초(5번)였습니다. 크기는 거의 상관없었습니다.

```text
$ date +%T; echo "우유 2개" > memo.txt
14:44:02
$ aws s3 ls s3://$BUCKET/$D/
(아무것도 안 나옴)
$ date +%T; aws s3 ls s3://$BUCKET/$D/memo.txt
14:45:17
2026-12-26 14:45:05         12 memo.txt
```

저장하고 63초 뒤에 S3에 생겼습니다.

다른 서버의 폴더에는 2~26밀리초 만에 보였습니다(10번). 다만 **이미 있던 파일을 덮어쓴 경우**입니다. 새로 만든 파일이 다른 서버에 언제 보이는지는 재지 않았습니다. 아래의 "없는 파일" 문제가 여기서도 생길 수 있습니다(추정).

### 계속 고치는 파일은 S3로 나가지 않는다

"60초 동안 모은다"는 말은 두 가지로 읽힙니다. 60초마다 한 번씩 내보낼까요, 60초를 **쉬어야** 내보낼까요? 5분 동안 같은 파일을 여러 간격으로 고쳐 봤습니다.

<figure class="diagram" id="fig-quiet">
  <a href="/assets/s3files-quiet.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/s3files-quiet-mobile.svg" width="360" height="420">
    <img class="s3files-figure" src="/assets/s3files-quiet.svg" width="960" height="400" loading="lazy" alt="5분 동안 같은 파일을 고친 결과. 10초마다 30번 고치면 S3 버전 1개. 30초마다 10번 고치면 S3 버전 1개. 50초마다 6번 고치면 S3 버전 1개. 70초마다 5번 고치면 S3 버전 5개. 90초마다 4번 고치면 S3 버전 4개. 50초 이하 간격에서는 5분 내내 S3에 파일이 없었고, 고치기를 멈추고 약 1분 뒤 마지막 내용만 나타났다.">
  </picture></a>
  <figcaption>간격마다 파일 3개로 쟀고 버전 수는 모두 같았습니다. <a href="/assets/s3files-quiet.svg">데스크톱 그림 확대</a> · <a href="/assets/s3files-quiet-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**쉬어야 내보냅니다.** 50초마다 고친 파일은 5분 내내 S3에 없었습니다. 고치기를 멈추고 1분쯤 뒤에 마지막 내용만 버전 하나로 나타났습니다. 70초마다 고치면 고친 만큼 버전이 생겼습니다. [공식 문서](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-synchronization.html)의 "쓰기가 멈춘 상태가 60초 이어지면"이라는 설명과 맞습니다.

1분 안에 여러 번 고치면 버전 하나로 묶여 요금이 절약됩니다. 대신 **쉬지 않고 덧붙이는 동안 로그 파일은 S3에 나타나지 않습니다.** 5분 동안 10초마다 한 줄씩 덧붙인 파일도 같은 결과였습니다. S3에 있는 사본을 백업이나 다음 작업의 신호로 쓴다면, 날짜나 시간마다 새 파일로 바꿔 쓰세요.

### 처음 내보냈는지, 실패했는지 묻기

"1분쯤 뒤"를 `sleep 75`로 기다리는 코드는 내보내기가 늦어지거나 실패하면 틀립니다. 파일마다 상태를 물을 수 있습니다.

```bash
getfattr --only-values -n "user.s3files.status;$(date -u +%s)" memo.txt
```

```text
S3Key:               demo/memo.txt
```

이름 뒤에 시각을 붙이는 것은 기억해 둔 옛 답이 아니라 지금 상태를 받으려는 것입니다. S3의 객체와 한 번도 이어지지 않은 파일은 `S3Key`가 비어 있고, 다시 해도 안 되는 실패가 있으면 `ExportError: PathTooLong`처럼 까닭이 나옵니다. 그러니 이 명령으로 아는 것은 **처음 내보냈는지**와 **영영 실패했는지**입니다. 이미 내보낸 파일을 고쳤을 때는 `S3Key`가 있다고 해서 방금 고친 내용까지 갔다고 볼 수 없습니다(문서에 설명이 없고 재지 않았습니다). 그때는 S3 객체의 수정 시각이나 내용을 비교하세요. **저절로 다시 시도하는 실패는 여기에 나오지 않습니다**([문제 해결 문서](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-troubleshooting.html)). 그래서 파일 시스템 전체는 CloudWatch 지표로 함께 봐야 합니다. [지표 문서](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-monitoring-cloudwatch.html)에 따르면 `PendingExports`는 내보내기를 기다리는 수, `ExportAge`는 기다린 시간, `ExportFailures`는 다시 시도하지 않을 실패의 수입니다. 문제 해결 문서는 마지막 지표를 `FailedExports`라고 부르니, 경보를 만들 때 콘솔에서 실제 이름을 확인하세요.

이름 바꾸기도 1분과 다른 문제를 만듭니다. 폴더에서 `mv`는 바로 끝나지만, S3에는 폴더가 없으니 객체를 **하나씩 새 이름으로 복사하고 옛것을 지웁니다.** 그동안 S3에는 두 이름이 함께 보입니다([동기화 문서](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-synchronization.html)). `임시/`에 쓰고 `완성/`으로 옮겨 "다 됐다"를 알리는 방식은 폴더 안에서는 통해도, S3에서 보는 쪽에는 일부만 옮겨진 순간이 보입니다. S3 쪽에는 마지막에 쓰는 표시 파일로 알리세요(제 제안이고 재지 않았습니다).

### 예상과 달랐던 것: 없는 파일을 먼저 찾으면 최대 60초

반대로 S3에 올린 파일은 보통 1~2초면 폴더에 보였습니다. 그런데 어떤 때는 60초가 걸렸습니다. 원인은 **올리기 전에 그 이름을 찾아본 것**이었습니다.

```text
$ ls result.txt
ls: cannot access 'result.txt': No such file or directory
$ echo done | aws s3 cp - s3://$BUCKET/$D/result.txt; sleep 5
$ [ -e result.txt ] && echo 있음 || echo 없음
없음
$ ls
memo.txt
result.txt
$ [ -e result.txt ] && echo 있음 || echo 없음
있음
```

S3에 올린 지 5초가 지났는데 "없음"이라더니, `ls`를 한 번 하자 "있음"이 됐습니다.

서버는 "그런 파일 없음"이라는 답도 한동안 기억합니다. 결과 파일이 생겼는지 1초마다 확인하는 코드가 흔히 여기에 걸립니다. 10번씩 재니 이름을 직접 찾으며 기다리면 60.1초, 찾기 전에 폴더 목록을 먼저 읽으면 0.8~1.6초였습니다. 이름을 찾아보고 20초쯤 지난 뒤에 올린 파일은 3.6~10.0초였습니다(10번). 60초에서 20초를 뺀 40초보다도 훨씬 짧습니다. [리눅스 NFS 설명서](https://man7.org/linux/man-pages/man5/nfs.5.html)에 따르면 폴더의 정보를 기억하는 시간은 기본값이 최소 30초, 최대 60초입니다. 앞의 60.1초는 60초를 다 기억한 경우이고, 이 시험은 30초만 기억해 10초쯤 남았던 경우로 짐작합니다. 다만 3.6초까지 짧아진 까닭은 모릅니다. 이름을 기억하지 않게 마운트하면(`noac,lookupcache=none`) 0.9~1.5초였습니다.

### 60초의 원인: 폴더 속성 캐시의 만료

NFS 클라이언트는 이름을 찾은 결과를 두 가지로 기억합니다. 찾은 이름(positive)과 **없던 이름(negative)**입니다. 둘 다 그 이름이 있는 **폴더의 속성이 만료될 때까지** 유효합니다. 폴더의 속성은 최소 30초(`acdirmin`), 최대 60초(`acdirmax`) 동안 기억합니다. `os.path.exists()`는 기억해 둔 "없음"을 그대로 받아 저장소에 묻지 않습니다. `ls`를 한 번 하자 바로 "있음"이 된 것은, 목록을 읽으면서 폴더가 바뀐 것을 알고 "없음"도 함께 버렸기 때문으로 보입니다.

마운트 옵션으로 바꾸는 방법과 대가는 이렇습니다.

| 옵션 | 바뀌는 것 | 대가 |
|---|---|---|
| `lookupcache=none` | 이름을 찾을 때마다 저장소에 물음 | 요청이 늘어남 |
| `lookupcache=pos` | "없음"만 매번 다시 물음 | 없는 이름을 자주 찾을 때만 늘어남 |
| `noac` | 파일과 폴더의 속성을 기억하지 않음 | 요청이 늘고 **쓰기가 동기로 바뀌어** 느려짐 |

제가 잰 것은 `noac,lookupcache=none`을 함께 쓴 경우뿐입니다. `lookupcache=pos`는 설명서의 정의로는 이 문제에 맞아 보이지만 효과를 재지 않았습니다. 마운트 옵션은 그 폴더를 쓰는 모든 프로그램에 영향을 주므로, 기다리는 코드를 고칠 수 있다면 아래 방법이 먼저입니다.

그러니 이렇게 기다리세요.

```python
# os.path.exists()로 기다리면 최대 60초
while "result.txt" not in os.listdir(folder):
    time.sleep(1)
```

<div class="callout"><strong>확인 문제 2</strong>서버가 폴더에 보고서를 저장하고, 바로 Lambda를 불러 S3에서 그 보고서를 읽게 했습니다. 무슨 일이 생길까요?
<details><summary>답 보기</summary>새 보고서라면 "없는 파일"이라는 오류가 나고, 고친 보고서라면 <b>옛 내용</b>을 읽습니다. S3에는 1분쯤 뒤에 도착합니다. Lambda도 같은 폴더를 마운트해 읽게 하거나, S3에 새 파일이 생겼다는 알림(S3 이벤트)을 받아 시작하게 하세요.</details></div>

<h2 id="conflict">4. 함께 고치면 사라지는 파일</h2>

<div class="callout warn"><strong>가장 큰 주의점</strong>서버 두 대가 같은 파일을 잠그지 않고 고칠 때, 먼저 저장한 내용이 S3로 나가기 전(약 1분 안)에 덮이면 사라집니다. 폴더에도, S3의 옛 버전에도, 충돌 파일을 모으는 lost+found 폴더에도 없습니다. 버전 관리를 켰다고 안심할 수 없습니다.</div>

같은 파일을 양쪽에서 고쳐 봤습니다. 상황마다 10번씩 했고 결과는 매번 같았습니다.

<figure class="diagram" id="fig-conflict">
  <a href="/assets/s3files-conflict.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/s3files-conflict-mobile.svg" width="360" height="544">
    <img class="s3files-figure" src="/assets/s3files-conflict.svg" width="960" height="440" loading="lazy" alt="폴더와 S3에서 같은 파일을 1분 안에 고치면 S3의 것이 남고 폴더의 것은 lost+found 폴더로 간다. 10번 중 10번. 폴더를 마운트한 서버 두 대가 2초 간격으로 고치면 나중 것만 남고 먼저 것은 폴더, S3의 옛 버전, lost+found 어디에도 없다. 10번 중 10번.">
  </picture></a>
  <figcaption>위는 되찾을 수 있고, 아래는 되찾을 수 없습니다. <a href="/assets/s3files-conflict.svg">데스크톱 그림 확대</a> · <a href="/assets/s3files-conflict-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

### 폴더와 S3에서 함께 고치면: S3의 내용이 남는다

폴더에서 고친 내용이 아직 S3로 나가지 않은 1분 사이에 누가 S3의 같은 파일을 바꾸면, **나중에 저장했든 먼저 저장했든 S3의 것이 남습니다.** S3 버킷이 원본이기 때문입니다. 폴더에서 고친 것은 파일 시스템 맨 위의 `.s3files-lost+found-…` 폴더로 옮겨집니다. 아래는 [시험 기록](/assets/data/s3-files-mount/measured/article-commands.txt)에서 옮긴 명령과 출력입니다. 기록에서는 앞의 두 명령을 `;`로 이어 한 줄로 실행했고, 여기서는 줄을 나눴습니다. `창고에서 고침`과 `진열대에서 고침`은 시험할 때 파일에 써 넣은 문자열입니다. 앞의 것은 S3에 직접 올린 내용, 뒤의 것은 폴더에 저장한 내용입니다.

```text
$ echo "창고에서 고침" | aws s3 cp - s3://$BUCKET/$D/memo.txt
$ echo "진열대에서 고침" > memo.txt
(90초 뒤)
$ cat memo.txt
창고에서 고침
$ LOST=$(echo /mnt/s3files/.s3files-lost+found-*); grep -l 진열대에서 $LOST/*
/mnt/s3files/.s3files-lost+found-fs-…/d12199705d3ff348_memo.txt
```

폴더에 나중에 저장한 내용(`진열대에서 고침`)은 lost+found 폴더로 옮겨지고, `memo.txt`는 S3의 내용으로 바뀌었습니다. 저장할 때는 아무 오류도 나지 않습니다. lost+found 폴더는 S3로 나가지 않으니 S3만 보면 알 수 없습니다. [문서에 따르면](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-synchronization.html) lost+found의 파일은 스스로 지워지지 않고 저장 요금이 붙습니다. CloudWatch의 [`LostAndFoundFiles`](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-monitoring-cloudwatch.html) 지표에 경보를 걸어 두면 알아챌 수 있습니다. 이 실험의 파일 시스템에서도 44로 올라가 있었습니다(조회한 값만 적어 두었고 원자료는 없습니다). Lambda 콘솔이 자동으로 만드는 연결(액세스 포인트)은 `/lambda` 폴더 아래만 보여 주므로, 맨 위에 있는 lost+found는 거기서 보이지 않습니다.

S3에서 바뀐 내용이 폴더에 보인 **뒤에** 고치면 충돌이 아닙니다. 두 내용이 차례로 버전에 남았습니다. 폴더에서 고치는 동안 S3에서 지워 버리면 파일은 없어지고, 고친 내용은 lost+found로 갔습니다.

### 폴더끼리 함께 고치면: 먼저 것이 사라진다

이쪽이 더 위험합니다. 폴더끼리는 충돌로 치지 않습니다. 서버 1이 저장하고 2초 뒤 서버 2가 저장하면 서버 2의 것이 그대로 덮어씁니다. 서버 1의 내용은 S3로 나가기 전에 덮였으니 S3 버전으로도 남지 않습니다. 앞 장에서 본 "1분 안의 수정은 버전 하나"라는 동작 때문에 생기는 손실입니다.

보통의 공유 폴더와 같은 문제이고, 막는 방법도 같습니다. **파일 잠금**입니다. 서버 두 대가 숫자 하나를 읽고 1을 더해 저장하는 일을 50번씩, 5번 되풀이했습니다. 제대로라면 100이 돼야 합니다.

| 방법 | 끝난 뒤의 숫자(5번) |
|---|---|
| 잠그지 않음 | 32, 48, 49, 50, 52 |
| `flock`으로 잠금 | **100, 100, 100, 100, 100** |

```python
with open("count.txt.lock", "w") as lock:
    # 다른 서버가 놓을 때까지 기다린다
    fcntl.flock(lock, fcntl.LOCK_EX)
    n = int(open("count.txt").read())
    with open("count.txt", "w") as f:
        f.write(str(n + 1))
```

순서가 중요합니다. NFS는 파일을 **닫을 때** 고친 내용을 저장소로 보내고, **열 때** 바뀌었는지 묻습니다(close-to-open). 위 코드에서는 안쪽 `with`가 `count.txt`를 먼저 닫아 내용을 보낸 다음, 바깥 `with`가 잠금을 놓습니다. 그다음 서버는 잠금을 얻은 뒤에 파일을 여니 새 값을 읽습니다. 잠금을 얻기 전에 파일을 미리 열어 두거나, 닫기 전에 잠금을 놓으면 잠갔는데도 옛 값을 읽을 수 있습니다. 잠금 파일을 따로 둔 것도 같은 까닭입니다. `count.txt`를 쓰기로 여는 순간 내용이 비워지므로, 그 파일 자체를 잠그려고 열면 잠그기도 전에 지워 버립니다.

이 잠금은 권고(advisory) 방식이라 `flock`을 부르지 않는 프로그램은 막지 못합니다. 서버 두 대에서 잠금 없이 돌린 다섯 번의 시험에서는 빈 내용이나 손상된 내용을 읽은 일이 모두 16번 있었고, 잠갔을 때는 없었습니다. 상대가 저장하는 도중에 읽은 것으로 보입니다(추정).

또 이 잠금은 **폴더를 쓰는 프로그램끼리만** 통합니다. S3로 직접 올리는 쪽은 막지 못합니다. 그래서 문서도 [한 경로에 쓰는 쪽을 하나로 정하라](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-best-practices.html)고 권합니다. 폴더에서 쓰는 곳과 S3로 올리는 곳을 `from-app/`과 `from-s3/`처럼 나누면 충돌이 생기지 않습니다.

<div class="callout"><strong>확인 문제 3</strong>버전 관리를 켠 버킷입니다. 오후 2시 정각에 서버 1이, 2시 5분에 서버 2가 같은 파일을 덮어썼습니다. 서버 1의 내용을 되찾을 수 있을까요?
<details><summary>답 보기</summary>그 사이에 아무도 고치지 않았다면 되찾을 수 있습니다. 1분쯤 뒤에 S3로 나가 버전으로 남았기 때문입니다. 2초나 30초 뒤에 덮어썼다면 되찾을 수 없습니다.</details></div>

<h2 id="lambda">5. Lambda에서 1GiB 파일 읽기</h2>

Lambda에서 큰 파일을 다룰 때는 임시 공간인 `/tmp`에 내려받은 뒤 여는 방법이 흔합니다. 폴더로 마운트하면 내려받지 않고 바로 엽니다. 1GiB 파일을 전체와 일부로 나눠 읽었습니다.

<figure class="diagram" id="fig-lambda">
  <a href="/assets/s3files-lambda.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/s3files-lambda-mobile.svg" width="360" height="526">
    <img class="s3files-figure" src="/assets/s3files-lambda.svg" width="960" height="470" loading="lazy" alt="메모리 1,769MB, 10회 중앙값, 괄호는 1,000번 실행의 Lambda 요금. 전체 읽기: /tmp로 내려받기 15.2초(0.35달러), S3에서 바로 읽기 14.5초(0.33달러), 폴더, 순서대로 31.4초(0.72달러), 폴더, 8개로 나눠 14.3초(0.33달러). 1MiB만 읽기: /tmp로 내려받기 13.1초(0.30달러), S3에서 그 부분만 0.10초(0.0025달러), 폴더에서 그 부분만 0.09초(0.0023달러).">
  </picture></a>
  <figcaption>요금은 실행 시간과 메모리로 계산한 Lambda 요금만입니다. S3와 S3 Files의 요금은 뺐습니다. 폴더로 읽을 때의 요금은 이 장의 끝에 있습니다. <a href="/assets/s3files-lambda.svg">데스크톱 그림 확대</a> · <a href="/assets/s3files-lambda-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**일부만 필요하면 내려받지 마세요.** 1MiB를 얻으려고 1GiB를 내려받으면 13.1초, 폴더에서 그 부분만 읽으면 0.09초였습니다. Lambda 요금은 약 130배 차이입니다. 다만 S3에 "이 부분만"이라고 요청(범위 GET)해도 0.10초로 같았습니다. 폴더가 빠른 것이 아니라 **필요한 만큼만 읽는 것**이 빠릅니다. 폴더는 파일 경로만 받는 도구나 라이브러리를 고치지 않고 쓸 때 값어치가 있습니다.

```python
# 폴더로 500MiB 자리의 1MiB 읽기
with open("/mnt/s3files/big.bin", "rb") as f:
    f.seek(500 << 20)
    part = f.read(1 << 20)

# S3에 직접. 시간은 같았다
s3.get_object(Bucket=b, Key="big.bin",
              Range="bytes=524288000-525336575")
```

**전체를 읽는다면 폴더가 두 배 느릴 수 있습니다.** 앞에서부터 차례로 읽으니 31.4초로, 내려받기(15.2초)의 두 배였습니다. 8군데로 나눠 동시에 읽으면 14.3초로 비슷해졌습니다.

S3의 접근 기록을 보니 Lambda의 폴더는 1GiB를 요청 1,500여 번으로 나눠 가져왔고, 하나에 약 28밀리초가 걸렸습니다(기록이 도착한 약 1GiB분의 집계). 차례로 읽으면 한 번에 한두 개만 기다리며 가져오는 것으로 보입니다. 이것은 추정이고, Lambda가 얼마나 미리 읽는지는 확인하지 못했습니다.

이 숫자로 겹친 정도를 구할 수 있습니다. 1,500번 × 28밀리초 = 42초어치의 기다림이 31.4초에 끝났으니 평균 **1.3개**쯤 겹친 셈입니다(28밀리초가 가운데 값이라 어림입니다). 한 번에 약 0.7MiB씩이라 순서대로 읽는 속도는 초당 약 33MiB에 머뭅니다. 8군데로 나눴을 때의 14.3초(초당 약 72MiB)는 `/tmp`로 내려받기나 S3에서 바로 읽기와도 비슷합니다. 세 방법의 시간이 비슷했으니, 그다음 한계는 저장소가 아니라 함수의 네트워크로 보입니다(추정). 그렇다면 스레드를 16개로 늘려도 더 빨라지지 않을 것입니다. 재지는 않았습니다.

8군데로 나눠 읽는 코드는 파일 하나를 열어 두고 스레드마다 다른 자리를 읽습니다([index.py](/assets/data/s3-files-mount/scripts/index.py)).

```python
fd = os.open(path, os.O_RDONLY)
def piece(at):
    n = 0
    while n < 8 * MIB and (b := os.pread(fd, MIB, at + n)):
        n += len(b)
    return n
…
with ThreadPoolExecutor(8) as ex:
    return sum(ex.map(piece, range(0, os.fstat(fd).st_size, 8 * MIB))), None
```

`f.seek()`과 `f.read()`는 파일의 현재 위치를 함께 쓰므로 스레드끼리 섞입니다. `os.pread`는 읽을 자리를 인자로 받아 그 문제가 없습니다. 한 번에 1MiB를 읽으니 S3에서 바로 가져오는 조건에도 맞습니다. 읽는 동안 Python은 다른 스레드를 실행할 수 있어서 여덟 개의 기다림이 겹칩니다.

**메모리를 512MB로 줄여도** 모든 방법이 끝까지 읽었습니다. 하지만 빠르기는 달랐습니다.

| 1GiB 전체 읽기 | 1,769MB | 512MB |
|---|---|---|
| 폴더, 8개로 나눠 | 14.3초 | **14.7초** |
| S3에서 바로 읽기 | 14.5초 | **14.3초** |
| `/tmp`로 내려받기 | 15.2초 | 22.1초 |
| 폴더, 순서대로 | 31.4초 | 38.0초 |

위의 두 방법은 거의 같은 시간에 끝나 요금이 3분의 1 이하로 줄었습니다. 아래의 두 방법은 느려졌습니다. 순서대로 읽기는 10번 중 3번이 1분을 넘었고 가장 길 때 96초였습니다. 제한 시간을 넉넉히 두세요. 이 함수(폴더, 512MB)만 다른 함수가 모두 끝난 뒤 따로 쟀습니다.

1,769MB 함수의 메모리 사용량은 모두 1.2GB 이상으로 나왔습니다. 읽은 내용을 남는 메모리에 남겨 두는 페이지 캐시까지 센 값입니다. 새 실행 환경에서 1MiB를 읽으면 `/tmp`를 쓰지 않는 두 방법은 95MB(범위 GET)와 약 160MB(폴더)를 썼고, 준비 시간은 0.3~0.4초로 비슷했습니다.

### 빠지면 요금만 늘어나는 권한 하나

처음에는 [Lambda 문서의 예시 정책](https://docs.aws.amazon.com/lambda/latest/dg/configuration-filesystem-s3files.html)대로 `s3:GetObject`와 `s3:GetObjectVersion`만 줬습니다. 오류 없이 잘 읽혔고 시간도 비슷했습니다. 그런데 접근 기록을 보니 Lambda가 S3에서 직접 읽지 않고 거의 모두 **고성능 저장소를 거쳐** 읽고 있었습니다.

마운트 도우미는 이름이 `/`인 없는 파일을 읽어 보는 점검을 합니다. S3는 목록을 볼 권한(`s3:ListBucket`)이 있으면 "없음(404)", 권한이 없으면 "거부(403)"라고 답합니다. 기록에 남은 점검 79번이 모두 403이었고, 도우미가 이것을 보고 직접 읽기를 끈 것으로 보입니다. 역할에 다음을 더하자 답이 404로 바뀌고 함수가 S3에서 직접 읽기 시작했습니다. [S3 문서의 정책](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-prereq-policies.html)에는 들어 있는 권한입니다.

```yaml
- Effect: Allow
  Action: s3:ListBucket
  Resource: arn:aws:s3:::내-버킷
```

**메모리가 512MB보다 작은 함수**는 권한이 있어도 직접 읽기가 꺼져 있습니다. [Lambda 문서](https://docs.aws.amazon.com/lambda/latest/dg/configuration-filesystem-s3files.html)에 따르면 파일 시스템 설정의 `DirectS3Read`를 `ENABLED`로 바꿔야 켜집니다. 이 글에서는 재지 않았습니다.

1,769MB 함수가 1GiB 전체를 8군데로 나눠 읽을 때입니다. 요금은 1,000번 기준입니다. S3 GET은 도착한 접근 기록의 비율로 계산했습니다.

| | 권한 있음 | 없음 |
|---|---|---|
| 걸린 시간 | 14.3초 | 13.6초 |
| Lambda | 0.33달러 | 0.31달러 |
| S3 GET | 약 0.61달러 | 약 0.61달러 |
| S3 Files 읽기 | **약 0.2달러** | **약 30달러** |

시간이 같아 눈치채기 어렵습니다. CloudWatch의 `DataReadBytes`를 보세요. 큰 파일만 읽는다면 0에 가까워야 합니다. 권한이 없을 때는 측정하는 동안 61GiB가 요금 대상으로 잡혔고, 권한을 더한 뒤 같은 측정에서는 9MiB였습니다.

<h2 id="price">6. 작은 파일의 요금</h2>

작은 파일에는 최소 단위가 있습니다. [문서](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-metering.html)에 따르면 읽기와 쓰기는 한 번에 최소 32KiB, 파일 정보(메타데이터)를 다루는 일은 4KiB, 저장은 파일마다 최소 10KiB로 셉니다. 4KiB 파일 1,000개를 읽고 써서 CloudWatch 지표와 맞춰 보니, 파일 하나를 읽을 때와 쓸 때 모두 정확히 32,768바이트로 잡혔습니다. **실제 크기의 8배**입니다.

| 4KiB 파일 100만 개 | S3 Files(폴더) | S3에 직접 |
|---|---|---|
| S3에서 처음 끌어오기 | 2.75달러 | 해당 없음 |
| 끌어온 뒤 한 번씩 읽기 | 1.14달러 | 0.35달러 |
| 한 번씩 쓰기 | 8.05달러(S3로 내보내기 포함) | 4.50달러 |
| 한 달 저장 | S3 요금 + 3.15달러 | 0.10달러 |

서울 단가(읽기 GB당 0.03달러, 쓰기 0.07달러, 저장 월 0.33달러)를 지표의 양에 곱한 계산이고 청구서로 확인하지는 않았습니다. 끌어오기와 내보내기는 지표에 나오지 않아 문서의 최소 단위로 계산했습니다. 끌어오기에는 쓰기 요금이, 내보내기에는 읽기 요금과 S3 PUT 요금이 붙습니다. 고성능 저장소에는 최근에 다룬 파일만 남고, 기본 30일 동안 읽지 않은 파일의 데이터는 S3로 내보낸 것을 확인한 뒤 [고성능 저장소에서만 지워집니다](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-synchronization.html). S3의 객체는 그대로 남습니다.

반대로 **1MiB 이상을 폴더로 읽으면 S3 Files의 데이터 읽기 요금은 0**이었습니다. 100MiB 파일을 읽을 때 지표에 잡힌 데이터는 없었습니다. S3의 GET 요금과, 요청마다 4KiB의 메타데이터 읽기만 붙습니다. 정리하면 큰 파일 읽기에는 추가 요금이 거의 없고, 작은 파일은 끌어온 뒤에도 읽기가 3배, 쓰기가 2배 가까이 듭니다. 한 번만 읽을 작은 파일이라면 S3에서 바로 읽는 편이 훨씬 쌉니다.

<h2 id="choose">7. 내 일에 맞는 방법</h2>

| 방법 | 잘 맞는 일 | 맞지 않는 일 |
|---|---|---|
| **S3 Files**<br>직접 측정 | S3의 파일을 여러 서버가 폴더로 읽고 고침. 같은 파일을 함께 고치면 **잠금 필요**. S3에는 1분 뒤 도착해도 됨 | 저장 직후 S3에서 읽기. 폴더와 S3 양쪽에서 같은 파일 고치기 |
| **S3 API**<br>읽기만 측정, 나머지는 [문서](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html#ConsistencyModel) 인용 | 올리자마자 S3에서 보여야 함. 코드를 고칠 수 있음 | 파일 경로만 받는 프로그램 |
| **Mountpoint for S3**<br>[문서](https://docs.aws.amazon.com/AmazonS3/latest/userguide/mountpoint.html) 인용, 재지 않음 | 큰 파일을 많이 읽고 결과는 새 파일로 씀 | 있는 파일 고치기, 파일 잠금 |
| **EFS**<br>[문서](https://docs.aws.amazon.com/efs/latest/ug/whatisefs.html) 인용, 재지 않음 | 여러 서버가 함께 고치지만 S3에 있을 필요가 없는 파일 | 같은 데이터를 S3로도 읽기 |

고르는 순서는 두 질문이면 됩니다.

1. **저장한 것을 누가 언제 봐야 하나요?** 같은 폴더를 쓰는 프로그램이고 있는 파일을 고치는 일이면 S3 Files로 충분합니다. 여러 서버가 **같은 파일**을 고친다면 [4장](#conflict)처럼 꼭 잠그세요. 새 파일을 기다리는 일이면 [3장](#visible)처럼 폴더 목록으로 확인하세요. S3에서 1분 안에 봐야 하면 S3 API로 올리세요.
2. **파일이 얼마나 큰가요?** 128KiB 이하를 되풀이해 읽으면 폴더가 빠릅니다. 대신 요금이 더 듭니다. 128KiB보다 크고 1MiB보다 작으면 기본 설정에서는 두 번째도 S3에서 오므로 폴더가 더 빠르다고 기대하지 마세요. 그 사이에서는 1,000,000바이트(약 977KiB)만 쟀으니 내 파일로 재 보세요. 1MiB 안팎을 하나씩 읽으면 폴더가 더 느릴 수 있습니다. 그보다 크면 속도보다 "코드를 고치지 않아도 되나"를 보고 고르세요.

<h2 id="try">8. 직접 해 보기</h2>

`aws s3files` 명령이 있는 최신 AWS CLI와, S3, S3 Files, EC2, Lambda, IAM 역할, CloudFormation, CloudWatch Logs를 만들고 지울 권한, EventBridge 규칙을 조회할 권한(`events:ListRules`), Systems Manager로 명령을 보낼 권한이 필요합니다. 이미 있는 VPC(AWS 안의 내 전용 네트워크)의 사설 서브넷 두 개를 씁니다. 사설 서브넷은 인터넷에서 바로 들어올 수 없는 구역입니다. 둘은 서로 다른 가용 영역(떨어져 있는 데이터센터 묶음)에 있어야 합니다. 라우팅 테이블에 경로를 더해 S3 요청을 받는 무료 S3 게이트웨이 엔드포인트가 있고, 다른 AWS 서비스에도 닿아야 합니다.

버킷은 공개 접근을 모두 막고, 서버에는 공인 IP를 붙이지 않습니다. 서버 두 대에 시간당 약 0.22달러가 듭니다.

```bash
git clone --depth 1 --filter=blob:none --sparse https://github.com/Atom-oh/tech-blog
cd tech-blog
git sparse-checkout set assets/data/s3-files-mount
cd assets/data/s3-files-mount/scripts
VPC_NAME=<VPC 이름> SUBNET_A=<사설 서브넷 이름> SUBNET_B=<다른 가용 영역의 사설 서브넷 이름> ./lab.sh up
```

약 7분 뒤 준비됩니다. 3장과 4장에 실은 명령을 그대로 실행하고 출력까지 보여 줍니다(약 5분).

```bash
./lab.sh run writer './article.sh demo'
```

서버에 직접 명령을 보낼 수도 있습니다. 1분 안에 세 번 고친 파일의 버전이 몇 개인지 보세요.

```bash
./lab.sh run writer 'for n in 1 2 3; do echo $n > /mnt/s3files/count.txt; sleep 5; done; sleep 75
  aws s3api list-object-versions --region ap-northeast-2 --bucket $BUCKET --prefix count.txt --query "length(Versions)"'
```

```text
1
```

`article.sh`의 2단계는 같은 일을 하고도 2가 나옵니다. 1단계에서 남긴 버전이 하나 더 있기 때문입니다.

끝나면 꼭 지웁니다. 버전 관리를 켠 버킷은 옛 버전과 삭제 표시까지 지워야 없어집니다. `down`은 파일 시스템을 먼저 없앤 뒤 버킷을 비우고, 하나씩 정말 없는지 다시 물어봅니다. Lambda가 쓰던 네트워크를 AWS가 삭제하는 동안 기다리므로 시험에서는 20분쯤 걸렸고, 더 길어질 수 있습니다.

```bash
./lab.sh down
```

내 서버에 붙일 때는 [공식 안내](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-mounting.html)를 따르되 세 가지를 확인하세요. 역할에 `s3:ListBucket`이 있는지, 마운트 대상(폴더가 붙는 접속 지점)의 보안 그룹(드나드는 연결을 거르는 규칙)이 내 서버의 보안 그룹에서 오는 2049번 포트만 받는지, `LostAndFoundFiles` 경보를 걸었는지입니다.

<h2 id="scope">9. 측정 범위와 비용</h2>

- **직접 측정**: 2026년 12월 26일, 서울 리전. 읽기는 `m7g.xlarge` 서버에서 조건을 섞어 20번씩, S3로 내보내기 25번, S3에서 들여오기 80번, 계속 고치기 18개, 충돌 80번, Lambda 호출은 권한이 있을 때와 없을 때 각각 255번
- **계산만 한 것**: 요금. 지표와 실행 시간에 서울 단가(2026년 12월 14일 가격표)를 곱했습니다
- **인용**: 출시일, 최소 과금 단위, 보관 기간, Mountpoint와 EFS의 특징은 공식 문서입니다. "60초 동안 모인다"는 STG303 발표입니다
- **버전**: Amazon Linux 2023(arm64, 커널 6.18), amazon-efs-utils 4.0.2, Lambda Python 3.13(arm64)
- **문서로만 확인한 것**: 마운트 도우미와 `efs-proxy`의 역할, 고친 파일을 읽는 경로, 이름 바꾸기가 S3에 반영되는 방식, 내보내기 실패의 표시, NFS의 캐시와 잠금과 `hard`의 정의
- **확인하지 못한 것**: `lookupcache=pos`의 효과, 청구서의 실제 금액, 파일 수백만 개가 있는 폴더, 서버 수십 대의 동시 사용, 다른 리전, 새로 만든 파일이 다른 서버의 폴더에 보이는 시간, 메모리 512MB 미만의 Lambda, 5분보다 오래 쉬지 않고 고친 파일, Lambda의 미리 읽기 설정
- **비용**: 실험 전체는 약 3달러로 추정합니다. 권한이 빠진 채 읽은 S3 Files 요금이 약 1.8달러로 가장 컸습니다

[측정 전에 적은 계획과 달라진 점](/assets/data/s3-files-mount/plan.md), 스크립트와 원자료는 [데이터 폴더](/assets/data/s3-files-mount/)에 있습니다. 실험 자원은 모두 지우고 [남은 것이 없음을 확인했습니다](/assets/data/s3-files-mount/measured/teardown.txt).

<h2 id="refs">10. 참고 자료</h2>

- [re:Invent 2026 STG303](https://youtu.be/xH2zxbHAUxw), [STG309](https://youtu.be/Mrm6V0maP60)(컨테이너와 서버리스의 공유 파일 저장소, 이 글에서 인용하지는 않음)
- [S3 Files 출시 공지](https://aws.amazon.com/about-aws/whats-new/2026/04/amazon-s3-files/)와 [Lambda 연동 공지](https://aws.amazon.com/about-aws/whats-new/2026/04/aws-lambda-amazon-s3/)
- S3 Files 문서: [성능](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-performance.html), [동기화](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-synchronization.html), [요금을 세는 방법](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-metering.html), [권한](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-prereq-policies.html), [모니터링](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-monitoring-cloudwatch.html)
- [Lambda에서 S3 Files 쓰기](https://docs.aws.amazon.com/lambda/latest/dg/configuration-filesystem-s3files.html)
- [Amazon S3 요금](https://aws.amazon.com/s3/pricing/)
