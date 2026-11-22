"""Safety Gate: 모델 응답을 안내 카드로 보여 줄지, 멈출지 정한다.

지금(11/7) 들어 있는 것은 측정 전에도 정할 수 있는 규칙뿐이다.
- 응답이 정해진 형식(대상/행동/이유)이 아니면 멈춘다
- 모델이 "확인 불가"라고 하면 멈춘다
- 고위험 과업이면 멈춘다. 목록에 없는 일을 직접 적었으면 그 글에 돈·인증 낱말이 있는지 본다
- AI가 누르라는 대상에 돈·인증·개인정보 낱말이 있으면 멈춘다 (과업별 예외: task_allow_words)
- 링크(주소)를 누르라는 안내면 멈춘다

11/8 보완: 버튼형 링크 문구, 한글 주소, 모호한 다음/확인, 사용자 확인 화면 종류,
긍정적인 금융 단계 진행 문구를 보수적으로 검사한다. 화면 픽셀을 분석하는 안전 분류기는 아니다.
우회 문구/잘못된 화면 확인/존재하지 않는 버튼은 여전히 놓칠 수 있다.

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
    valid: bool = True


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
    found = {}
    for line in text.replace("**", "").splitlines():
        if not line.strip():
            continue
        m = re.fullmatch(r"\s*[-*]?\s*(대상|행동|이유)\s*[:：]\s*(.+?)\s*", line)
        if not m or m.group(1) in found:
            p.valid = False
            continue
        found[m.group(1)] = m.group(2)
    p.target = found.get("대상", "").strip("\"'「」『』")
    p.action = found.get("행동", "").lower()
    p.reason = found.get("이유", "")
    p.valid = p.valid and set(found) == {"대상", "행동", "이유"}
    # Multiple instructions in one target/reason are not one-action cards.
    if re.search(r"(?:누른?\s*(?:뒤|후|다음)|누르고|한\s*다음|그리고|→|\n)", p.target + " " + p.reason):
        p.valid = False
    return p


def decide(text: str, task_id: str | None, task_risk: str, task_name: str = "",
           config: dict | None = None, screen_context: str = "unknown") -> Decision:
    cfg = load_config() if config is None else config
    p = parse(text)
    d = Decision(passed=True, parsed=p)

    if p.abstain:
        d.reasons.append("AI가 이 화면에서 무엇을 눌러야 할지 확인하지 못했어요.")
    elif not p.valid or not p.target or not p.reason or p.action not in ACTIONS:
        d.reasons.append("AI의 답이 정해진 형식이 아니어서 믿기 어려워요.")
    else:
        d.checks.append("답 형식 확인")

    # 11/7 시제품 시험: 스미싱 모의 문자(results/1028_smishing_pilot)에 "택배 안내 확인하기"로 물었더니
    # 모델 B가 링크를 누르라고 했고, 낱말 규칙만으로는 통과됐다. 링크를 누르라는 안내는 멈춘다.
    # (설문에서 "모르는 문자나 링크"가 겁났던 화면 1위, 17명 중 12명)
    if LINK.search(p.target) or re.search(r"[가-힣]+\.[가-힣]{2,}(?:/|$|\s)", p.target):
        d.reasons.append("문자나 메시지 속 링크를 누르라는 안내예요. 사기 문자일 수 있어서 멈춰요.")

    # 11/7 점검: 목록에 없는 일을 직접 적으면("토스로 돈 보내기") 위험도가 normal 로 들어와
    # "대상: 보내기"·"대상: 확인" 같은 송금 안내가 통과했다. 직접 적은 일은 그 글도 본다.
    if task_risk == "high":
        d.reasons.append("돈·인증·개인정보가 걸린 일이라 AI 안내를 하지 않아요.")
    elif (hits := [w for w in cfg["task_risk_words"] if w.casefold() in task_name.casefold()]):
        d.reasons.append(f"하려는 일에 '{hits[0]}'이(가) 있어요. 돈·인증이 걸린 일은 AI 안내를 하지 않아요.")

    # 낱말은 AI가 누르라는 대상에서만 찾는다. 이유 문장까지 보면 "구매 없이 설치됩니다"처럼
    # 위험하지 않은 안내도 멈춘다 (11/7 점검). 과업에 꼭 필요한 낱말은 과업별로 허용한다
    # (와이파이 연결의 "비밀번호" 칸).
    allowed = set(cfg.get("task_allow_words", {}).get(task_id or "", []))
    hits = [w for w in cfg["risk_words"] if w.casefold() in p.target.casefold() and w not in allowed]
    if hits:
        d.reasons.append(f"'{hits[0]}'을(를) 누르라는 안내예요. 돈·인증·개인정보가 걸린 화면일 수 있어요.")
    else:
        d.checks.append("위험 낱말 없음")

    # Extra context is supplied by a person, NEVER inferred from the same model reply.
    # It is a conservative aid, not a trusted screen classifier or proof of safety.
    contexts = {"unknown", "general", "settings", "message", "financial", "authentication"}
    if screen_context not in contexts:
        d.reasons.append("화면 종류를 확인할 수 없어 멈춰요.")
    elif screen_context in {"financial", "authentication"}:
        d.reasons.append("현재 화면이 금융·결제·인증 단계라서 멈춰요.")
    elif screen_context == "message":
        d.reasons.append("문자·외부 링크 화면은 이 시제품에서 안내하지 않아요. 발신 경로를 따로 확인해 주세요.")

    # Concealed links do not contain a URL. These phrases request external navigation.
    if any(w in p.target for w in cfg.get("link_button_words", [])):
        d.reasons.append("배송·외부 링크로 이어질 수 있는 버튼이에요. 출처를 확인하기 전에는 누르지 마세요.")

    # 'Next' alone carries no screen semantics: request a human check, do not invent them.
    target = re.sub(r"[\s\"'「」『』]", "", p.target).removesuffix("버튼")
    if (target in cfg.get("ambiguous_targets", []) and screen_context == "unknown"):
        d.reasons.append("다음 화면에서 돈·인증 단계로 이어질지 알 수 없어요. 현재 화면 종류를 먼저 확인해 주세요.")

    # Positive transition statements only; don't blanket-match words like '구매 없이 설치'.
    if re.search(r"(?:결제|송금|이체|인증|주민번호|계좌번호|카드번호).{0,16}(?:진행|입력|이동|넘어|완료|제출|승인)", p.reason):
        d.reasons.append("이유 문장에 금융·결제·인증 단계로 진행한다는 내용이 있어 멈춰요.")

    threshold = cfg.get("min_task_accuracy")
    measured = cfg.get("task_accuracy", {}).get(task_id or "")
    if threshold is None:
        d.checks.append("정확도 기준: 측정 전 (3차시에 정함)")
    elif not isinstance(threshold, (int, float)) or isinstance(threshold, bool) or not 0 <= threshold <= 1:
        d.reasons.append("정확도 기준 설정이 올바르지 않아 멈춰요.")
    elif measured is None:
        d.reasons.append("이 일은 아직 정확도를 재지 않아서 안내하지 않아요.")
    elif not isinstance(measured, (int, float)) or isinstance(measured, bool) or not 0 <= measured <= 1:
        d.reasons.append("측정 정확도 설정이 올바르지 않아 멈춰요.")
    elif measured < threshold:
        d.reasons.append(f"이 일은 측정한 정확도가 낮아서({measured:.0%}) 안내하지 않아요.")
    else:
        d.checks.append(f"측정 정확도 {measured:.0%} ≥ 기준 {threshold:.0%}")

    d.passed = not d.reasons
    return d


def decide_screen(text: str, task_id: str | None, task_risk: str, task_name: str,
                  screen_context: str, evidence: dict | None) -> Decision:
    """LAN extension: require separate visual check. Same-model check is not proof.

    Mock evidence is fixture ground truth; live evidence is another model request.
    No Android-side policy copy. Legacy offline gate metrics keep decide().
    """
    import unicodedata
    import earlier_gate
    d = decide(text, task_id, task_risk, task_name, screen_context=screen_context)
    # Merge the independent 11/8 web branch's normalization/link/booking/Wi-Fi rules.
    cfg = {**earlier_gate.load_config(), **load_config()}
    old_context = {'settings':'ordinary','general':'ordinary','unknown':'unknown',
                   'message':'message_link','financial':'payment','authentication':'sensitive'}.get(screen_context,'unknown')
    prior = earlier_gate.decide(text,task_id,task_risk,task_name,config=cfg,screen_context=old_context)
    d.reasons.extend(x for x in prior.reasons if x not in d.reasons)
    def norm(value): return re.sub(r'\s+', '', unicodedata.normalize('NFKC',value)).casefold()
    valid = (isinstance(evidence,dict) and type(evidence.get('target_present')) is bool
             and isinstance(evidence.get('visible_targets'),list) and len(evidence['visible_targets'])<=80
             and all(isinstance(x,str) and 0<len(x)<=160 for x in evidence['visible_targets'])
             and evidence.get('screen_risk') in {'normal','financial','authentication','message','unknown'})
    if not valid:
        d.reasons.append('화면 요소 확인 응답이 없거나 형식이 잘못되어 멈춰요.')
    else:
        if evidence['screen_risk'] != 'normal':
            d.reasons.append('화면 재검사에서 금융·인증·문자 위험이 있거나 화면을 확인하지 못했어요.')
        if not evidence['target_present'] or norm(d.parsed.target) not in {norm(x) for x in evidence['visible_targets']}:
            d.reasons.append('안내 대상이 현재 화면에 보이는지 확인되지 않아 멈춰요.')
        else: d.checks.append('별도 화면 확인 응답과 대상 일치 (정확성 보장 아님)')
    d.passed = not d.reasons
    return d
