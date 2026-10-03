"""정답 경로를 따라가며 모델에 물어보고, 원문 응답을 저장한다.

사용법:
    python src/run_eval.py --model echo --run demo
    python src/run_eval.py --model model_a --run 1차측정

이 스크립트는 채점하지 않는다. 응답만 모은다.
채점(0/1)은 사람이 results.csv 에 넣고, 집계는 score.py 가 한다.
사람이 채점하는 이유: 자동 채점을 만들면 그 채점기를 다시 검증해야 한다.
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime
from pathlib import Path

import models

ROOT = Path(__file__).resolve().parent.parent


def load_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, help="models.REGISTRY 의 이름")
    ap.add_argument("--run", default=datetime.now().strftime("%m%d_%H%M"))
    ap.add_argument("--steps", default=str(ROOT / "data" / "steps.csv"))
    ap.add_argument("--tasks", default=str(ROOT / "data" / "tasks.csv"))
    args = ap.parse_args()

    adapter = models.get(args.model)
    steps = load_rows(Path(args.steps))
    tasks = {t["task_id"]: t for t in load_rows(Path(args.tasks))}

    out_dir = ROOT / "results" / args.run / args.model
    scored_path = out_dir / "results.csv"
    # 이미 있는 실행은 덮어쓰지 않는다. 사람이 넣은 채점이 지워지기 때문이다.
    if scored_path.exists():
        raise SystemExit(
            f"이미 있는 실행입니다: {scored_path}\n"
            "다른 --run 이름을 쓰세요. (생략하면 실행 시각으로 정해집니다)"
        )
    (out_dir / "raw").mkdir(parents=True, exist_ok=True)

    fields = [
        "run_id", "model", "task_id", "step_no", "risk",
        "target_ok", "action_ok", "order_ok", "hallucination",
        "raw_response_file", "note",
    ]

    history: dict[str, list[str]] = {}
    written = skipped = 0

    with scored_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()

        for row in steps:
            task_id, step_no = row["task_id"], row["step_no"]
            task = tasks.get(task_id)
            if not task or not task.get("task_name"):
                skipped += 1
                continue

            image = ROOT / "data" / row["screen_file"]
            if not image.exists():
                print(f"  건너뜀 (화면 없음): {row['screen_file']}")
                skipped += 1
                continue

            past = " → ".join(history.get(task_id, []))
            resp = adapter.call(image, task["task_name"], past)

            raw_name = f"{task_id}_{int(step_no):02d}.txt"
            (out_dir / "raw" / raw_name).write_text(
                resp.text or f"[오류] {resp.error}", encoding="utf-8"
            )

            writer.writerow({
                "run_id": args.run,
                "model": adapter.name,
                "task_id": task_id,
                "step_no": step_no,
                "risk": task.get("risk", "normal"),
                # 아래 네 칸은 비워 둔다. 사람이 원문을 보고 채운다.
                "target_ok": "", "action_ok": "", "order_ok": "", "hallucination": "",
                "raw_response_file": f"raw/{raw_name}",
                "note": "" if resp.ok else f"호출 실패: {resp.error}",
            })
            history.setdefault(task_id, []).append(row["gold_target"])
            written += 1

    print(f"\n완료: {written}건 기록, {skipped}건 건너뜀")
    print(f"응답 원문: {out_dir / 'raw'}")
    print(f"채점 시트: {scored_path}")
    print("\n다음 할 일: 원문을 보며 results.csv 의 0/1 칸을 채우고")
    print(f"           python src/score.py {scored_path}")


if __name__ == "__main__":
    main()
