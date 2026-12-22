# 시크릿 없는 외부 API 호출: 측정 자료

[본문](/eks-secretless-external-api/)에 쓴 스크립트, 매니페스트, 정책, 원본 결과입니다. 측정은 2026년 12월 22일 UTC 06시 55분부터 10시 55분까지 서울 리전(ap-northeast-2)에서 했습니다. 계정 ID는 `<ACCOUNT_ID>`, provider issuer의 앞부분은 `<PROVIDER_ID>`로 바꿨고, 리소스 ID·사설 IP·노드 이름·요청 ID·로컬 경로도 자리 표시로 가렸습니다. JWT와 API 키 원문은 어디에도 남기지 않았습니다. `jti`는 토큰의 일련번호일 뿐이고, 해당 토큰은 모두 만료됐습니다. API 키는 이 측정에서 만든 임의 값이며 `key_id`는 해시의 앞 8자리입니다.

| 폴더 | 내용 |
|---|---|
| `scripts/` | `env.sh`(변수), `setup.sh`·`connect.sh`·`deploy.sh`(만들기), `allow.sh`·`tpl_reps.sh`·`role_deny.sh`·`long_act.sh`(회수), `rotate.sh`(API 키 교체), `admin.sh`(외부 API 쪽 변경), `collect.sh`, `teardown.sh`(삭제와 not found 확인), `analyze.py`(지연·갱신·거부·회수·API 키 숫자. CloudTrail 대조, 비용, JWKS 시각은 계산하지 않음), 그림 생성기 `render_*.py`, 민감 값 가리기 `sanitize.py` |
| `scripts/pod/` | Pod 안에서 돈 코드. `api.py`가 외부 API이고 나머지는 부르는 쪽 |
| `manifests/`, `policies/` | Pod·Service 정의, 역할 정책과 attestation 정책, 회수용 Deny |
| `results/` | `0-` 환경 확인, `1-` 지연, `2-watch-` 떠 있는 Pod의 긴 관찰(gzip, `analyze.py`가 그대로 읽음), `3-` 거부와 만료, `4-` 회수, `5-` API 키, `6-` CloudTrail 대조, `7-` 에이전트 로그 발췌와 provider 삭제 뒤 JWKS 응답, `teardown*` 삭제 기록, `analysis.json` 계산 결과 |

다시 계산하기:

```bash
python3 scripts/analyze.py results > analysis.json
python3 scripts/render_revoke.py analysis.json .
python3 scripts/render_renew.py results .
```

다시 측정하기: 기존 VPC와 사설 서브넷, AWS CLI 2.44.5 이상이 필요합니다. `source env.sh`로 시작해 `setup.sh`의 `iam → wid → cluster → nodes → addons → assoc`, `connect.sh`, `deploy.sh` 순서로 돌립니다. 각 스크립트는 `EXPECTED_ACCOUNT`가 현재 계정과 다르면 멈춥니다(`setup.sh`, `teardown.sh`).

## 원자료를 읽을 때 주의할 점

- `4-template-recreated-old-pod.jsonl`을 재는 동안 같은 template을 네 번 더 지웠다가 만들었습니다. 지운 시각은 `4-template-delete-actions.jsonl`, 다시 만든 시각은 `4-template-recreate-actions.jsonl`(`done`은 만들기가 끝난 시각)에 있습니다. `analyze.py`는 삭제 API가 응답한 때부터 다시 만들기가 끝난 때까지를 template이 없던 시간으로 셉니다.
- `6-cloudtrail-jti-match.json`의 `query_window_utc`는 조회한 창이고, 실제로 읽은 이벤트는 `events_first_utc`~`events_last_utc`의 300건입니다. CloudTrail 원본은 계정 정보가 많아 싣지 않았습니다.
- `4-allowlist-*`의 시간은 허용 목록을 프로세스 하나의 메모리에 둔 `api.py` 기준입니다. 폴러의 호출 간격이 67~80ms(대기 20ms 포함)라서, 5~69ms는 다음 호출까지의 간격입니다. 5번 모두 변경 뒤 첫 호출이 403이었습니다.
- `4-role-deny-pilot-*`은 60초 간격으로 넣고 뺀 예비 측정입니다. 정책이 퍼지기 전에 되돌려 결론에 쓰지 않았습니다. 본문은 300초 간격의 `4-role-deny-poll-*`입니다. 예비 측정 때문에 `2-watch-role.jsonl.gz` 앞부분에도 거부가 섞여 있습니다.
- `1-latency-socket.jsonl`의 첫 실행은 audience 10개 한도에 걸렸습니다. 거절된 호출은 지연 표본에서 뺐습니다.
- 처음 외부 API 서버는 응답을 두 번에 나눠 보내 약 50ms가 더 걸렸습니다. 고친 서버를 따로 띄워 다시 잰 값이 `1-latency-api.jsonl`입니다. `2-watch-*`, `3-expiry-boundary`, `4-allowlist-*`는 고치기 전 서버로 쟀습니다.
- `2-watch-*`의 폴러는 5초(main) 또는 10초 간격이라, 긴 관찰의 시각에는 그만큼의 오차가 있습니다.
- `bench-1`~`bench-4`(지연과 API 키), `role-2`, `denyrep-2`, `rep-2`~`rep-5`는 `manifests/client.tmpl.yaml`에서 이름과 서비스 계정만 바꿔 띄운 Pod입니다. `tpl_reps.sh`는 2~5회차이고, 1회차는 같은 동작을 `rep-1`에서 따로 돌린 뒤 `4-template-delete-poll.jsonl`에 `rep` 번호로 합쳤습니다.
