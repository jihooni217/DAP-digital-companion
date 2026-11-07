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
            self._json(200, {"tasks": load_tasks(), "model": self.adapter.name})
        elif self.path == "/api/records":
            self._json(200, {"records": load_records()})
        else:
            self._json(404, {"error": "없는 주소"})

    def do_POST(self) -> None:
        if self.path == "/api/record":
            return self._save_record()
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
