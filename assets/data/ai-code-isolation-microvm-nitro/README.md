# AI가 만든 코드는 어디서 돌려야 할까: 측정 자료

[본문](/ai-code-isolation-microvm-nitro/)의 숫자를 만든 스크립트, 매니페스트, 원본 결과입니다. 측정은 2026년 12월 20일 UTC 05시 58분~08시에 했습니다. 계정 ID, 암호문, 생성된 정책 주석, VPC·서브넷·보안 그룹 ID는 `<ACCOUNT_ID>` 같은 자리 표시로 바꿨습니다. 녹화 스크립트, 터미널 기록, 영상 `nitro.mp4`의 로컬 작업 폴더 경로는 `<WORKDIR>`로 바꿨습니다(영상은 녹화 원본에서 경로만 바꿔 다시 렌더링했습니다). 원본 iperf·ping 기록과 `versions.txt`의 사설 IP는 `<NODE_IP>`, `<IPERF_SERVER_POD_IP>`, `<PLAIN_POD_IP>`, `<SANDBOX_POD_IP>`, `<SANDBOX_OPEN_POD_IP>`로 바꿨습니다. EC2 instance ID, NSM `module_id`의 enclave 접미사, node의 `machineID`·`systemUUID`는 같은 길이의 `x`로 가렸습니다(enclave 접미사의 마지막 숫자 1, 2는 두 문서를 구분하는 표시입니다). attestation 결과의 PCR3(IAM 역할)과 PCR4(instance ID)는 원래 값의 hash라서 함께 가렸습니다. 녹화 영상 `nitro.mp4`의 instance ID는 가리지 않았습니다.

| 폴더 | 내용 |
|---|---|
| `microvm/` | 탐침 앱(`app/app.py`, `app/Dockerfile`), 측정 스크립트 `bench.py`, 요약 `summarize.py`, IAM 정책, `CreateMicrovmImage` 응답. 결과: `results/start-suspend-resume.jsonl`(10회), `results/suspend-120s.jsonl`(3회), 이미지 빌드 조회 응답 `results/image-builds.json` |
| `container/` | 작업 PC Docker에서 같은 앱의 시작(`bench.py`, 10회)과 pause/unpause, stop/start(`pause.py`) |
| `eks/` | eksctl 설정, Auto Mode NodeClass·NodePool, 탐침·벤치 Pod, 시작 시간 측정(`startup.py`), 벤치(`bench.sh`, 스로틀 해제는 `bench-open.sh`), 요약(`summarize_bench.py`). 결과: `results/startup.jsonl`, `results/bench-default-summary.txt`, `results/bench-open-summary.txt`, 원본 `results/raw-default/`·`results/raw-open/` |
| `eks/attest/` | attestation 확인(`attest.py`), 문서 검증(`verify.py`), 일반·isolated·confidential Pod 매니페스트, KMS 키 정책, 정책 생성기 출력(`genpolicy.out`), 예상 PCR17 |
| `terminal/` | 녹화에 쓴 스크립트와 터미널 출력 텍스트 |
| `pricing/` | Price List API로 확인한 도쿄 Lambda MicroVMs 단가와 서울 m7g.xlarge 단가 |

`eks/attest/attested_recipient.py`는 [aws-samples/sample-eks-nitro-sandbox](https://github.com/aws-samples/sample-eks-nitro-sandbox)(MIT-0)에서 가져온 파일입니다.

## 다시 돌려 볼 때

- MicroVM: 이미지를 만든 뒤 `microvm/bench.py` 위쪽의 `IMAGE`, `EXEC_ROLE` 값에서 `<ACCOUNT_ID>`와 이름을 바꾸고 `python3 microvm/bench.py 10 out.jsonl`을 실행합니다. 인증 토큰은 메모리에만 두고 파일에 쓰지 않습니다.
- EKS: Kubernetes 1.36 이상의 Auto Mode 클러스터에 `eks/manifests/00-nodepool.yaml`의 자리 표시를 바꿔 적용합니다. 노드 이름을 `20-bench.yaml`의 `nodeSelector`에 넣고 `REPS=5 eks/bench.sh`를 실행합니다.
- confidential Pod는 매니페스트를 바꾸면 정책을 다시 만들어야 하고, 정책이 바뀌면 PCR17과 KMS 키 정책도 함께 바꿔야 합니다.
- 다 쓴 뒤에는 MicroVM 이미지, S3 버킷, 로그 그룹, 클러스터, KMS 키를 지우고 조회 결과가 not found인지 확인합니다.
