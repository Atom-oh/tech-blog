"""policies/ 의 .cedar 파일을 읽어 자리 표시를 실제 값으로 바꾼다. 배포와 로컬 검사가 같은 파일을 쓴다."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "policies"
ROLES = {"CS_ROLE": "re-12-agent-cs", "MANAGER_ROLE": "re-12-agent-manager", "READONLY_ROLE": "re-12-agent-readonly"}


def load(style, gateway_arn, account):
    texts = {}
    for path in sorted((ROOT / style).glob("*.cedar")):
        text = path.read_text(encoding="utf-8").replace("GATEWAY_ARN", gateway_arn)
        for mark, role in ROLES.items():
            text = text.replace(f'"{mark}"', f'"arn:aws:sts::{account}:assumed-role/{role}"')
        texts[path.stem] = text
    return texts
