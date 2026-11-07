"""시제품 "한 걸음" 서버. 노트북에서 띄우고 브라우저(또는 같은 와이파이의 휴대폰)로 연다.

사용법:
    python prototype/server.py                    # 이 노트북에서만: http://127.0.0.1:8000
    python prototype/server.py --lan              # 같은 와이파이의 휴대폰에서도 열기
    python prototype/server.py --model model_a    # 모델 바꾸기 (기본 model_b)

가족 확인(4차시) 기록 화면: http://127.0.0.1:8000/record → results/family_check/records.csv 에 한 줄씩 쌓는다.

API 키를 웹 페이지에 넣지 않으려고 서버를 둔다. 키는 이 서버만 환경변수로 읽는다.
모델 호출은 src/models.py 를 그대로 쓴다 (측정과 같은 프롬프트).
올린 화면은 이 노트북에서는 모델에 보낸 뒤 바로 지운다. 하지만 무료 Gemini 는 보낸 내용을
서비스 개선에 쓰고 사람이 읽을 수도 있다 (약관). 그래서 개인정보를 가린 화면만 보낸다.
「소리로 듣기」는 안내 카드의 글만 Gemini 음성 모델로 보낸다 (/api/speak, 11/7 추가).
"""

from __future__ import annotations

import argparse
import base64
import csv
import json
import os
import socket
import sys
import tempfile
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "src"))

import models  # noqa: E402
import gate    # noqa: E402

MAX_BODY = 12 * 1024 * 1024   # 휴대폰 스크린샷 한 장이면 충분하다
SUFFIX = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}


# 4차시 가족 확인 기록 (record.html). 이름·연락처는 받지 않는다. 참여자는 P01 같은 번호로만 적는다.
RECORDS = ROOT / "results" / "family_check" / "records.csv"
RECORD_FIELDS = [
    "saved_at", "observer", "participant", "age_band", "device", "consent",
    "task_id", "task_name", "condition", "order_no", "outcome", "seconds",
    "hints", "wrong_taps", "gate_stops", "wrong_guides", "ease", "reuse", "note",
]


def load_records() -> list[dict]:
    if not RECORDS.exists():
        return []
    with RECORDS.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_tasks() -> list[dict]:
    with (ROOT / "data" / "tasks.csv").open(encoding="utf-8") as f:
        return [{"task_id": t["task_id"], "task_name": t["task_name"], "risk": t["risk"] or "normal"}
                for t in csv.DictReader(f) if t.get("task_name")]


SPEECH = models.SpeechAdapter()
SPEECH_TEXT_MAX = 300
# 음성 모델은 무료로 하루 10회·분당 3회뿐이다 (AI Studio, 11/8 확인). 그래서 만든 소리는 파일로 남겨 다시 쓴다.
# - voices/       늘 같은 문장(미리 듣기, 멈춤 안내)을 미리 만들어 둔 것. 저장소에 넣는다 (make_voices.py)
# - voice_cache/  안내 카드처럼 그때그때 만든 것. 화면의 버튼 이름이 들어가므로 저장소에 넣지 않는다
VOICE_DIRS = (HERE / "voices", HERE / "voice_cache")
# 화면(index.html)이 그대로 읽는 고정 문장. make_voices.py 가 이것을 미리 만든다
PHRASES = {
    "preview": "이 목소리로 읽어 드릴게요.",
    # 멈춘 이유는 화면에 보인다. 소리는 늘 같은 문장으로 읽어서 한도를 쓰지 않는다 (11/8)
    "stop": "여기서는 멈출게요. 잘못 누르면 되돌리기 어려울 수 있어요. 가족이나 주변 분께 같이 봐 달라고 해 주세요.",
}


def find_voice(text: str, voice: str) -> bytes | None:
    name = SPEECH.file_name(text, voice)
    for d in VOICE_DIRS:
        if (d / name).exists():
            return (d / name).read_bytes()
    return None


