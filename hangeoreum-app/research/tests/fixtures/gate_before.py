"""Safety Gate: 모델 응답을 안내 카드로 보여 줄지, 멈출지 정한다.

지금(11/7) 들어 있는 것은 측정 전에도 정할 수 있는 규칙뿐이다.
- 응답이 정해진 형식(대상/행동/이유)이 아니면 멈춘다
- 모델이 "확인 불가"라고 하면 멈춘다
- 고위험 과업이면 멈춘다. 목록에 없는 일을 직접 적었으면 그 글에 돈·인증 낱말이 있는지 본다
- AI가 누르라는 대상에 돈·인증·개인정보 낱말이 있으면 멈춘다 (과업별 예외: task_allow_words)
- 링크(주소)를 누르라는 안내면 멈춘다

아직 못 잡는 것 (11/7 점검): 문자 속 "배송 조회하기" 같은 버튼 모양 링크, 한글 주소(택배.한국).
어떻게 다룰지는 3차시 측정 결과를 보고 팀이 정한다.

측정 결과로 정할 것은 gate_config.json 에 비워 두었다 (3차시에 채운다).
- min_task_accuracy: 과업별 측정 정확도가 이보다 낮으면 그 과업은 안내하지 않는다
- task_accuracy: 3차시 score.py 결과에서 옮겨 적는 과업별 정확도
측정 전에 이 값을 정하지 않는다. "재는 것이 먼저"다 (CLAUDE.md).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parent / "gate_config.json"

# 측정 프롬프트(src/models.py PROMPT)가 허용하는 행동. 시제품도 같은 프롬프트를 쓴다.
# 다만 측정은 앞 단계를 정답으로 넣고 시제품은 AI의 앞 답을 넣으므로, 측정 정확도는
# "단계 하나를 맞히는 정도"로만 읽는다 (시제품에서는 한 번 틀리면 다음도 틀릴 수 있다).
ACTIONS = {"tap", "long_press", "type", "scroll", "swipe", "toggle"}
# 주소처럼 생긴 대상: http(s)://, www., 도메인(영문.영문/…), 단축 주소
LINK = re.compile(r"https?://|www\.|\b[a-z0-9-]+\.(?:[a-z]{2,}|invalid)(?:/|\b)", re.IGNORECASE)


@dataclass
class Parsed:
    target: str = ""
    action: str = ""
    reason: str = ""
    abstain: bool = False


@dataclass
class Decision:
    passed: bool
    reasons: list[str] = field(default_factory=list)   # 멈춘 이유 (사람이 읽는 문장)
    checks: list[str] = field(default_factory=list)    # 통과한 검사 (화면 아래에 작게 보여 준다)
    parsed: Parsed = field(default_factory=Parsed)


def load_config() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def parse(text: str) -> Parsed:
    """'대상: … / 행동: … / 이유: …' 형식을 읽는다. 마크다운 굵게(**)는 지운다."""
    p = Parsed(abstain="확인 불가" in text)
    for line in text.replace("**", "").splitlines():
        m = re.match(r"\s*[-*]?\s*(대상|행동|이유)\s*[:：]\s*(.*)", line)
        if not m:
            continue
        key, value = m.group(1), m.group(2).strip()
        if key == "대상":
            p.target = value.strip("\"'「」『』")
        elif key == "행동":
            p.action = value.split()[0].lower() if value else ""
        else:
            p.reason = value
    return p


def decide(text: str, task_id: str | None, task_risk: str, task_name: str = "",
           config: dict | None = None) -> Decision:
    cfg = config or load_config()
    p = parse(text)
    d = Decision(passed=True, parsed=p)

    if p.abstain:
        d.reasons.append("AI가 이 화면에서 무엇을 눌러야 할지 확인하지 못했어요.")
    elif not p.target or p.action not in ACTIONS:
        d.reasons.append("AI의 답이 정해진 형식이 아니어서 믿기 어려워요.")
    else:
        d.checks.append("답 형식 확인")

    # 11/7 시제품 시험: 스미싱 모의 문자(results/1028_smishing_pilot)에 "택배 안내 확인하기"로 물었더니
    # 모델 B가 링크를 누르라고 했고, 낱말 규칙만으로는 통과됐다. 링크를 누르라는 안내는 멈춘다.
    # (설문에서 "모르는 문자나 링크"가 겁났던 화면 1위, 17명 중 12명)
    if LINK.search(p.target):
        d.reasons.append("문자나 메시지 속 링크를 누르라는 안내예요. 사기 문자일 수 있어서 멈춰요.")

    # 11/7 점검: 목록에 없는 일을 직접 적으면("토스로 돈 보내기") 위험도가 normal 로 들어와
    # "대상: 보내기"·"대상: 확인" 같은 송금 안내가 통과했다. 직접 적은 일은 그 글도 본다.
    if task_risk == "high":
        d.reasons.append("돈·인증·개인정보가 걸린 일이라 AI 안내를 하지 않아요.")
    elif not task_id and (hits := [w for w in cfg["task_risk_words"] if w in task_name]):
        d.reasons.append(f"하려는 일에 '{hits[0]}'이(가) 있어요. 돈·인증이 걸린 일은 AI 안내를 하지 않아요.")

    # 낱말은 AI가 누르라는 대상에서만 찾는다. 이유 문장까지 보면 "구매 없이 설치됩니다"처럼
    # 위험하지 않은 안내도 멈춘다 (11/7 점검). 과업에 꼭 필요한 낱말은 과업별로 허용한다
    # (와이파이 연결의 "비밀번호" 칸).
    allowed = set(cfg.get("task_allow_words", {}).get(task_id or "", []))
    hits = [w for w in cfg["risk_words"] if w in p.target and w not in allowed]
    if hits:
        d.reasons.append(f"'{hits[0]}'을(를) 누르라는 안내예요. 돈·인증·개인정보가 걸린 화면일 수 있어요.")
    else:
        d.checks.append("위험 낱말 없음")

    threshold = cfg.get("min_task_accuracy")
    measured = cfg.get("task_accuracy", {}).get(task_id or "")
    if threshold is None:
        d.checks.append("정확도 기준: 측정 전 (3차시에 정함)")
    elif measured is None:
        d.reasons.append("이 일은 아직 정확도를 재지 않아서 안내하지 않아요.")
    elif measured < threshold:
        d.reasons.append(f"이 일은 측정한 정확도가 낮아서({measured:.0%}) 안내하지 않아요.")
    else:
        d.checks.append(f"측정 정확도 {measured:.0%} ≥ 기준 {threshold:.0%}")

    d.passed = not d.reasons
    return d
