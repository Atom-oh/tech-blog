#!/usr/bin/env python3
"""Draw the identity flow figure (desktop 960x620 and mobile 360xN) used in the post.
Values in the boxes are the ones observed in this measurement (identifiers, lifetimes, field names)."""
import sys
from xml.sax.saxutils import escape as e

FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG = "#262724", "#686a63", "#faf9f6"
ORANGE, ORANGE_BG = "#b44824", "#f6e7de"
GREEN, GREEN_BG = "#3f6b5f", "#edf2ef"
BLUE, BLUE_BG = "#2f5d8a", "#e6eef6"
RED = "#a33a2a"


def box(x, y, w, h, fill, stroke, rx=12, sw=1.5):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'


def text(x, y, s, size=14, color=INK, weight="normal", anchor="start", mono=False):
    fam = f' font-family="ui-monospace, SFMono-Regular, Menlo, monospace"' if mono else ""
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" '
            f'text-anchor="{anchor}"{fam}>{e(s)}</text>')


def arrow(x1, y1, x2, y2, color=MUTED, label=None, lx=None, ly=None, dashed=False):
    d = ' stroke-dasharray="5 4"' if dashed else ""
    out = [f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="2" marker-end="url(#ah)"{d}/>']
    if label:
        out.append(text(lx if lx is not None else (x1 + x2) / 2, ly if ly is not None else (y1 + y2) / 2 - 6,
                        label, 12, color, anchor="middle"))
    return "\n".join(out)


def desktop():
    W, H = 960, 640
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="{FONT}" font-size="14" fill="{INK}">',
         '<title>같은 IAM 역할을 쓰는 Pod가 서로 다른 워크로드 ID를 받는 흐름</title>',
         '<desc>EKS 노드의 Pod Identity Agent가 Pod마다 EKS Auth와 STS에서 역할 세션을 받아 오고, STS는 template의 attestation policy를 통과한 Pod에만 SPIFFE ID를 세션에 싣는다. S3 버킷 정책은 aws:OriginIdentity/Subject로 research만 허용하고, CloudTrail은 userIdentity.onBehalfOf.subject에 ID를 남기며, 바깥 서비스는 공개 JWKS로 JWT-SVID를 검증한다.</desc>',
         f'<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{MUTED}"/></marker></defs>',
         f'<rect width="{W}" height="{H}" rx="16" fill="{BG}"/>']
    # column titles
    s += [text(150, 40, "① EKS 노드 (ep06-wid)", 16, ORANGE, "bold", "middle"),
          text(480, 40, "② 발급: EKS Auth · STS · IAM", 16, GREEN, "bold", "middle"),
          text(805, 40, "③ ID를 쓰는 곳", 16, BLUE, "bold", "middle")]
    # node column
    s.append(box(24, 58, 252, 556, ORANGE_BG, ORANGE))
    for i, (pod, sa) in enumerate((("research-1", "sa/research"), ("analytics-1", "sa/analytics"))):
        y = 78 + i * 118
        s.append(box(42, y, 216, 100, "#fff", ORANGE, 10, 1.2))
        s.append(text(56, y + 24, f"Pod {pod}", 15, INK, "bold"))
        s.append(text(56, y + 46, f"ServiceAccount {sa[3:]}", 13, MUTED))
        s.append(text(56, y + 68, "IAM 역할: ep06-wid-pod-role", 13, INK))
        s.append(text(56, y + 88, "(두 Pod 모두 같은 역할)", 12, MUTED))
    s.append(box(42, 322, 216, 150, "#fff", ORANGE, 10, 1.2))
    s += [text(56, 346, "EKS Pod Identity Agent", 15, INK, "bold"),
          text(56, 368, "add-on v1.5.0-eksbuild.3", 12, MUTED),
          text(56, 390, "HTTP 169.254.170.23 → 역할 세션", 12, INK),
          text(56, 410, "agent.sock (CSI로 Pod마다 마운트)", 12, INK),
          text(56, 430, "→ JWT-SVID 1시간 · X.509 12시간", 12, INK),
          text(56, 452, "호출자 고정: SO_PEERPIDFD", 12, MUTED)]
    s.append(box(42, 490, 216, 108, "#fff", RED, 10, 1.2))
    s += [text(56, 514, "놓치기 쉬운 한 줄", 14, RED, "bold"),
          text(56, 536, "add-on 설정", 12, INK),
          text(56, 556, 'workloadIdentity.enabled', 11, INK, mono=True), text(56, 572, '  = true', 11, INK, mono=True),
          text(56, 592, "없으면 Pod가 ContainerCreating", 12, MUTED)]
    # issuance column
    s.append(box(344, 58, 272, 556, GREEN_BG, GREEN))
    s.append(box(362, 78, 236, 86, "#fff", GREEN, 10, 1.2))
    s += [text(376, 102, "EKS Auth", 15, INK, "bold"),
          text(376, 124, "SA 토큰을 검증하고 Pod 사실을 보고", 12, INK),
          text(376, 144, "클러스터·네임스페이스·SA·Pod 이름", 12, MUTED)]
    s.append(box(362, 182, 236, 150, "#fff", GREEN, 10, 1.2))
    s += [text(376, 206, "IAM provider · template", 15, INK, "bold"),
          text(376, 228, "trust domain ep06.lab.internal", 12, INK),
          text(376, 250, "attestation policy:", 12, INK),
          text(376, 270, "이 클러스터의 Pod만 발급", 12, MUTED),
          text(376, 292, "path: …/ns/{Namespace}/sa/{SA}", 12, INK),
          text(376, 312, "(Pod 단위면 …/pod/{PodName})", 12, MUTED)]
    s.append(box(362, 350, 236, 120, "#fff", GREEN, 10, 1.2))
    s += [text(376, 374, "STS 역할 세션 (6시간)", 15, INK, "bold"),
          text(376, 396, "aws:OriginIdentity/Subject", 12, INK, mono=True),
          text(376, 414, "aws:OriginIdentity/Issuer", 12, INK, mono=True),
          text(376, 436, "세션 토큰 1,200자 → 2,040자", 12, MUTED),
          text(376, 456, "통과 못 하면 자격 증명 자체가 없음", 12, RED)]
    s.append(box(362, 488, 236, 110, "#fff", GREEN, 10, 1.2))
    s += [text(376, 512, "Pod가 받는 이름", 14, INK, "bold"),
          text(376, 534, "spiffe://ep06.lab.internal/", 12, INK, mono=True),
          text(376, 552, "ap-northeast-2/eks/ep06-wid/", 12, INK, mono=True),
          text(376, 570, "ns/ep06/sa/research", 12, INK, mono=True),
          text(376, 590, "JWT sub · X.509 URI SAN도 같은 값", 11, MUTED)]
    # consumers column
    s.append(box(664, 58, 272, 556, BLUE_BG, BLUE))
    s.append(box(682, 78, 236, 170, "#fff", BLUE, 10, 1.2))
    s += [text(696, 102, "S3 버킷 정책", 15, INK, "bold"),
          text(696, 124, "Deny if Subject ≠ …/sa/research", 12, INK),
          text(696, 148, "research-1 → 목록 나옴", 13, GREEN, "bold"),
          text(696, 170, "analytics-1 → AccessDenied", 13, RED, "bold"),
          text(696, 194, "ID 없는 세션도 Deny에 걸림", 12, MUTED),
          text(696, 216, "와일드카드: …/ns/ep06/*", 12, INK),
          text(696, 236, "(StringNotLike로 Deny도 바꿈)", 11, MUTED)]
    s.append(box(682, 266, 236, 150, "#fff", BLUE, 10, 1.2))
    s += [text(696, 290, "CloudTrail", 15, INK, "bold"),
          text(696, 312, "userIdentity.onBehalfOf", 12, INK, mono=True),
          text(696, 330, "  .subject · .issuer", 12, INK, mono=True),
          text(696, 352, "AssumeRole(서울)와 S3 데이터 이벤트", 12, INK),
          text(696, 372, "거부된 요청에도 남음", 12, INK),
          text(696, 396, "S3 기록은 전용 trail이 있어야 보임", 12, MUTED)]
    s.append(box(682, 434, 236, 164, "#fff", BLUE, 10, 1.2))
    s += [text(696, 458, "AWS 밖의 서비스", 15, INK, "bold"),
          text(696, 480, "JWT-SVID를 공개 JWKS로 검증", 12, INK),
          text(696, 500, "AWS API 호출 없음 · 0.7ms", 12, INK),
          text(696, 522, "STS 경로: 매번 새 jti, 기본 300초", 12, MUTED),
          text(696, 542, "소켓 경로: 1시간, 같은 jti 캐시", 12, MUTED),
          text(696, 564, "X.509: Private CA가 서명", 12, INK),
          text(696, 584, "(CA는 us-east-1 primary + 서울)", 11, MUTED)]
    # arrows
    s.append(arrow(258, 128, 360, 120, label="요청", lx=305, ly=112))
    s.append(arrow(258, 246, 360, 400, label=""))
    s.append(arrow(480, 164, 480, 180))
    s.append(arrow(480, 332, 480, 348))
    s.append(arrow(598, 410, 680, 170, label=None))
    s.append(arrow(598, 430, 680, 330))
    s.append(arrow(598, 540, 680, 500, dashed=True))
    s.append('</svg>')
    return "\n".join(s)


