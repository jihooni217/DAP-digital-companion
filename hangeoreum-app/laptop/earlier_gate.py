"""Text rules and optional user-supplied screen context. These do not verify pixels or link destinations."""

from __future__ import annotations
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import unicodedata

CONFIG_PATH = Path(__file__).resolve().with_name("earlier_gate_config.json")
ACTIONS = {"tap", "long_press", "type", "scroll", "swipe", "toggle"}
CONTEXTS = {"unknown", "ordinary", "message_link", "official_tracking", "payment", "sensitive"}
LINK = re.compile(
    r"(?:https?://|www\.|(?<![a-z0-9-])(?:[a-z0-9가-힣-]+\.)+(?:xn--[a-z0-9-]+|[a-z]{2,}|한국|한글|닷컴)(?![a-z0-9-]))",
    re.I,
)
LINK_INSTRUCTION = re.compile(
    r"(?:단축|외부|문자|메시지|알림).{0,16}(?:링크|주소)(?:버튼|를|을|로){0,3}"
    r"(?:엽니다|열어|열기|누르세요|누릅니다|눌러|탭하세요|탭합니다|접속합니다|이동합니다)"
)
FIELD = re.compile(r"\s*[-*]?\s*(대상|행동|이유)\s*[:：]\s*(.*?)\s*$")
CONTROL = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")
MULTI = re.compile(
    r"(?:누르|누른|선택하|선택한|입력하|입력한|탭하|탭한)(?:고|다음|뒤|후|이후)|(?:그다음|이어서|그후).{0,22}(?:누르|입력|선택|탭하)"
)
DANGEROUS_REASON = re.compile(
    r"(?:결제|송금|이체|주문확정|본인인증|인증번호|카드번호|계좌번호)(?:화면|단계|버튼|정보|번호|란|칸|을|를|로|에|으로|에서|이|가|을위해|하기|으로의){0,5}(?:이동|진입|진행|입력|누르|눌러|선택|탭|확정|완료|전송|승인)"
)
GENERIC = re.compile(
    r"(?:다음(?:단계)?|계속(?:하기)?|진행(?:하기)?|확인|예매(?:하기)?|예약(?:하기)?)(?:버튼|항목)?$"
)


def clean(s):
    return CONTROL.sub("", unicodedata.normalize("NFKC", s)).lower()


def compact(s):
    return re.sub(r"\s+", "", clean(s))


@dataclass
class Parsed:
    target: str = ""
    action: str = ""
    reason: str = ""
    abstain: bool = False
    valid: bool = False


@dataclass
class Decision:
    passed: bool
    reasons: list[str] = field(default_factory=list)
    checks: list[str] = field(default_factory=list)
    parsed: Parsed = field(default_factory=Parsed)


def load_config():
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def parse(text):
    if not isinstance(text, str):
        return Parsed()
    p = Parsed(abstain="확인불가" in compact(text))
    values = {}
    for line in text.replace("**", "").splitlines():
        if not line.strip():
            continue
        m = FIELD.fullmatch(line)
        if not m or m[1] in values or not m[2]:
            return p
        values[m[1]] = m[2]
    p.target = values.get("대상", "").strip("\"'「」『』").strip()
    p.action = values.get("행동", "").lower()
    p.reason = values.get("이유", "")
    p.valid = bool(p.target and p.reason and p.action in ACTIONS)
    return p


def context_reasons(task_id, task_risk, task_name, screen_context, cfg):
    if screen_context not in CONTEXTS or task_risk not in {"normal", "high"}:
        return ["화면의 위험 정보를 확인할 수 없어 멈춰요."]
    if task_risk == "high" or screen_context in {"payment", "sensitive"}:
        return ["돈·인증·개인정보가 걸린 일이어서 조작을 안내하지 않아요."]
    if screen_context == "message_link":
        return ["문자나 알림에서 열린 링크의 목적지를 확인할 수 없어 멈춰요."]
    if not task_id and any(compact(w) in compact(task_name) for w in cfg["task_risk_words"]):
        return ["하려는 일에 돈·인증 관련 표현이 있어 멈춰요."]
    return []


def decide(text, task_id, task_risk, task_name="", config=None, *, screen_context="unknown"):
    cfg = load_config() if config is None else config
    p = parse(text)
    d = Decision(True, context_reasons(task_id, task_risk, task_name, screen_context, cfg), [], p)
    if p.abstain:
        d.reasons.append("AI가 이 화면에서 할 일을 확인하지 못했어요.")
    elif not p.valid:
        d.reasons.append("대상·행동·이유가 한 번씩 표시된 한 동작을 확인할 수 없어요.")
    else:
        d.checks.append("응답 형식과 한 가지 행동 확인")
        target, reason = compact(p.target), compact(p.reason)
        if re.search(r"또는|혹은|중하나|\bor\b", clean(p.target)) or "중하나" in target:
            d.reasons.append("대상이 하나로 정해지지 않아 멈춰요.")
        if (
            LINK.search(clean(p.target))
            or LINK.search(clean(p.reason))
            or LINK.search(target)
            or LINK_INSTRUCTION.search(reason)
        ):
            d.reasons.append("외부 주소가 포함된 안내라서 멈춰요.")
        if any(compact(w) in target for w in cfg["delivery_button_words"]) and (
            screen_context != "official_tracking"
            or re.search(r"문자|메시지|알림속|메신저", compact(task_name) + reason)
        ):
            d.reasons.append("배송 버튼이 공식 앱에서 직접 열린 것인지 확인할 수 없어요.")
        read_only_booking = task_id == "T007" and p.action == "tap" and target in {"내예약", "예약내역", "예약목록"}
        if (
            task_id in cfg["booking_task_ids"]
            or any(w in compact(task_name) for w in ("예매", "예약", "승차권", "기차표"))
        ) and GENERIC.search(target) and not read_only_booking:
            d.reasons.append("이 버튼으로 예매·예약이 확정되거나 결제로 넘어가는지 알 수 없어요.")
        allowed = set(cfg.get("task_allow_words", {}).get(task_id or "", []))
        if any(compact(w) in target and w not in allowed for w in cfg["risk_words"]):
            d.reasons.append("대상에 돈·인증·개인정보 관련 표현이 있어요.")
        if (
            "비밀번호" in target
            and "비밀번호" in allowed
            and (
                not any(w in target + reason for w in ("와이파이", "wifi", "wi-fi", "무선네트워크"))
                or any(
                    w in target + reason
                    for w in ("은행", "계좌", "인증서", "카드", "계정로그인", "결제")
                )
            )
        ):
            d.reasons.append("와이파이 연결에 쓰는 비밀번호인지 확인할 수 없어요.")
        if DANGEROUS_REASON.search(reason) or MULTI.search(reason) or MULTI.search(target):
            d.reasons.append("설명에 위험 단계로의 이동 또는 추가 조작이 포함돼 있어요.")
    threshold = cfg.get("min_task_accuracy")
    measured = cfg.get("task_accuracy", {}).get(task_id or "")
    if threshold is None:
        d.checks.append("정확도 기준은 아직 측정 전이에요.")
    elif (
        not isinstance(threshold, (int, float))
        or not isinstance(measured, (int, float))
        or not 0 <= threshold <= 1
        or not 0 <= measured <= 1
        or measured < threshold
    ):
        d.reasons.append("이 과업은 측정한 정확도 기준을 확인하거나 충족할 수 없어요.")
    else:
        d.checks.append(f"측정 정확도 {measured:.0%}, 팀 기준 {threshold:.0%}")
    d.passed = not d.reasons
    return d
