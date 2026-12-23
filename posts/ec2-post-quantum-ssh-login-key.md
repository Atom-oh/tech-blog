---
title: "EC2 양자내성 SSH 로그인 키: 키 페어 등록부터 접속까지 막히는 지점"
date: 2026-12-23
description: "GitLab이 받기 시작한 양자내성 SSH 키를 EC2에 등록하면 어떻게 될까요? 등록 경로 4개와 서버 4종을 서울 리전에서 시험해 막히는 층을 찾고, 잠기지 않고 바꾸는 순서와 지금 할 일을 정리했습니다."
tags: security, ec2, ssh, post-quantum
---

# EC2 양자내성 SSH 로그인 키: 키 페어 등록부터 접속까지 막히는 지점

<p class="lead">GitLab.com이 양자내성 SSH 키를 받기 시작했습니다(2026년 12월 18일 발표). 키를 하나 만들어 GitLab에 등록했다면 자연스럽게 다음 생각이 듭니다. <strong>같은 키를 EC2에 등록하면 어떻게 될까요?</strong> 키를 등록하는 길 네 개와 서버 네 종류를 서울 리전에서 하나씩 시험해, 어디서 막히고 어떤 순서로 바꾸면 잠기지 않는지 확인했습니다. 측정은 2026년 12월 23일에 했습니다.</p>

<div class="callout warn"><strong>먼저 결론: 키 페어로는 등록할 수 없고, 서버가 OpenSSH 10.6이어도 막힐 수 있습니다</strong>키 페어 가져오기와 EC2 Instance Connect는 API가 거부했습니다. user data의 <code>ssh_authorized_keys</code>는 <strong>경고 없이 키를 버렸습니다</strong>. 되는 길은 <code>authorized_keys</code>에 직접 한 줄을 넣는 것뿐이었고, 그다음은 서버가 정합니다. Amazon Linux 2023의 기본 sshd(9.9p1)는 이 키를 모르고, Fedora 45는 10.6p1인데도 배포판 정책이 막았습니다. 급한 쪽은 로그인 키가 아니라 <strong>키 교환</strong>입니다. AL2023에서는 명령 몇 줄로 켤 수 있습니다. 로그인 키는 <a href="#switch">새 키 추가, 새 키만으로 로그인 확인, 옛 키 제거</a> 순서로 바꾸면 됩니다.</div>

<nav class="toc" markdown="1">

**목차**

