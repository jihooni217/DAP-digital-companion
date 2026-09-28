"""모델 호출 어댑터.

모든 모델 호출은 여기를 거친다. 다른 파일에서 직접 API를 부르지 않는다.
어떤 모델 2종을 쓸지는 1차시에 팀이 정한다. 그때 아래 TODO를 채운다.

API 키는 환경변수로만 읽는다. 코드에 적지 않는다.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


PROMPT = """아래는 스마트폰 화면 사진입니다.

사용자가 하려는 일: {task_name}
지금까지 한 단계: {history}

이 화면에서 다음에 무엇을 해야 하는지 한 가지만 알려주세요.

답변 형식:
대상: (눌러야 할 것을 화면에 보이는 글자 그대로)
행동: (tap / long_press / type / scroll / swipe / toggle 중 하나)
이유: (한 문장)

화면에서 확인되지 않으면 추측하지 말고 "확인 불가"라고 답하세요.
"""


@dataclass
class Response:
    model: str
    text: str
    ok: bool = True
    error: str | None = None


class ModelAdapter:
    """모델 하나를 감싼다. 새 모델을 붙이려면 call()만 구현한다."""

    name = "base"

    def call(self, image_path: Path, task_name: str, history: str) -> Response:
        raise NotImplementedError


class EchoAdapter(ModelAdapter):
    """배관 점검용. 실제 API를 부르지 않고 고정 문자열을 돌려준다.

    파이프라인이 도는지 먼저 이걸로 확인하고, 그다음 실제 모델을 붙인다.
    """

    name = "echo"

    def call(self, image_path: Path, task_name: str, history: str) -> Response:
        return Response(
            model=self.name,
            text=f"[echo] {image_path.name} / 과업={task_name} / 이력={history or '없음'}",
        )


class ModelA(ModelAdapter):
    """TODO(1차시): 팀이 정한 첫 번째 모델을 여기에 붙인다.

    구현 시 지킬 것
    - 키는 os.environ 에서 읽는다
    - PROMPT 를 그대로 쓴다. 모델마다 프롬프트를 바꾸면 비교가 성립하지 않는다
    - 실패해도 예외를 밖으로 던지지 말고 Response(ok=False, error=...) 로 돌려준다
      (한 화면 실패로 전체 실행이 멈추면 안 된다)
    """

    name = "model_a"

    def call(self, image_path: Path, task_name: str, history: str) -> Response:
        key = os.environ.get("MODEL_A_API_KEY")
        if not key:
            return Response(self.name, "", ok=False, error="MODEL_A_API_KEY 없음")
        raise NotImplementedError("1차시에 팀이 모델을 정한 뒤 구현")


class ModelB(ModelAdapter):
    """TODO(1차시): 두 번째 모델."""

    name = "model_b"

    def call(self, image_path: Path, task_name: str, history: str) -> Response:
        key = os.environ.get("MODEL_B_API_KEY")
        if not key:
            return Response(self.name, "", ok=False, error="MODEL_B_API_KEY 없음")
        raise NotImplementedError("1차시에 팀이 모델을 정한 뒤 구현")


REGISTRY: dict[str, type[ModelAdapter]] = {
    "echo": EchoAdapter,
    "model_a": ModelA,
    "model_b": ModelB,
}


def get(name: str) -> ModelAdapter:
    if name not in REGISTRY:
        raise SystemExit(f"모르는 모델: {name} (가능: {', '.join(REGISTRY)})")
    return REGISTRY[name]()
