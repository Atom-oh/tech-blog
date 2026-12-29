# 심각도 점수만 본 패치 순서의 빈틈: 스크립트와 원자료

[본문](/patch-order/)의 숫자를 만든 스크립트와 결과입니다. 자료는 2026년 12월 26일(UTC)에 받았습니다. AWS 자원과 계정의 취약점 결과는 쓰지 않았습니다. 익스플로잇 코드나 공격 절차는 없습니다.

## 내 목록의 순서만 다시 매기려면

```bash
python3 scripts/patch_order.py examples/cves.txt        # 한 줄에 CVE 하나, 쉼표 뒤 CVSS는 선택
python3 scripts/patch_order.py examples/inspector.csv   # Amazon Inspector CSV 보고서
```

Python 3.9 이상이면 됩니다. KEV(약 2MB)와 EPSS(약 3MB) 파일을 받아 로컬에서 맞추므로 내 목록은 전송하지 않습니다. 미리 받은 파일은 `--kev`, `--epss`로 지정합니다. 종료 코드는 0 모두 조회함, 1 입력 오류, 2 확인 불가가 있음입니다. 하루에 한 번이면 충분합니다.

## 실험을 다시 하려면

```bash
./scripts/fetch.sh ~/patch-order-data                                  # 약 3GB를 읽고 약 150MB를 저장
python3 -I scripts/analyze.py ~/patch-order-data /tmp/patch-order-out  # 약 15초(16코어)
python3 -I scripts/explore.py ~/patch-order-data /tmp/patch-order-out  # 사후 탐색
# 확인용 숫자. NVD 공식 2026년 파일(약 59MB)을 먼저 받으세요
python3 -I scripts/checks.py ~/patch-order-data nvdcve-2.0-2026.json.gz /tmp/patch-order-out
python3 scripts/render.py measured/summary.json <assets 폴더>           # 그림
```

`curl`, `gzip`, Python 3.9 이상이 필요합니다. KEV는 과거 판을 주소로 받을 수 없어 최신판을 받습니다. 새로 오른 항목은 마지막 등재일(`analyze.py`의 `END`) 뒤라 18회차의 채점에는 들어가지 않지만, KEV 전체의 비율은 달라집니다. CISA가 과거 항목을 고치거나 지우면 채점도 달라질 수 있습니다.

## 파일

| 파일 | 내용 |
|---|---|
| `plan.md` | 결과를 보기 전에 고정한 규칙과 판정 기준 |
| `snapshots.tsv` | 날짜별 NVD 미러 커밋, EPSS 파일의 모델 버전, 건수, sha256 |
| `measured/summary.json` | 본문의 집계, 검정, 95% 구간, 민감도 |
| `measured/rounds.json` | 회차별 후보 수, 고친 수, 점수가 없던 수 |
| `measured/targets.tsv` | 새로 KEV에 오른 494개(채점 대상 243개). `after_cut`은 기준일의 NVD 스냅샷에 없던 것 |
| `measured/explore.json` | 계획에 없던 추가 계산 |
| `measured/kev-chain.tsv` | KEV 설명에 이어 쓴다는 말과 다른 CVE가 함께 있는 항목 |
| `measured/checks.json` | 회차별 9.8점 CVE 수, 미러와 NVD 공식 2026년 파일의 비교(`scripts/checks.py`) |
| `measured/sharepoint-epss.tsv` | 본문 2장 두 취약점의 날짜별 EPSS |

KEV 2026.12.23판의 sha256은 `a3f9e35384b410faf0a31248ec922163be10495022af76ba2086c2890a20ca4b`입니다.

## 자료의 이용 조건

받은 원본 파일은 저장소에 넣지 않았습니다. 채점 대상의 값과 집계만 공개합니다.

- **KEV**: [CC0 1.0](https://www.cisa.gov/sites/default/files/licenses/kev/license.txt). CISA나 DHS가 이 글을 보증하지 않습니다.
- **NVD**: 공공 서비스로 제공되는 자료입니다. This product uses the NVD API but is not endorsed or certified by the NVD. 이 글은 NVD API를 직접 부르지 않고 그 결과를 옮긴 [미러](https://github.com/fkie-cad/nvd-json-data-feeds)를 읽었습니다. 고른 점수와 집계는 이 글이 만든 것입니다.
- **CVE**: [CVE 이용 조건](https://www.cve.org/Legal/TermsOfUse). CVE는 The MITRE Corporation의 등록 상표입니다.
- **EPSS**: FIRST가 [무료로 공개](https://www.first.org/epss/data)하는 점수입니다. 출처 표기: "See EPSS at https://www.first.org/epss". FIRST의 [이용 약관](https://www.first.org/about/policies/terms)은 취약점 공개, 침해 대응, 예방 보안 목적의 이용과 배포를 허용합니다.
