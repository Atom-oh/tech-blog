# 사기 탐지 기준값의 대가: 스크립트와 원자료

[본문](/fraud-threshold-cost/)의 숫자와 출력을 만든 스크립트와 원자료입니다. 2026년 12월 27일(한국 시각)에 Arm 리눅스 서버에서 쟀습니다. AWS 자원을 만들지 않습니다.

## 내 자료로 기준값을 고르려면

Python 3.9 이상만 있으면 됩니다. 설치할 것이 없습니다.

```bash
cd scripts
python3 threshold.py ../measured/pick.csv.gz --check ../measured/final.csv.gz --miss 100 --block 1 --review 0.5
python3 threshold.py --help
```

- CSV에는 `score`(높을수록 의심)와 `label`(사기 1, 정상 0) 열이 있어야 합니다. 다른 열은 무시합니다.
- 기준값은 첫 파일에서만 고릅니다. `--check`에는 더 나중의 자료를 넣으세요.
- `--human 0.9`를 붙이면 사람이 90%만 맞힌다고 가정합니다. 사기와 정상을 똑같은 비율로 틀린다고 계산합니다.
- 손해액은 모든 사기에 똑같이 적용합니다. 건마다 금액이 크게 다르면 금액대별로 나눠 돌리세요.

## 측정을 다시 하려면

Python 3.12 이상이 필요합니다. 자료 151MB를 받고, 계산은 CPU 8개에서 1분쯤 걸립니다. Arm 리눅스에서만 확인했습니다.

```bash
cd scripts
./get-data.sh ../my-run
python3.12 -m venv ../my-run/venv
../my-run/venv/bin/pip install -r requirements.txt
for s in pick final split; do
  ../my-run/venv/bin/python measure.py $s ../my-run/creditcard.csv ../my-run
done
mkdir -p ../my-run/figures
python3 render.py ../my-run ../my-run/figures
```

`pick`이 기준값을 `choices.json`에 고정하고, `final`은 그 파일을 읽어 마지막 12시간을 채점합니다.

## 파일

| 파일 | 내용 |
|---|---|
| `plan.md` | 측정 전에 고정한 조건과 예측, 측정 뒤에 고친 것 |
| `scripts/threshold.py` | 내 손해액으로 기준값을 고르는 스크립트 |
| `scripts/get-data.sh`, `measure.py`, `render.py` | 자료 받기, 측정, 그림 |
| `measured/pick.csv.gz`, `final.csv.gz` | 가운데와 마지막 구간의 거래마다 한 줄. `time` 첫 거래부터의 초, `amount` 금액, `label` 사기 여부, `score` 모델 점수, `rule_hits` 맞은 규칙 수 |
| `measured/choices.json` | 가운데 구간에서 고른 규칙과 기준값, 그 구간의 결과 |
| `measured/summary.json` | 마지막 구간의 결과. 본문과 그림에 쓴 값 |
| `measured/splits.jsonl` | 씨앗 10개, 무작위 나누기 20번(중복을 뺀 것과 남긴 것), 라벨을 섞은 대조 3번. 무작위 나누기에는 마지막 12시간의 거래만 따로 센 값(`late_*`)도 있음 |
| `measured/article-commands.txt` | `threshold.py`의 전체 출력 |

## 자료의 라이선스

원자료는 ULB Machine Learning Group의 [Credit Card Fraud Detection](https://www.kaggle.com/datasets/mlg-ulb/creditcardfraud)입니다. 이 저장소에는 원자료를 싣지 않고 `get-data.sh`가 [TensorFlow 자습서](https://www.tensorflow.org/tutorials/structured_data/imbalanced_data)의 사본을 받아 지문을 확인합니다.

`measured/pick.csv.gz`와 `final.csv.gz`는 이 데이터베이스에서 시각, 금액, 사기 여부를 옮기고 점수를 더한 것이라 원자료와 같은 [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/)으로 공개합니다. 내용의 권리는 [Database Contents License 1.0](https://opendatacommons.org/licenses/dbcl/1-0/)을 따릅니다.