def mobile():
    W = 360
    items = [
        (ORANGE, ORANGE_BG, "① EKS 노드", ["research-1, analytics-1", "두 Pod 모두 같은 IAM 역할", "Pod Identity Agent v1.5.0-eksbuild.3", "add-on: workloadIdentity.enabled=true", "agent.sock (CSI, Pod마다)", "호출자 고정: SO_PEERPIDFD"]),
        (GREEN, GREEN_BG, "② 발급", ["EKS Auth: SA 토큰 검증, Pod 사실 보고", "template attestation policy 통과 시", "STS 세션에 aws:OriginIdentity/Subject", "세션 토큰 1,200자 → 2,040자", "통과 못 하면 자격 증명 자체가 없음", "…/ns/ep06/sa/research"]),
        (BLUE, BLUE_BG, "③ ID를 쓰는 곳", ["S3: research만 목록, analytics 거부", "CloudTrail: onBehalfOf.subject", "거부된 요청에도 기록", "JWT-SVID: 공개 JWKS로 검증", "X.509: Private CA 서명"]),
    ]
    y = 16
    body = []
    for color, bg, title, lines in items:
        h = 44 + len(lines) * 24
        body.append(box(12, y, W - 24, h, bg, color))
        body.append(text(28, y + 28, title, 16, color, "bold"))
        for i, l in enumerate(lines):
            body.append(text(28, y + 54 + i * 24, l, 13, INK))
        y += h + 14
        if title != items[-1][2]:
            body.append(arrow(W / 2, y - 12, W / 2, y + 2))
            y += 8
    H = y + 4
    head = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="{FONT}" font-size="14" fill="{INK}">',
            '<title>같은 IAM 역할을 쓰는 Pod가 서로 다른 워크로드 ID를 받는 흐름 (모바일)</title>',
            f'<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{MUTED}"/></marker></defs>',
            f'<rect width="{W}" height="{H}" rx="14" fill="{BG}"/>']
    return "\n".join(head + body + ['</svg>']), H


if __name__ == "__main__":
    out = sys.argv[1]
    open(f"{out}/eks-pod-wid-flow.svg", "w").write(desktop() + "\n")
    m, h = mobile()
    open(f"{out}/eks-pod-wid-flow-mobile.svg", "w").write(m + "\n")
    print("mobile height", h)