def keep_voice(text: str, voice: str, audio: bytes, folder: Path = VOICE_DIRS[1]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / SPEECH.file_name(text, voice)
    tmp = final.with_suffix(f".{threading.get_ident()}.part")
    tmp.write_bytes(audio)
    os.replace(tmp, final)   # 다 쓴 뒤에 이름을 바꿔서, 반쯤 쓴 파일을 읽는 일이 없게 한다


class Handler(BaseHTTPRequestHandler):
    adapter: models.ModelAdapter

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj: dict) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            self._send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/record":
            self._send(200, (HERE / "record.html").read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/api/tasks":
            voices = [{"id": k, "label": v} for k, v in SPEECH.VOICES.items()]
            self._json(200, {"tasks": load_tasks(), "model": self.adapter.name,
                             "voices": voices, "default_voice": SPEECH.DEFAULT_VOICE, "phrases": PHRASES})
        elif self.path == "/api/records":
            self._json(200, {"records": load_records()})
        else:
            self._json(404, {"error": "없는 주소"})

    def do_POST(self) -> None:
        if self.path == "/api/record":
            return self._save_record()
        if self.path == "/api/speak":
            return self._speak()
        if self.path != "/api/guide":
            return self._json(404, {"error": "없는 주소"})
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= MAX_BODY:
            return self._json(413, {"error": "화면 파일이 너무 큽니다"})
        try:
            req = json.loads(self.rfile.read(length))
            suffix = SUFFIX[req["mime"]]
            # 깨진 데이터를 Gemini 로 보내 무료 한도를 쓰지 않게 엄격히 읽는다 (11/7 점검)
            image = base64.b64decode(req["image"], validate=True)
            if not image:
                raise ValueError
        except (ValueError, KeyError, TypeError):
            return self._json(400, {"error": "PNG·JPG 화면을 올려 주세요"})

        task_id = req.get("task_id") or None
        task_name = (req.get("task_name") or "").strip()[:100]
        if not task_name:
            return self._json(400, {"error": "하려는 일을 골라 주세요"})
        risk = next((t["risk"] for t in load_tasks() if t["task_id"] == task_id), "normal")
        history = " → ".join(str(h)[:60] for h in req.get("history", [])[:20])

        # models.py 는 파일 경로를 받는다. 잠깐 파일로 두었다가 바로 지운다.
        fd, tmp = tempfile.mkstemp(suffix=suffix)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(image)
            resp = self.adapter.call(Path(tmp), task_name, history)
        finally:
            os.unlink(tmp)

        if not resp.ok:
            return self._json(502, {"error": f"AI 호출 실패: {resp.error}"})
        d = gate.decide(resp.text, task_id, risk, task_name)
        p = d.parsed
        self._json(200, {
            "model": resp.model, "raw": resp.text, "passed": d.passed,
            "reasons": d.reasons, "checks": d.checks,
            "card": {"target": p.target, "action": p.action, "reason": p.reason},
        })

    def _speak(self) -> None:
        """안내 글을 고른 목소리의 wav 로 돌려준다. 실패하면 화면이 휴대폰 기본 음성으로 읽는다."""
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= 16 * 1024:
            return self._json(413, {"error": "글이 너무 깁니다"})
        try:
            req = json.loads(self.rfile.read(length))
            text = str(req["text"]).strip()
            voice = str(req["voice"])
        except (ValueError, KeyError, TypeError):
            return self._json(400, {"error": "형식이 잘못됐습니다"})
        if not text or len(text) > SPEECH_TEXT_MAX or voice not in SPEECH.VOICES:
            return self._json(400, {"error": "읽을 글이나 목소리가 잘못됐습니다"})

        audio = find_voice(text, voice)
        if audio is None:
            audio, err = SPEECH.call(text, voice)
            if audio is None:
                sys.stderr.write(f"  목소리 만들기 실패 ({voice}): {err}\n")   # 한도(429)인지 일시 오류(503)인지 보려고
                return self._json(502, {"error": f"목소리 만들기 실패: {err}"})
            keep_voice(text, voice, audio)
        self._send(200, audio, "audio/wav")

    def _save_record(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= 64 * 1024:
            return self._json(413, {"error": "기록이 너무 큽니다"})
        try:
            req = json.loads(self.rfile.read(length))
        except ValueError:
            return self._json(400, {"error": "기록 형식이 잘못됐습니다"})
        row = {k: str(req.get(k, "")).replace("\n", " ").strip()[:300] for k in RECORD_FIELDS}
        row["saved_at"] = datetime.now().isoformat(timespec="seconds")
        missing = [k for k in ("participant", "consent", "task_name", "condition", "outcome") if not row[k]]
        if missing or row["consent"] != "yes":
            return self._json(400, {"error": f"빠진 칸: {', '.join(missing) or '동의'}"})
        RECORDS.parent.mkdir(parents=True, exist_ok=True)
        new = not RECORDS.exists()
        # 덮어쓰지 않고 한 줄씩 덧붙인다 (결과는 쌓기만 한다)
        with RECORDS.open("a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=RECORD_FIELDS)
            if new:
                w.writeheader()
            w.writerow(row)
        self._json(200, {"ok": True, "saved_at": row["saved_at"]})

    def log_message(self, fmt: str, *args) -> None:   # 요청 줄만 짧게
        sys.stderr.write(f"  {self.command} {self.path} {args[1] if len(args) > 1 else ''}\n")


def lan_ip() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="model_b", help="models.REGISTRY 의 이름 (기본 model_b: 하루 500회)")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--lan", action="store_true",
                    help="같은 와이파이의 휴대폰에서도 열기. 그 와이파이의 누구나 이 노트북의 무료 한도를 쓸 수 있으니 시연 때만 켠다")
    args = ap.parse_args()

    Handler.adapter = models.get(args.model)
    host = "0.0.0.0" if args.lan else "127.0.0.1"
    server = ThreadingHTTPServer((host, args.port), Handler)
    print(f"한 걸음 시제품 — 모델: {args.model}")
    print(f"  이 노트북: http://127.0.0.1:{args.port}")
    if args.lan:
        print(f"  휴대폰(같은 와이파이): http://{lan_ip()}:{args.port}")
    print("  끝내려면 Ctrl+C")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