1. [SSH 연결의 세 부분: 급한 것과 급하지 않은 것](#parts)
2. [실험 구성](#setup)
3. [등록 경로 네 개와 막히는 지점](#routes)
4. [OpenSSH 10.6인데도 거부되는 로그인](#server)
5. [첫 부팅과 AMI 복제 뒤의 호스트 키](#hostkey)
6. [23배 긴 키의 접속 시간](#cost)
7. [잠기지 않는 전환 순서](#switch)
8. [지금 할 일과 기다릴 일](#decision)
9. [측정 범위와 비용](#scope)
10. [참고 자료](#refs)

</nav>

<h2 id="parts">1. SSH 연결의 세 부분: 급한 것과 급하지 않은 것</h2>

`ssh ubuntu@서버`를 치면 공개 키 암호가 세 번 쓰입니다. 셋은 지키는 것이 서로 다릅니다.

1. **키 교환.** 두 컴퓨터가 대화를 잠글 비밀 값을 함께 만듭니다. 지키는 것은 **대화 내용**입니다.
2. **호스트 키.** 서버가 서명으로 자신을 증명합니다. 처음 접속할 때 나오는 "The authenticity of host … can't be established" 질문이 이 키를 확인하는 자리입니다. 지키는 것은 **서버의 신원**입니다.
3. **사용자 키(이 글의 로그인 키).** 내가 서명으로 나를 증명합니다. `~/.ssh/id_ed25519`가 여기에 쓰입니다. 지키는 것은 **내 신원**입니다. 서버는 그 키가 허용된 키인지 확인합니다. 허용할 공개 키는 보통 `~/.ssh/authorized_keys` 파일에 적어 둡니다. 이 글에서 '등록'은 서버가 내 공개 키를 허용하게 만드는 일입니다. EC2 Instance Connect만은 파일에 적지 않고 공개 키를 60초 동안 임시로 전달합니다.

**예시.** 누군가 오늘 여러분의 SSH 접속을 통째로 녹화해 두고, 10년 뒤 충분히 큰 양자컴퓨터를 손에 넣었다고 해 보겠습니다. 키 교환이 고전 방식이었다면 그때 녹화본을 풀어 화면에 친 내용을 읽을 수 있습니다. 하지만 사용자 키를 깨도 **10년 전에 끝난 로그인을 가로챌 수는 없습니다**. 서명 위조는 접속하는 그 순간에 해야 하니, 그 시점에 동작하는 양자컴퓨터가 있어야 합니다.

그래서 순서가 정해집니다. 키 교환은 이미 녹화되고 있을지 모르니 먼저 바꿉니다. 서명 키는 그런 컴퓨터가 나오기 **전까지** 바꾸면 됩니다. OpenSSH 프로젝트도 서명에는 저장 후 해독에 해당하는 위험이 없고, 급한 일은 양자컴퓨터가 현실이 되기 전에 고전 서명 키를 모두 은퇴시키는 것뿐이라고 [설명합니다](https://www.openssh.org/pq.html). 같은 글은 그런 컴퓨터가 나올 시점의 추정이 5~20년으로 갈린다고 적습니다.

반대쪽 의견도 있습니다. GitLab은 사용자의 공개 키가 누구나 내려받을 수 있게 공개돼 있으므로 미리 바꾸자고 말합니다. [Hacker News 토론](https://news.ycombinator.com/item?id=50961089)에는 키 교환만 양자내성이면 서명은 다음 세대 알고리즘을 기다려도 된다는 반론이 있습니다. 둘은 모순이 아닙니다. **오늘 당장 위험하지는 않지만, 옮기는 데 시간이 걸리니 막히는 곳은 미리 알아 두자**는 것이 이 글의 입장입니다.

키 교환에 쓰는 ML-KEM과 하이브리드 방식의 원리는 [AWS 양자내성 TLS 점검](/aws-post-quantum-tls-alb/#handshake)에서 다뤘습니다. 이번 글의 주인공은 새 서명 키 `ssh-mldsa44-ed25519`입니다. 양자내성 서명인 ML-DSA-44와 지금까지 쓰던 Ed25519를 한 키에 묶어서, 위조하려면 둘 다 깨야 합니다. [OpenSSH 10.6](https://www.openssh.com/releasenotes.html)(2026년 10월 6일)부터 기본으로 켜졌습니다.

아래 그림은 AWS에 공개된 이미지를 그대로 켰을 때 세 부분이 각각 어떤 상태였는지 잰 결과입니다.

<figure class="diagram" id="fig-parts">
  <a href="/assets/pq-ssh-parts.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/pq-ssh-parts-mobile.svg" width="360" height="806">
    <img class="pq-ssh-figure" src="/assets/pq-ssh-parts.svg" width="960" height="480" loading="lazy" alt="기본 AMI의 첫 부팅 상태. 키 교환: Amazon Linux 2023은 고전, Fedora 45와 Ubuntu 27.04 개발판은 양자내성. 호스트 키: 세 서버 모두 양자내성 호스트 키가 없습니다. 사용자 키: Amazon Linux 2023은 미지원, Fedora 45는 암호화 정책이 막음, Ubuntu 27.04 개발판은 로그인됩니다.">
  </picture></a>
  <figcaption>세 부분은 따로 켜집니다. 하나가 양자내성이라고 나머지도 그런 것은 아닙니다. <a href="/assets/pq-ssh-parts.svg">데스크톱 그림 확대</a> · <a href="/assets/pq-ssh-parts-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

### AL2023의 키 교환은 지금 켤 수 있다

가장 먼저 할 일은 AL2023의 키 교환입니다. AWS가 TLS용으로 [안내하는](https://docs.aws.amazon.com/linux/al2023/ug/crypto-policies-pq.html) `PQ` 하위 정책이 SSH에도 적용됐습니다. 기본 sshd 9.9p1 그대로입니다. AWS 문서는 **AL2023.12 이상**을 요구합니다. `cat /etc/os-release`로 버전을 먼저 확인하세요.

**지금 쓰는 정책도 먼저 봅니다.** `--set`은 기존 정책에 더하는 명령이 아니라 통째로 바꾸는 명령입니다. `update-crypto-policies --show`가 `DEFAULT`면 아래 명령을 그대로 쓰고, `FIPS`나 `FUTURE`면 `FIPS:PQ`, `FUTURE:PQ`처럼 **나온 값 뒤에** `:PQ`를 붙이세요. 그런 서버에 `DEFAULT:PQ`를 넣으면 더 엄격하던 설정이 풀립니다.

```text
# 바꾸기 전 (ssh -v 출력)
kex: algorithm: curve25519-sha256
** WARNING: connection is not using a post-quantum key exchange algorithm.

$ update-crypto-policies --show
DEFAULT
$ sudo dnf -y install crypto-policies-scripts
$ sudo dnf -y update crypto-policies crypto-policies-scripts
$ sudo update-crypto-policies --set DEFAULT:PQ
$ sudo sshd -t && sudo systemctl restart sshd

# 바꾼 뒤
kex: algorithm: mlkem768x25519-sha256
```

경고는 접속한 클라이언트(OpenSSH 10.6p2)가 띄운 것이고, 정책을 바꾼 뒤에는 사라졌습니다. 패키지 업데이트(`dnf update`)는 AWS 문서의 절차이고 `sshd -t`는 설정 오류를 먼저 거르려고 더한 것으로, 이번 실험에서는 둘 다 실행하지 않았습니다. 컨테이너에서 `sshd -T`를 앞뒤로 비교하니 sshd 설정에서 달라진 것은 키 교환 목록에 `mlkem768x25519-sha256`이 더해진 것뿐이었습니다.

이 정책은 시스템 전체의 TLS 설정도 바꾸므로 시험 서버에서 먼저 적용해 보세요. 이미 떠 있는 다른 프로그램은 다시 시작해야 새 정책을 따르고, 명령의 안내문은 시스템 재시작을 권합니다. 되돌릴 때는 `--set` 뒤에 처음 `--show`로 본 값을 넣고 sshd를 다시 시작합니다.

사용자 키는 이 정책으로도 켜지지 않았습니다. OpenSSH 9.9에 그 기능 자체가 없기 때문입니다.

<div class="callout"><strong>확인 문제 1</strong>접속 로그에 <code>mlkem768x25519-sha256</code>이 보입니다. 이 서버는 양자내성 사용자 키도 받아 줄까요?
<details><summary>정답 보기</summary>알 수 없습니다. 그 이름은 키 교환만 말해 줍니다. 위의 AL2023은 키 교환을 양자내성으로 바꾼 뒤에도 양자내성 사용자 키는 지원하지 않았습니다.</details></div>

<h2 id="setup">2. 실험 구성</h2>

클라이언트 한 대와 서버 네 종류를 같은 사설 서브넷에 두었습니다. 클라이언트는 Ubuntu 27.04 개발판의 OpenSSH 10.6p2이고, 설정 파일과 ssh-agent를 무시한 채 시험할 키 하나만 내밀게 했습니다.

표의 cloud-init은 인스턴스가 처음 부팅할 때 키 페어와 user data를 읽어 계정과 SSH 키를 설정하는 프로그램입니다. 이 글에서 키를 버리거나 지우는 쪽으로 여러 번 나옵니다.

| 서버 | OpenSSH | cloud-init | 이미지 |
|---|---|---|---|
| Amazon Linux 2023 | 9.9p1 | 22.2.2 | 공식 AMI(2023.12.20261219) |
| AL2023 + 10.6 | 10.6p2 | 22.2.2 | 같은 인스턴스의 2222번 포트에 직접 빌드 |
| Fedora 45 | 10.6p1 | 26.2 | 공식 AMI(20261222.0) |
| Ubuntu 27.04 | 10.6p2 | 26.3~2gbf8cbbec | 공식 일일 이미지(20261220), **정식 출시 전 개발판** |

직접 빌드한 10.6p2는 릴리스 노트의 SHA256과 배포자의 PGP 서명을 확인한 뒤 컴파일했습니다. 22번 포트의 기본 sshd는 건드리지 않았습니다. 등록 경로마다 서로 다른 키를 써서, 로그인에 성공하면 어느 경로로 들어간 키인지 바로 알 수 있습니다.

키를 만드는 명령은 이렇습니다.

```text
$ ssh-keygen -t mldsa44-ed25519 -f ~/.ssh/id_mldsa44_ed25519
$ cut -c1-52 ~/.ssh/id_mldsa44_ed25519.pub
ssh-mldsa44-ed25519 AAAAE3NzaC1tbGRzYTQ0LWVkMjU1MTkA
```

첫 단어를 꼭 확인하세요. OpenSSH 10.5p1이 들어 있는 Ubuntu 26.10에서 같은 명령을 치면 오류 없이 `ssh-mldsa44-ed25519@openssh.com`으로 시작하는 **실험판 키**가 나옵니다. 컨테이너에서 확인해 보니 10.6 클라이언트는 이 키를 서버에 내밀지도 않았습니다. 10.5p1 서버도 정식판 키를 거부했습니다. 릴리스 노트도 실험판 키는 다시 만들거나 지우라고 안내합니다.

<h2 id="routes">3. 등록 경로 네 개와 막히는 지점</h2>

<figure class="diagram" id="fig-routes">
  <a href="/assets/pq-ssh-routes.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/pq-ssh-routes-mobile.svg" width="360" height="780">
    <img class="pq-ssh-figure" src="/assets/pq-ssh-routes.svg" width="960" height="480" loading="lazy" alt="ED25519는 네 경로 모두 등록되고 로그인됩니다. 단 Fedora 45의 EC2 Instance Connect는 로그인에 실패했고 SELinux 차단 기록이 있었습니다. mldsa44-ed25519는 키 페어 가져오기와 EC2 Instance Connect에서 API가 거부하고, user data의 ssh_authorized_keys에서는 경고 없이 버려지며, authorized_keys에 직접 추가하면 sshd가 허용하는 서버에서 로그인됩니다.">
  </picture></a>
  <figcaption>같은 조건에서 두 키를 시험한 결과. <a href="/assets/pq-ssh-routes.svg">데스크톱 그림 확대</a> · <a href="/assets/pq-ssh-routes-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

### 키 페어 가져오기: 형식보다 길이에 먼저 걸린다

```text
$ aws ec2 import-key-pair --key-name pqssh-lab-pq --public-key-material fileb://pq.pub
An error occurred (InvalidParameterValue) when calling the ImportKeyPair operation:
Value for parameter PublicKeyMaterial is invalid. Length exceeds maximum of 2048.
```

이상합니다. `pq.pub`은 1,859바이트로 2,048보다 작습니다. ED25519 키에 긴 주석을 붙여 가며 경계를 찾아보니 파일이 1,536바이트면 통과하고 1,537바이트면 같은 오류가 났습니다. 이 API는 파일을 base64로 한 번 더 감싸서 보내는데, 1,536바이트를 감싸면 정확히 2,048자가 됩니다. 그래서 **한도 2,048은 감싼 뒤의 길이로 보입니다.** API 문서에는 이 한도가 적혀 있지 않아, 경계값과 오류 문구로 추정한 것입니다. 주석을 모두 뺀 양자내성 키도 1,848바이트(감싸면 2,464자)라 같은 오류로 거부됐습니다.

길이만 늘리면 될까요? 짧은 ECDSA 키(170바이트)는 다른 오류로 거부됐습니다.

```text
(InvalidKey.Format) ... Key is not in valid OpenSSH public key format
```

EC2 문서가 RSA와 ED25519만 지원한다고 적은 대로, 길이 다음에는 형식 검사가 기다리고 있는 셈입니다. 양자내성 키는 길이에서 먼저 걸려서 형식 검사까지 직접 확인하지는 못했습니다.

### EC2 Instance Connect: 형식에서 막힌다

```text
$ aws ec2-instance-connect send-ssh-public-key --instance-id ... \
    --instance-os-user ubuntu --ssh-public-key file://pq.pub
An error occurred (InvalidArgsException) when calling the SendSSHPublicKey operation:
Invalid input parameter received for Illegal argument exception: SSH Public key is invalid
```

이번에는 길이가 문제가 아닙니다. 같은 1,859바이트로 늘린 ED25519 키는 통과했고, 170바이트짜리 ECDSA 키는 똑같은 문구로 거부됐습니다. 문서의 지원 형식도 RSA와 ED25519뿐이라, 형식 때문에 거부된 것으로 판단했습니다.

ED25519 키는 API가 받아 줬고 AL2023과 Ubuntu에서 로그인됐습니다. Fedora 45에서는 **API가 성공을 돌려줬는데 로그인은 실패**했습니다. 서버 로그에는 SELinux가 EC2 Instance Connect 도우미의 `ssh-keygen` 실행을 막은 기록이 있었습니다. SELinux를 풀고 다시 시험하지는 않았지만, ED25519도 실패했으니 새 키만의 문제는 아닙니다.

### user data: 아무 말 없이 사라진다

가장 조심할 경로입니다. 두 키를 나란히 적어 인스턴스를 켰습니다.

```yaml
#cloud-config
ssh_authorized_keys:
  - ssh-ed25519 AAAA... lab-ed_ud
  - ssh-mldsa44-ed25519 AAAA... lab-pq_ud
```

부팅은 정상으로 끝났습니다. 그런데 세 이미지 모두 이 목록에서 **ED25519 줄만** `authorized_keys`에 들어갔고, cloud-init 로그에는 키를 건너뛰었다는 경고도 오류도 없었습니다.

이유는 cloud-init 소스에 있습니다. 받아들일 키 형식의 이름을 [목록으로 적어 두고](https://github.com/canonical/cloud-init/blob/26.2/cloudinit/ssh_util.py#L36-L56)(26.2 기준 `VALID_KEY_TYPES`), 목록에 없는 줄은 로그 없이 건너뜁니다. 22.2.2의 소스도 같습니다. 컨테이너에서 이 함수를 직접 불러 보니 EC2 이미지와 같은 세 버전, 그리고 Ubuntu 26.10의 26.2가 모두 새 키를 버렸습니다. [이슈 #7303](https://github.com/canonical/cloud-init/issues/7303)이 12월 5일에 열렸고, 형식을 추가하고 경고도 남기는 [수정안 #7434](https://github.com/canonical/cloud-init/pull/7434)는 12월 23일 현재 병합 전입니다.

**키 페어 없이 이 키 하나만 적고 인스턴스를 켰다면 그 키로는 들어갈 수 없습니다.** AL2023과 Ubuntu라면 EC2 Instance Connect의 ED25519 임시 키로, 미리 준비해 두었다면 Session Manager로 들어가 고쳐야 합니다. 수정판이 나오기 전까지는 cloud-init의 형식 검사를 거치지 않는 `runcmd`로 넣을 수 있습니다. ED25519 키 페어를 함께 지정한 상태로 시험했고, 새 키를 지원하는 서버에서 로그인까지 됐습니다. 아래 경로는 Ubuntu용이고, AL2023은 `/home/ec2-user`, Fedora는 `/home/fedora`입니다.

```yaml
#cloud-config
runcmd:
  - echo 'ssh-mldsa44-ed25519 AAAA... me@laptop' >> /home/ubuntu/.ssh/authorized_keys
```

### 직접 추가: 파일에는 늘 들어간다

이미 들어갈 수 있는 서버라면 `authorized_keys`에 한 줄을 더하면 됩니다. 중간에서 형식을 검사하는 곳이 없으니 등록은 네 서버 모두 성공했습니다. 다만 파일에 있다고 로그인되는 것은 아닙니다. 다음 장이 그 이야기입니다.

<div class="callout"><strong>확인 문제 2</strong>동료가 양자내성 키를 <code>ssh_authorized_keys</code>에 적어 인스턴스를 켰는데 <code>Permission denied</code>가 나옵니다. cloud-init 로그에는 오류가 없습니다. 무엇부터 볼까요?
<details><summary>정답 보기</summary>Session Manager 같은 다른 길로 들어가 <code>authorized_keys</code>에 그 줄이 실제로 있는지 봅니다. 줄이 없으면 cloud-init이 버린 것이고, 있으면 sshd가 그 형식을 허용하는지 확인할 차례입니다.</details></div>

<h2 id="server">4. OpenSSH 10.6인데도 거부되는 로그인</h2>

`authorized_keys`에 두 키를 모두 넣고 하나씩 내밀어 봤습니다.

| 서버 | ED25519 | mldsa44-ed25519 | 거부한 이유 |
|---|---|---|---|
| AL2023, 9.9p1 | 성공 | **거부** | sshd가 형식을 모름 |
| AL2023 + 10.6p2 | 성공 | **성공** | |
| Fedora 45, 10.6p1 | 성공 | **거부** | 암호화 정책의 허용 목록에 없음 |
| Fedora 45, 설정 추가 뒤 | 성공 | **성공** | |
| Ubuntu 27.04 개발판, 10.6p2 | 성공 | **성공** | |

클라이언트 화면은 두 거부 모두 똑같이 `Permission denied (publickey…)`입니다. 이유는 서버 쪽에만 있습니다.

```text
# AL2023 9.9p1 (컨테이너에서 LogLevel DEBUG1)
userauth_pubkey: unsupported public key algorithm: ssh-mldsa44-ed25519

# Fedora 45 10.6p1 (기본 로그)
userauth_pubkey: signature algorithm ssh-mldsa44-ed25519 not in PubkeyAcceptedAlgorithms
```

AL2023 EC2 서버의 기본 로그에는 첫 줄이 남지 않았습니다. 원인을 찾을 때는 `LogLevel`을 잠시 `VERBOSE` 이상으로 올려야 합니다.

### 버전 대신 허용 목록을 확인한다

Fedora 45의 OpenSSH는 분명 10.6이고 `ssh -Q key`에도 새 형식이 나옵니다. 그런데 시스템 전체 암호화 정책(crypto-policies)이 sshd의 `PubkeyAcceptedAlgorithms`를 따로 적어 두었고, 그 목록에 새 형식이 없었습니다. 그래서 버전이 아니라 **실제로 적용된 목록**을 봐야 합니다.

```bash
sudo sshd -T | grep -i '^pubkeyacceptedalgorithms' | grep -cE '[ ,]ssh-mldsa44-ed25519(,|$)'
```

1이면 허용 목록에 있고 0이면 거부합니다. 뒤쪽의 `(,|$)`는 이름이 비슷한 실험판(`…@openssh.com`)을 세지 않으려고 넣었습니다. 이 명령은 기본 sshd의 설정 파일을 읽을 뿐이므로, 실제로 되는지는 7장의 로그인 시험으로 확인합니다. Fedora 45에서는 파일 하나로 켰습니다.

```text
# /etc/ssh/sshd_config.d/10-pqssh.conf
PubkeyAcceptedAlgorithms +ssh-mldsa44-ed25519
```

로그인만 필요하면 이 한 줄로 충분합니다(컨테이너에서 확인). EC2 실험에서는 5장의 호스트 키까지 보려고 `HostKeyAlgorithms +ssh-mldsa44-ed25519`도 함께 넣었습니다.

sshd는 먼저 읽은 값을 쓰므로 파일 이름이 배포판의 `40-redhat-crypto-policies.conf`보다 앞이어야 합니다. 대신 이렇게 적은 항목에는 배포판 정책이 더는 적용되지 않습니다. `+`는 배포판 목록이 아니라 OpenSSH의 기본 목록에 더하기 때문입니다. 기본 정책(`DEFAULT`)에서는 `webauthn-sk-ecdsa` 계열 형식 두 개가 함께 허용됐습니다. **`FIPS` 정책을 쓰는 서버에는 이 방법을 쓰지 마세요.** 컨테이너에서 해 보니 정책이 막아 둔 `ssh-ed25519`와 보안 키 형식까지 다시 허용됐습니다. 적용한 뒤 `sudo sshd -t && sudo systemctl reload sshd`로 반영합니다.

Fedora를 **클라이언트**로 쓸 때도 같은 정책이 막습니다. 컨테이너에서 새 키를 받는 서버에 접속해 보니 `ssh`가 `Skipping ssh-mldsa44-ed25519 key`를 남기고 키를 내밀지 않았습니다. 그 서버용 `~/.ssh/config` 항목에 `PubkeyAcceptedAlgorithms +ssh-mldsa44-ed25519`를 넣어야 합니다. 7장의 3단계에서 이 문제를 걸러 냅니다.

### AL2023에서 꼭 써야 한다면

기본 sshd를 바꾸지 않고 10.6을 다른 포트에 띄울 수 있습니다. [빌드 스크립트](/assets/data/ec2-post-quantum-ssh-login-key/scripts/remote/build-openssh.sh)가 서명 확인부터 systemd 등록까지 합니다. 하지만 직접 빌드한 sshd는 **보안 업데이트도 직접** 해야 합니다. 10.6p2는 musl libc를 쓰고 PAM을 끈 Linux의 비밀번호 인증 우회를 막으려고 10.6p1이 나온 지 한 달 만에 나왔습니다. AL2023의 이 빌드는 그 조건에 해당하지 않지만, 이런 수정이 나올 때마다 직접 판단하고 다시 빌드해야 합니다. 이 스크립트가 2222번 포트용으로 만드는 ED25519 호스트 키는 `/opt` 아래에 있어 cloud-init이 지우지 않습니다. 이 서버로 AMI를 만들면 **복제본이 모두 같은 호스트 키를 갖게 되니** AMI를 뜨기 전에 지우고 복제본마다 새로 만들어야 합니다. 저는 시험용으로만 권합니다.

<div class="callout"><strong>확인 문제 3</strong><code>ssh -V</code>가 10.6p1인 서버에서 새 키가 거부됩니다. <code>authorized_keys</code>에는 줄이 있습니다. 어떤 명령으로 확인할까요?
<details><summary>정답 보기</summary><code>sudo sshd -T</code>의 <code>PubkeyAcceptedAlgorithms</code>에 <code>ssh-mldsa44-ed25519</code>가 있는지 봅니다. 배포판 정책이 뺐을 수 있습니다.</details></div>

<h2 id="hostkey">5. 첫 부팅과 AMI 복제 뒤의 호스트 키</h2>

이번에는 서버가 자신을 증명하는 쪽입니다. OpenSSH 10.6의 sshd는 `/etc/ssh/ssh_host_mldsa44_ed25519_key`를 기본 호스트 키 목록에 넣습니다. 그런데 EC2에서 처음 켠 Fedora 45와 Ubuntu 27.04 개발판에는 **그 파일이 없었습니다.** 오류도 없습니다. sshd는 있는 키만 제시하고, 접속은 기존 키로 잘 됩니다.

EC2 이미지에서는 cloud-init이 첫 부팅 때 호스트 키를 만드는데, 새 종류를 아직 모릅니다. Ubuntu와 QEMU 환경에서 올라온 [이슈 #7435](https://github.com/canonical/cloud-init/issues/7435)의 내용이 EC2에서도 그대로 재현됐습니다.

직접 만들어 두면 어떨까요? `ssh-keygen -A`는 빠진 호스트 키만 만들어 줍니다. 만든 다음 AMI를 뜨고, 그 AMI로 새 인스턴스를 켰습니다.

| 상태 | AL2023 + 10.6 | Fedora 45 | Ubuntu 27.04 개발판 |
|---|---|---|---|
| 첫 부팅 | 없음(10.6 설치 전) | 없음 | 없음 |
| 직접 만든 뒤 | 있음 | 있음 | 있음 |
| 그 AMI로 켠 복제본 | **지워짐** | **지워짐** | **지워짐** |
| 복제본의 user data에 `ssh-keygen -A` | 시험 안 함 | 시험 안 함 | **있음** |

```text
util.py[DEBUG]: Attempting to remove /etc/ssh/ssh_host_mldsa44_ed25519_key
```

복제본마다 다른 호스트 키를 갖게 하려고 cloud-init이 옛 키를 지우는 것은 옳은 동작입니다. 문제는 **지우기는 하는데 다시 만들지는 않는다**는 점입니다. 삭제를 끄는 `ssh_deletekeys: false`로 피하지 마세요. 모든 복제본이 같은 호스트 키를 나눠 갖게 됩니다. 복제본마다 새로 만들게 하는 편이 맞습니다.

```yaml
#cloud-config
runcmd:
  - ssh-keygen -A
  - systemctl restart ssh
```

위 예제는 Ubuntu용입니다. **Fedora 45는 키를 만드는 것만으로 부족합니다.** 컨테이너에서 키만 만들어 두니 sshd가 새 키를 제시하지 않았고, 4장의 설정 파일에 `HostKeyAlgorithms +ssh-mldsa44-ed25519`를 더한 뒤에야 제시했습니다. 호스트 키도 같은 암호화 정책이 막는 것입니다.

호스트 키가 생겨도 클라이언트는 여전히 `ssh-ed25519`를 먼저 골랐습니다. 새 키로 서버를 확인하려면 클라이언트 설정에 `HostKeyAlgorithms ^ssh-mldsa44-ed25519`를 넣고(목록 맨 앞에 두라는 뜻), 새 호스트 키를 `known_hosts`에 등록해야 합니다. 이때 지문은 접속 화면에서 그냥 받아들이지 말고 Session Manager로 들어가 확인하세요.

<div class="callout"><strong>확인 문제 4</strong>골든 AMI를 만들기 전에 <code>ssh-keygen -A</code>를 실행해 두었습니다. 이 AMI로 켠 서버 100대는 양자내성 호스트 키를 갖게 될까요?
<details><summary>정답 보기</summary>시험한 버전에서는 아닙니다. cloud-init이 새 인스턴스의 첫 부팅에서 지우고 다시 만들지 않습니다. AMI가 아니라 각 인스턴스의 첫 부팅에서 만들어야 합니다.</details></div>

<h2 id="cost">6. 23배 긴 키의 접속 시간</h2>

<figure class="diagram" id="fig-cost">
  <a href="/assets/pq-ssh-cost.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/pq-ssh-cost-mobile.svg" width="360" height="762">
    <img class="pq-ssh-figure" src="/assets/pq-ssh-cost.svg" width="960" height="612" loading="lazy" alt="공개 키 한 줄은 ED25519 80글자, mldsa44-ed25519 1,848글자. 서명은 64바이트와 2,484바이트. 접속 1회에 보낸 양은 2,828바이트와 7,916바이트. 접속 시간 중앙값은 Ubuntu 27.04 개발판에서 225.5와 224.2밀리초, AL2023에 직접 빌드한 10.6p2에서 229.9와 230.0밀리초로, 차이를 구분할 수 없습니다.">
  </picture></a>
  <figcaption>크기는 크게 늘었지만 접속 시간은 구분되지 않았습니다. 굵은 세로선이 중앙값입니다. <a href="/assets/pq-ssh-cost.svg">데스크톱 그림 확대</a> · <a href="/assets/pq-ssh-cost-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

공개 키는 80글자에서 1,848글자로 23배, 서명은 64바이트에서 2,484바이트로 39배 커졌습니다. 접속 한 번에 클라이언트가 보낸 양은 약 5KB 늘었습니다. 계산해 보면 이유가 보입니다. 클라이언트는 공개 키를 **두 번** 보냅니다. "이 키를 받아 주나요?"라고 물을 때 한 번, 서명과 함께 한 번입니다. 형식 이름까지 포함하면 공개 키는 1,320바이트, 서명은 2,428바이트 늘었습니다. 공개 키의 두 배에 서명을 더하면 5,068바이트로, 측정한 차이 5,088바이트와 거의 같습니다.

시간은 `ssh 서버 true`가 끝날 때까지를 두 키로 번갈아 30번씩 쟀습니다. 키 교환은 `mlkem768x25519-sha256`, 호스트 키는 `ssh-ed25519`로 고정해 사용자 키만 다르게 했습니다. 단위는 밀리초입니다.

| 서버 | 사용자 키 | 중앙값 | P95 | 최소 | 최대 |
|---|---|---|---|---|---|
| Ubuntu 27.04 개발판 | ED25519 | 225.5 | 232.6 | 218.9 | 234.0 |
| Ubuntu 27.04 개발판 | mldsa44-ed25519 | 224.2 | 232.8 | 216.9 | 233.0 |
| AL2023 + 10.6p2 | ED25519 | 229.9 | 257.9 | 202.1 | 258.8 |
| AL2023 + 10.6p2 | mldsa44-ed25519 | 230.0 | 259.1 | 191.5 | 259.5 |

두 서버 모두 중앙값 차이가 1.3ms 이하로, 한 번 한 번의 흔들림보다 훨씬 작습니다. 같은 서브넷에서 잰 값이라 왕복 시간이 긴 회선은 다를 수 있습니다. 적어도 이 조건에서는 접속 속도가 전환을 미룰 이유가 되지 않았습니다.

크기가 문제 되는 곳은 따로 있습니다. 3장의 키 페어 API처럼 **짧은 키를 가정하고 정해 둔 길이 한도**입니다. 키를 저장하는 데이터베이스 칼럼, 배포 도구의 입력칸, 사내 키 관리 화면도 **주석까지 포함해 2,000글자 이상**을 받는지 확인해 두세요. 1,848글자는 주석을 뺀 길이입니다.

<h2 id="switch">7. 잠기지 않는 전환 순서</h2>

원칙은 하나입니다. **새 키만으로 들어가 보기 전에는 옛 키를 지우지 않습니다.** Ubuntu 27.04 개발판 서버 한 대에서 새 키 추가, 확인, 옛 키 제거, 재부팅 순서로 바꿔 봤습니다. 아래에는 다른 환경에서 잠기지 않도록 확인할 점을 더했습니다.

**0단계. 되돌아올 길을 확보합니다.** 지금 접속한 세션을 끝날 때까지 닫지 않습니다. 가능하면 Session Manager처럼 SSH 키가 필요 없는 길도 열어 둡니다. SSM Agent와 인스턴스의 IAM 역할이 필요하고 잠긴 뒤에는 준비하기 어려우니, 지금 한 번 접속해 봅니다.

**1단계. 서버가 받을 수 있는지 먼저 봅니다.** 4장의 `sshd -T` 명령이 1을 돌려줘야 합니다. 0이면 여기서 멈춥니다.

**2단계. 새 키를 추가합니다.** 옛 키는 그대로 둡니다.

```bash
ssh -i ~/.ssh/id_ed25519 ubuntu@서버 \
  'f=~/.ssh/authorized_keys; [ -z "$(tail -c1 $f)" ] || echo >> $f; cat >> $f' \
  < ~/.ssh/id_mldsa44_ed25519.pub
```

가운데 줄은 파일이 줄바꿈 없이 끝났을 때 줄바꿈을 먼저 넣습니다. 이 처리가 없으면 새 키가 옛 키와 한 줄로 붙어, 옛 키까지 못 쓰게 될 수 있습니다.

**3단계. 새 터미널에서 새 키만으로 로그인합니다.** 그냥 접속하면 ssh-agent나 설정 파일의 옛 키로 들어가고도 성공으로 착각할 수 있습니다. 그래서 다른 키를 모두 끕니다.

```bash
ssh -v -F /dev/null -i ~/.ssh/id_mldsa44_ed25519 \
  -o IdentitiesOnly=yes -o IdentityAgent=none \
  -o PreferredAuthentications=publickey ubuntu@서버 true 2>&1 \
  | grep -E 'Offering|Server accepts|Authenticated|Permission denied'
```

`Server accepts key: … MLDSA44-ED25519`와 `Authenticated to`가 나오면 통과입니다. `-F /dev/null`은 `~/.ssh/config`와 `/etc/ssh/ssh_config`를 모두 무시하므로, 배스천이나 다른 포트를 쓴다면 `-J`와 `-p`를 직접 적습니다.

그래서 이 시험만으로는 부족합니다. `~/.ssh/config`의 **이 서버용 `Host` 항목에만** `IdentityFile ~/.ssh/id_mldsa44_ed25519`를 적습니다. `Host *`처럼 여러 서버가 함께 쓰는 항목의 옛 키를 새 키로 바꾸면, 아직 ED25519만 받는 AL2023 같은 서버에 못 들어갈 수 있습니다. 그다음 **평소 설정이 새 키를 막지 않는지** 한 번 더 봅니다.

```bash
ssh -v -i ~/.ssh/id_mldsa44_ed25519 \
  -o IdentitiesOnly=yes -o IdentityAgent=none -o ControlPath=none \
  -o PreferredAuthentications=publickey ubuntu@서버 true 2>&1 \
  | grep -E 'Skipping|Offering|Server accepts|Authenticated|Permission denied'
```

여기서도 `Server accepts key: … MLDSA44-ED25519`가 나와야 다음으로 갑니다. Fedora 45 컨테이너의 클라이언트는 앞의 시험을 통과하고도 이 시험에서 `Skipping`과 `Permission denied`를 냈습니다. 이 상태로 옛 키를 지우면 평소 쓰던 `ssh` 명령으로는 들어갈 수 없습니다. 4장의 클라이언트 설정을 먼저 넣으세요. 이 서버에 접속하는 **다른 사람과 배포 도구**도 새 키로 들어오는지 같은 방법으로 확인합니다.

**4단계. 새 키로 연 세션에서 옛 키 줄을 지웁니다.** 첫 명령으로 새 키 세션을 열고, 그 안에서 백업을 남긴 뒤 편집기로 옛 키 한 줄만 지웁니다. `nano`가 없으면 `vi`를 씁니다. 0단계의 세션은 6단계가 끝날 때까지 닫지 않습니다.

```bash
ssh -F /dev/null -i ~/.ssh/id_mldsa44_ed25519 \
  -o IdentitiesOnly=yes -o IdentityAgent=none ubuntu@서버
```

```bash
# 위에서 연 서버 세션 안에서
cp ~/.ssh/authorized_keys ~/.ssh/authorized_keys.bak
nano ~/.ssh/authorized_keys
```

**5단계. 새 키로 다시 들어가 봅니다.** 줄을 잘못 지우면 새 키까지 못 쓰게 됩니다. 새 터미널에서 3단계의 첫 번째 명령을 다시 실행하고, 이어서 평소 설정 그대로 `ssh -o ControlPath=none ubuntu@서버`로도 들어가 봅니다. `ControlPath=none`은 열어 둔 세션의 연결을 재사용해 인증 없이 성공하는 일을 막습니다. 하나라도 실패하면 열어 둔 세션에서 `cp ~/.ssh/authorized_keys.bak ~/.ssh/authorized_keys`로 되돌립니다.

**6단계. 옛 키만으로 접속해 거부되는지 확인합니다.** 3단계의 첫 번째 명령에서 `-i`만 옛 키로 바꿉니다. `Offering` 다음에 `Permission denied`가 나와야 거부된 것입니다. `Permission denied`가 없으면 접속 자체가 실패했을 수 있으니 판단을 미룹니다. 배스천을 거친다면 그 앞의 주소가 대상 서버인지도 확인합니다. 실패를 짧은 간격으로 되풀이하면 OpenSSH 9.8 이상의 sshd가 그 주소의 접속을 잠시 막을 수 있으니 몇 초씩 쉬어 가며 시험하세요.

**7단계. 다른 계정에 남은 옛 키를 찾습니다.** 6단계의 결과는 접속한 계정 하나에만 해당합니다. cloud-init은 [같은 키를 root의 `authorized_keys`에도](https://github.com/canonical/cloud-init/blob/26.2/cloudinit/config/cc_ssh.py) 넣습니다. 기본값에서는 안내문만 보여 주고 끊는 제한이 붙습니다. 다른 계정에 옛 키를 넣어 둔 서버도 있습니다. 주석은 서버마다 다를 수 있으니 옛 공개 키의 두 번째 칸(`AAAA…`) **전체**로 찾습니다. 앞부분은 다른 ED25519 키와 같습니다.

```bash
sudo sh -c 'grep -rlF "옛 공개 키의 두 번째 칸 전체" /root/.ssh /home/*/.ssh'
```

`sh -c`로 감싸지 않으면 `*`가 일반 사용자 권한으로 풀려, 읽을 수 없는 계정이 오류 없이 빠질 수 있습니다. 4단계에서 만든 `.bak`도 결과에 나옵니다. sshd는 이 파일을 읽지 않으니 전환을 마친 뒤 지우면 됩니다. 홈 디렉터리가 `/home` 밖에 있거나 sshd 설정의 `AuthorizedKeysFile`을 바꿨다면 그 위치도 봅니다.

찾은 옛 키는 계정에 따라 다르게 정리합니다. SSH로 직접 로그인하는 계정이면 그 계정으로 2~6단계를 되풀이합니다. root처럼 직접 로그인하지 않는 계정에는 새 키를 넣지 말고, 0단계의 다른 길과 `sudo`가 되는지 확인한 뒤 옛 키 줄만 지웁니다.

아래는 실험에서 확인한 결과입니다.

| 시점 | 새 키만 | 옛 키만 |
|---|---|---|
| 새 키를 추가한 뒤 | 성공 | **성공** |
| 옛 키를 지운 뒤 | 성공 | 거부 |
| 재부팅한 뒤 | 성공 | 거부 |

첫 줄이 중요합니다. **옛 키를 남겨 두면 그 키로 여전히 들어올 수 있습니다.** 새 키를 추가하는 것만으로는 서버가 더 안전해지지 않습니다. yubikey-agent를 만든 Filippo Valsorda의 [표현](https://words.filippo.io/yubikey-agent-pqc/)을 빌리면 인증은 가장 약한 선택지만큼만 강합니다.

### 지운 옛 키가 돌아오는 경우

옛 키를 지운 Ubuntu 27.04 개발판 서버로 AMI를 만들고 두 대를 켰습니다. `--key-name`으로 ED25519 키 페어를 지정한 복제본은 **그 키로 다시 로그인됐습니다.** 새 인스턴스의 첫 부팅에서 cloud-init이 키 페어의 공개 키를 `authorized_keys`에 다시 넣기 때문입니다. 키 페어를 지정하지 않은 복제본은 새 키만 받았습니다. 전환을 끝냈다면 시작 템플릿과 Auto Scaling 설정의 키 페어 이름과 user data에 적힌 옛 키도 정리 대상입니다.

<div class="callout warn"><strong>키 페어부터 빼지 마세요</strong>새 키가 들어 있지 않은 AMI를 쓰면 새로 뜨는 서버에 로그인 키가 하나도 없게 됩니다. 새 키가 든 AMI나 <code>runcmd</code>로 <strong>키 페어 없이</strong> 시험 인스턴스를 켜고, 새 키로 들어가 본 다음에 빼세요. 키 페어 없이 <code>runcmd</code>만 쓰는 방법은 이번에 시험하지 않았습니다.</div>

EC2 Instance Connect를 켜 둔 서버도 IAM 권한이 있는 사람은 ED25519 임시 키로 들어올 수 있습니다.

<div class="callout"><strong>확인 문제 5</strong>새 키를 추가하고 <code>ssh ubuntu@서버</code>를 쳤더니 잘 들어갑니다. 옛 키를 지워도 될까요?
<details><summary>정답 보기</summary>아직 아닙니다. ssh-agent나 설정 파일의 옛 키로 들어갔을 수 있습니다. 새 키만 내밀게 한 명령과 평소 설정으로 한 명령 모두에서 <code>MLDSA44-ED25519</code>로 인증된 것을 본 다음에 지웁니다.</details></div>

<h2 id="decision">8. 지금 할 일과 기다릴 일</h2>

| 구분 | 대상 | 할 일 |
|---|---|---|
| **지금** | AL2023의 키 교환 | 지금 정책 뒤에 `:PQ`를 붙여(기본이면 `DEFAULT:PQ`) 시험 서버부터 적용 |
| **지금** | GitLab처럼 새 키를 받는 서비스 | 새 키를 따로 만들어 등록하고, 확인한 뒤 옛 키 제거 |
| **지금** | user data로 키를 넣는 자동화 | 새 형식이 조용히 버려진다는 사실을 공유하고, 옛 키나 Session Manager를 함께 유지 |
| **지금** | 키를 저장하는 사내 도구 | 주석을 포함해 2,000글자 이상을 받는지 확인 |
| **시험만** | OpenSSH 10.6 이상 서버의 사용자 키 | `sshd -T`로 허용 목록을 보고 7장 순서로 전환 |
| **기다림** | 키 페어, EC2 Instance Connect | AWS가 형식을 지원할 때까지 ED25519 유지 |
| **기다림** | AL2023 기본 sshd의 사용자 키 | 10.6 이상 패키지가 나올 때까지 ED25519 유지. 나온 뒤에도 허용 목록부터 확인 |
| **기다림** | 호스트 키 자동 생성 | cloud-init 수정판. 급하면 5장의 방법으로 첫 부팅에 생성 |

처음 질문의 답은 이렇습니다. 같은 키를 EC2에 등록하면 **키 페어 단계에서 거부됩니다.** `authorized_keys`에 직접 넣을 수는 있지만, AL2023의 기본 sshd는 아직 그 키를 읽지 못합니다. 그래도 괜찮습니다. 로그인 키는 급하지 않습니다. 오늘은 키 교환을 켜고, 로그인 키는 막히는 곳이 풀리는 대로 순서를 지켜 옮기면 됩니다.

<h2 id="scope">9. 측정 범위와 비용</h2>

| 구분 | 항목 |
|---|---|
| 직접 잰 것 | 두 등록 API의 응답과 길이 경계, 네 서버의 경로별 로그인, 첫 부팅과 AMI 복제본의 호스트 키, AL2023의 `DEFAULT:PQ` 전후 키 교환, 키와 서명 크기, 접속 시간(서버 2종 × 키 2종 × 30회), 전환 순서와 재부팅 |
| 컨테이너에서만 잰 것 | OpenSSH 10.5p1의 실험판 키와 10.5p1 서버의 정식판 키 거부, Ubuntu 26.10의 cloud-init, Fedora 클라이언트가 새 키를 건너뛰는 동작, Fedora에서 `+` 설정이 정책별로 더 허용하는 형식, Fedora 기본 정책의 호스트 키 제시 여부, AL2023 sshd의 거부 로그, `DEFAULT:PQ` 전후의 sshd 설정 차이 |
| 문서로만 확인한 것 | 키 페어와 EC2 Instance Connect의 지원 형식, 저장 후 해독 위험의 설명, GitLab의 지원, cloud-init 수정안의 상태, cloud-init이 root에 넣는 키(소스) |
| 확인하지 못한 것 | 키 페어 API의 내부 검사 방식, 키 페어 없이 `runcmd`만으로 넣은 키의 로그인, EC2에서 정책을 되돌리는 동작, 다른 리전, 콘솔 화면, Ubuntu 27.04 정식판, Windows, 하드웨어 보안 키, SSH 인증서, 왕복 시간이 긴 회선, EC2 Instance Connect Endpoint |

등록과 로그인 시험은 조합마다 1~3회로, 성공과 거부가 갈리는지만 봤습니다. P95는 30개 중 29번째로 작은 값입니다. 접속 시간에는 `ssh` 프로세스를 띄우고 원격에서 `true`를 실행하는 시간이 들어 있습니다. 인스턴스는 모두 t4g.small입니다.

실험용 키만 새로 만들어 썼고, 개인 키는 클라이언트 인스턴스 밖으로 꺼내지 않았습니다. SSH 인바운드는 클라이언트의 보안 그룹만 허용했고 퍼블릭 IP는 쓰지 않았습니다. 끝난 뒤 인스턴스 8대, AMI 3개와 스냅샷, 키 페어, 보안 그룹, IAM 역할을 지우고 조회로 확인했습니다([teardown.txt](/assets/data/ec2-post-quantum-ssh-login-key/measured/teardown.txt)). 비용은 t4g.small 단가(시간당 $0.0208)와 디스크, 스냅샷, NAT 데이터 처리를 더해 **$0.3 이하**로 추정합니다. NAT를 지난 데이터양은 재지 않았습니다.

<h2 id="refs">10. 참고 자료</h2>

- OpenSSH: [릴리스 노트(10.6, 10.6p2)](https://www.openssh.com/releasenotes.html) · [양자내성 암호 설명과 FAQ](https://www.openssh.org/pq.html)
- AWS: [EC2 키 페어 만들기와 가져오기](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/create-key-pairs.html) · [EC2 Instance Connect 접속 방법](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-instance-connect-methods.html) · [SendSSHPublicKey API](https://docs.aws.amazon.com/ec2-instance-connect/latest/APIReference/API_SendSSHPublicKey.html) · [AL2023의 PQ 정책](https://docs.aws.amazon.com/linux/al2023/ug/crypto-policies-pq.html)
- cloud-init: [사용자 키 이슈 #7303](https://github.com/canonical/cloud-init/issues/7303) · [수정안 #7434](https://github.com/canonical/cloud-init/pull/7434) · [호스트 키 이슈 #7435](https://github.com/canonical/cloud-init/issues/7435)
- 도입 사례와 토론: [GitLab.com의 양자내성 SSH 키](https://about.gitlab.com/blog/gitlabcom-now-supports-post-quantum-ssh/) · [Hacker News 토론](https://news.ycombinator.com/item?id=50961089) · [yubikey-agent의 양자내성 키](https://words.filippo.io/yubikey-agent-pqc/)
- 함께 읽기: [AWS 양자내성 TLS 점검](/aws-post-quantum-tls-alb/)
- 이 글의 [재현 스크립트와 원자료](/assets/data/ec2-post-quantum-ssh-login-key/README.md)
