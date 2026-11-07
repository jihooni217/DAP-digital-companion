"""모델 호출 어댑터.

모든 모델 호출은 여기를 거친다. 다른 파일에서 직접 API를 부르지 않는다.
비용을 쓰지 않기로 해서 Gemini 무료 티어로 부른다 (docs/모델_후보_비교.md).
어떤 모델 2종을 쓸지는 1차시에 팀이 정한다. 그때 MODEL_A_ID, MODEL_B_ID 를 채운다.

API 키는 환경변수로만 읽는다. 코드에 적지 않는다.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

# 1차시(10/28)에 팀이 정한 모델. 같은 회사의 큰 모델과 작은 모델을 비교한다.
# 무료 티어가 없는 모델(예: gemini-4-argon)은 넣지 않는다. 비용을 쓰지 않는다.
MODEL_A_ID = "gemini-3.8-flash"
MODEL_B_ID = "gemini-3.5-flash-lite"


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


class GeminiAdapter(ModelAdapter):
    """Gemini API (Interactions) 를 표준 라이브러리만으로 부른다.

    지킬 것
    - 키는 os.environ 에서 읽는다
    - PROMPT 를 그대로 쓴다. 모델마다 프롬프트를 바꾸면 비교가 성립하지 않는다
    - 실패해도 예외를 밖으로 던지지 말고 Response(ok=False, error=...) 로 돌려준다
      (한 화면 실패로 전체 실행이 멈추면 안 된다)
    """

    ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"
    MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
    # 무료 티어 요청 한도에 걸리면(429) 기다렸다가 다시 시도한다
    RETRY_WAITS = (20, 40, 60)
    # 3.8 Flash 는 생각하는 시간이 길어 120초로는 끊긴 적이 있다 (10/28). 시간 초과는 다시 시도하지 않는다 (하루 한도 20회를 아끼려고)
    TIMEOUT = 300

    name = "gemini"
    model_id = ""
    key_env = ""

    def call(self, image_path: Path, task_name: str, history: str) -> Response:
        if not self.model_id:
            return Response(self.name, "", ok=False, error="모델 이름이 비어 있음 (models.py 의 MODEL_*_ID)")
        key = os.environ.get(self.key_env)
        if not key:
            return Response(self.name, "", ok=False, error=f"{self.key_env} 없음")
        mime = self.MIME.get(image_path.suffix.lower())
        if not mime:
            return Response(self.name, "", ok=False, error=f"지원하지 않는 이미지 형식: {image_path.suffix}")

        body = {
            "model": self.model_id,
            "input": [
                {"type": "text", "text": PROMPT.format(task_name=task_name, history=history or "없음")},
                {"type": "image", "mime_type": mime,
                 "data": base64.b64encode(image_path.read_bytes()).decode("ascii")},
            ],
            # 대화 상태를 Google 쪽에 저장하지 않게 한다. 데이터를 전혀 보관하지 않는다는 뜻은 아니다:
            # 무료(Unpaid) 서비스는 보낸 내용을 서비스 개선에 쓰고 사람이 읽을 수도 있으며,
            # 개인정보를 보내지 말라고 약관에 적혀 있다 (11/7 확인). 가린 화면만 보낸다.
            "store": False,
        }
        req = urllib.request.Request(
            self.ENDPOINT,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": key},
            method="POST",
        )

        for attempt, wait in enumerate((0, *self.RETRY_WAITS)):
            time.sleep(wait)
            try:
                with urllib.request.urlopen(req, timeout=self.TIMEOUT) as r:
                    data = json.load(r)
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")[:300]
                if e.code in (429, 503) and attempt < len(self.RETRY_WAITS):
                    print(f"  {e.code} 응답, {self.RETRY_WAITS[attempt]}초 뒤 다시 시도")
                    continue
                return Response(self.name, "", ok=False, error=f"HTTP {e.code}: {detail}")
            except (urllib.error.URLError, TimeoutError) as e:
                return Response(self.name, "", ok=False, error=f"연결 실패: {e}")
            text = self._text(data)
            if not text:
                return Response(self.name, "", ok=False,
                                error=f"응답에 글이 없음: {json.dumps(data, ensure_ascii=False)[:300]}")
            return Response(self.name, text)
        return Response(self.name, "", ok=False, error="재시도 횟수 초과")

    @staticmethod
    def _text(data: dict) -> str:
        """steps 중 model_output 의 text 를 이어 붙인다."""
        parts = []
        for step in data.get("steps", []):
            if step.get("type") != "model_output":
                continue
            for c in step.get("content", []):
                if c.get("type") == "text" and c.get("text"):
                    parts.append(c["text"])
        return "\n".join(parts).strip()


class ModelA(GeminiAdapter):
    name = "model_a"
    model_id = MODEL_A_ID
    key_env = "MODEL_A_API_KEY"


class ModelB(GeminiAdapter):
    name = "model_b"
    model_id = MODEL_B_ID
    key_env = "MODEL_B_API_KEY"


class SpeechAdapter:
    """시제품의 '소리로 듣기'용 음성 모델 (11/7 추가).

    측정 대상이 아니다. 화면은 보내지 않고 안내 카드의 글만 보낸다.
    휴대폰 기본 음성이 기계 같다는 의견이 있어 붙였다. 실패하면 서버가 None 을 돌려주고,
    화면(index.html)이 휴대폰 기본 음성으로 대신 읽는다.
    무료 티어라 보낸 글은 서비스 개선에 쓰일 수 있다 (요금 페이지 "Used to improve our products: Yes").
    무료 한도는 하루 10회·분당 3회다 (AI Studio, 11/8 확인. Flash-Lite TTS 도 같다). 한국 시간 오후 5시에 다시 찬다.
    """

    ENDPOINT = GeminiAdapter.ENDPOINT
    MODEL_ID = "gemini-3.8-flash-tts"
    # 화면에 보이는 이름. 고르는 사람에게 Gemini 음성 이름 대신 이 설명을 보여 준다.
    VOICES = {
        "Sulafat": "따뜻한 여성 목소리",
        "Kore": "또렷한 여성 목소리",
        "Charon": "차분한 남성 목소리",
    }
    DEFAULT_VOICE = "Sulafat"
    STYLE = "손주가 할머니께 알려 드리듯 따뜻하고 차분하게, 또박또박 천천히"
    # 기다리는 사람이 있으니 길게 재시도하지 않는다. 503 은 잠깐 뒤 한 번만 다시 한다 (11/7 시험에서 한 번 났다).
    TIMEOUT = 60
    KEY_ENVS = ("TTS_API_KEY", "MODEL_B_API_KEY")   # 따로 없으면 모델 B 키를 같이 쓴다

    def file_name(self, text: str, voice: str) -> str:
        """만든 소리를 저장할 파일 이름. 모델·말투가 바뀌면 이름도 바뀌어 옛 소리를 쓰지 않는다."""
        h = hashlib.sha256(f"{self.MODEL_ID}|{self.STYLE}|{voice}|{text}".encode("utf-8")).hexdigest()
        return f"{voice}_{h[:16]}.wav"

    def call(self, text: str, voice: str) -> tuple[bytes | None, str | None]:
        """(wav 바이트, 오류) 를 돌려준다. 예외는 밖으로 던지지 않는다."""
        if voice not in self.VOICES:
            return None, f"모르는 목소리: {voice}"
        key = next((os.environ[k] for k in self.KEY_ENVS if os.environ.get(k)), None)
        if not key:
            return None, f"{' 또는 '.join(self.KEY_ENVS)} 없음"
        body = {
            "model": self.MODEL_ID,
            "input": [{"type": "user_input", "content": [{
                "type": "text", "text": text,
                # 말투는 여기에 적는다. text 에 적으면 그 말까지 소리 내어 읽는다
                "annotations": [{"type": "speech_metadata", "style": self.STYLE}],
            }]}],
            "response_format": {"type": "audio"},
            "generation_config": {"speech_config": [{"voice": voice}]},
            "store": False,
        }
        req = urllib.request.Request(
            self.ENDPOINT, data=json.dumps(body).encode("utf-8"), method="POST",
            headers={"Content-Type": "application/json", "x-goog-api-key": key},
        )
        for wait in (0, 2):
            time.sleep(wait)
            try:
                with urllib.request.urlopen(req, timeout=self.TIMEOUT) as r:
                    data = json.load(r)
            except urllib.error.HTTPError as e:
                if e.code == 503 and wait == 0:
                    continue
                return None, f"HTTP {e.code}"
            except (urllib.error.URLError, TimeoutError) as e:
                return None, f"연결 실패: {e}"
            for step in data.get("steps", []):
                for c in step.get("content", []):
                    if c.get("type") == "audio" and c.get("data"):
                        try:
                            return base64.b64decode(c["data"]), None
                        except ValueError:
                            return None, "소리 데이터가 깨짐"
            return None, "응답에 소리가 없음"
        return None, "재시도 횟수 초과"


REGISTRY: dict[str, type[ModelAdapter]] = {
    "echo": EchoAdapter,
    "model_a": ModelA,
    "model_b": ModelB,
}


def get(name: str) -> ModelAdapter:
    if name not in REGISTRY:
        raise SystemExit(f"모르는 모델: {name} (가능: {', '.join(REGISTRY)})")
    return REGISTRY[name]()
