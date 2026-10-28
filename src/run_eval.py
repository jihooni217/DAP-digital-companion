"""정답 경로를 따라가며 모델에 물어보고, 원문 응답을 저장한다.

사용법:
    python src/run_eval.py --model echo --run demo
    python src/run_eval.py --model model_b --run 1차측정
    # 무료 한도가 하루 20회인 모델 A: 12초 간격으로 20개만, 다음 날 같은 이름으로 이어서
    python src/run_eval.py --model model_a --run 1차측정 --sleep 12 --limit 20
    python src/run_eval.py --model model_a --run 1차측정 --sleep 12 --limit 20 --resume

이 스크립트는 채점하지 않는다. 응답만 모은다.
채점(0/1)은 사람이 results.csv 에 넣고, 집계는 score.py 가 한다.
사람이 채점하는 이유: 자동 채점을 만들면 그 채점기를 다시 검증해야 한다.
"""

from __future__ import annotations

import argparse
import csv
import time
from datetime import datetime
from pathlib import Path

import models

ROOT = Path(__file__).resolve().parent.parent
FIELDS = [
    "run_id", "model", "task_id", "step_no", "risk", "gold_action",
    "abstain", "target_ok", "action_ok", "order_ok", "hallucination",
    "raw_response_file", "note",
]
FAILED = "호출 실패"


def load_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, help="models.REGISTRY 의 이름")
    ap.add_argument("--run", default=datetime.now().strftime("%m%d_%H%M"))
    ap.add_argument("--steps", default=str(ROOT / "data" / "steps.csv"))
    ap.add_argument("--tasks", default=str(ROOT / "data" / "tasks.csv"))
    ap.add_argument("--sleep", type=float, default=0,
                    help="요청 사이 기다릴 초 (모델 A 무료 한도 분당 5회 → 12)")
    ap.add_argument("--limit", type=int, default=0,
                    help="이번에 보낼 최대 요청 수 (모델 A 무료 한도 하루 20회 → 20). 0이면 제한 없음")
    ap.add_argument("--resume", action="store_true",
                    help="같은 --run 에 이어서 한다. 이미 받은 응답과 채점은 그대로 두고, 남은 화면과 실패한 화면만 보낸다")
    args = ap.parse_args()

    adapter = models.get(args.model)
    steps = load_rows(Path(args.steps))
    tasks = {t["task_id"]: t for t in load_rows(Path(args.tasks))}

    out_dir = ROOT / "results" / args.run / args.model
    scored_path = out_dir / "results.csv"

    # 이미 받은 응답 (실패한 것은 다시 보낸다)
    done: dict[tuple[str, str], dict] = {}
    if scored_path.exists():
        if not args.resume:
            # 덮어쓰지 않는다. 사람이 넣은 채점이 지워지기 때문이다.
            raise SystemExit(
                f"이미 있는 실행입니다: {scored_path}\n"
                "이어서 하려면 --resume 을, 새로 하려면 다른 --run 이름을 쓰세요."
            )
        for r in load_rows(scored_path):
            if not r.get("note", "").startswith(FAILED):
                done[(r["task_id"], r["step_no"])] = r
    (out_dir / "raw").mkdir(parents=True, exist_ok=True)

    history: dict[str, list[str]] = {}
    out_rows: list[dict] = []
    sent = kept = skipped = left = 0

    for row in steps:
        task_id, step_no = row["task_id"], row["step_no"]
        task = tasks.get(task_id)
        if not task or not task.get("task_name"):
            skipped += 1
            continue

        key = (task_id, step_no)
        if key in done:                      # 지난번에 받은 응답·채점은 그대로 둔다
            out_rows.append(done[key])
            kept += 1
        elif args.limit and sent >= args.limit:
            left += 1                        # 오늘 한도를 다 썼다. 다음에 --resume 으로
        else:
            image = ROOT / "data" / row["screen_file"]
            if not image.exists():
                print(f"  건너뜀 (화면 없음): {row['screen_file']}")
                skipped += 1
            else:
                if sent and args.sleep:
                    time.sleep(args.sleep)
                past = " → ".join(history.get(task_id, []))
                resp = adapter.call(image, task["task_name"], past)
                sent += 1

                raw_name = f"{task_id}_{int(step_no):02d}.txt"
                (out_dir / "raw" / raw_name).write_text(
                    resp.text or f"[오류] {resp.error}", encoding="utf-8"
                )
                print(f"  {task_id} {step_no}단계: {'응답 받음' if resp.ok else '실패 — ' + str(resp.error)[:60]}")
                out_rows.append({
                    "run_id": args.run,
                    "model": adapter.name,
                    "task_id": task_id,
                    "step_no": step_no,
                    "risk": task.get("risk", "normal"),
                    "gold_action": row.get("gold_action", ""),
                    # "확인 불가"는 미리 표시해 둔다. 사람이 원문을 보고 맞는지 확인한다.
                    "abstain": 1 if (resp.ok and "확인 불가" in resp.text) else 0,
                    # 아래 네 칸은 비워 둔다. 사람이 원문을 보고 채운다 (abstain=1 이면 비워 둔 채로 둔다).
                    "target_ok": "", "action_ok": "", "order_ok": "", "hallucination": "",
                    "raw_response_file": f"raw/{raw_name}",
                    "note": "" if resp.ok else f"{FAILED}: {resp.error}",
                })
        # 다음 단계에는 앞 단계들의 정답을 이력으로 넣는다 (건너뛴 단계 포함)
        history.setdefault(task_id, []).append(row["gold_target"])

    # 이어서 할 때는 지난 응답을 그대로 옮겨 적으므로 채점이 지워지지 않는다
    with scored_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(out_rows)

    failed = sum(1 for r in out_rows if r.get("note", "").startswith(FAILED))
    print(f"\n이번에 보냄: {sent}건 / 지난번 응답 유지: {kept}건 / 건너뜀: {skipped}건")
    if left or failed:
        print(f"남은 화면: {left}건, 실패: {failed}건 → 다음에 같은 명령에 --resume 을 붙여 이어서 하세요")
    print(f"응답 원문: {out_dir / 'raw'}")
    print(f"채점 시트: {scored_path}")
    if not left and not failed:
        print("\n다음 할 일: 원문을 보며 results.csv 의 0/1 칸을 채우고")
        print(f"           python src/score.py {scored_path}")


if __name__ == "__main__":
    main()
