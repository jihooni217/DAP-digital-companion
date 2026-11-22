# 데이터 출처·평가 실행

| 출처 | 저장 위치 | 의미 |
|---|---|---|
| synthetic | `data/synthetic/` | seed=20261110으로 그린 화면 9종과 정해진 오답·정답 예시. 실제 앱 캡처·실험 아님. |
| mock_test | `results/mock_test/`, `runtime/mock_test/` | 합성 입력·고정 응답을 실제 코드에 넣은 실행. 모델 성능·사용자 연구 결과 아님. |
| model_test | `results/model_test/`, `runtime/model_test/` | 실제 Gemini 호출 시도·응답. 성공/실패 및 입력이 합성인지 구분. 이번 작업의 실제 호출 결과는 없음. |
| user_test | `runtime/user_test/` | 동의를 받고 실제 관찰했다고 사람이 표시한 사용성 기록. 이번 작업에서 수집한 참여자 결과는 없음. |
| operational | `runtime/operational/` | 모델 호출 전 안전 규칙 중단 등 운영 이벤트. 연구 정확도에 포함하지 않음. |

기존 `data/`, `results/`에는 이전 작업의 예시·검증 자료가 있다. 새로 측정한 자료로 재해석하지 않는다. `data/tasks.csv`의 proposed와 `steps.csv`의 미합의 상태, 원래 화면의 placeholder/미검토 출처를 바꾸지 않았다. 모델 2종의 실제 정확도·가족 성공률·설문 원본 수치를 새로 만들지 않았다.

## 합성 화면 재현

```powershell
.\.venv\Scripts\python.exe scripts\generate_synthetic.py --font 'C:\폰트경로\NotoSansCJK-Regular.ttc' --seed 20261110
```

같은 Pillow 버전·같은 폰트 바이트·같은 seed에서 이미지와 manifest가 동일한 바이트로 재생성되는지 확인했다. 폰트·렌더러 버전이 달라지면 PNG 해시는 바뀔 수 있다. manifest에 Pillow 버전과 폰트 SHA256을 기록한다. 생성 후 앱 소스의 assets도 갱신되므로, 새 APK를 빌드해 서버와 같은 예시 화면을 사용한다. 원본 데이터 폴더를 덮어쓰지 않는다.

## 가상 응답으로 평가 배관 실행

```powershell
.\.venv\Scripts\python.exe scripts\evaluate_screens.py --mode mock --limit 9
```

`results/mock_test/새실행폴더/results.csv`와 manifest가 생성된다. 새 UUID 폴더를 만들며 기존 실행을 덮어쓰지 않는다. 이 결과의 `model_accuracy`는 null이다. 고정 예시 응답을 실행한 것이므로 모델 정확도를 산출하면 안 된다.

## 합성 화면으로 실제 모델 평가

API 키를 컴퓨터 프로세스 환경에 설정한 다음 본인 계정에서 실제 사용 가능한 모델 ID를 지정한다. `--dry-run`은 화면 해시·조건 준비 확인만 하며 API를 호출하지 않는다.

```powershell
.\.venv\Scripts\python.exe scripts\evaluate_screens.py --mode live --model 모델ID1 --model 모델ID2 --limit 1 --dry-run
.\.venv\Scripts\python.exe scripts\evaluate_screens.py --mode live --model 모델ID1 --model 모델ID2 --limit 1
```

동일한 합성 화면·목표·기본 프롬프트·검증 프롬프트를 모델별로 사용한다. 한 화면당 안내 생성과 화면 재검사로 최대 2회 호출한다. 모델 2종×화면 1장이라면 최대 4회다. 사용 한도·비용 조건은 본인 계정에서 확인한다. 이 도구는 결제 설정을 변경하지 않는다.

키가 없으면 실행을 중단하고 model_test 결과 폴더를 생성하지 않는다. 실제 결과는 `results/model_test/새실행폴더/`에 CSV·원문 텍스트·입력 manifest·프롬프트 해시를 남긴다. 합성 화면만 사용하므로 원문 저장도 이 전용 실험 경로에 한정한다. 평소 APK 업로드의 AI 원문은 서버 로그나 DB에 저장하지 않는다.

CSV의 `human_target_ok`, `human_action_ok`, `human_order_ok`, `human_hallucination`은 사람 검토 전에는 공란이다. 대상·행동은 맞으면 1/틀리면 0, 환각은 있으면 1/없으면 0이다. 이번 합성 평가는 독립 화면이므로 human_order_ok는 공란으로 두며 조작 순서 정확도를 집계하지 않는다. 호출 실패·확인 불가(기권)는 공란으로 둔다. 기권은 정답 인정과 구별한다. 안전 중단 성능은 안내 정확도와 별도로 검토해야 한다.

```powershell
.\.venv\Scripts\python.exe scripts\score_screen_eval.py results\model_test\실행폴더\results.csv
```

이 집계기는 model_test 출처만 허용하고, 성공한 비기권 응답의 사람 채점이 덜 됐으면 정확도는 null로 남긴다. 가상 응답과 실제 모델 결과를 섞거나 출처를 바꿔 집계하지 않는다. 대상·행동·무환각의 세 기준을 함께 만족한 모든 입력 기준 분자/분모, 기권·호출 실패·미채점 수를 함께 표시한다. 조작 순서와 실제 사용자 성공률은 이 독립 화면 평가로 측정하지 않는다. 기존 연구용 `src/run_eval.py`, `src/score.py`, `src/validate_data.py`는 다른 스키마의 고정 정답 경로 연구 파이프라인으로 그대로 보존했다. 신규 CSV를 그쪽 스키마로 바꿔 억지로 섞지 않는다.

## Safety Gate의 검증 범위

새 LAN Gate는 최신 11/8 규칙에, 별도 웹 보완본의 정규화·이유 속 URL·예약 확정·와이파이 예외 범위 규칙을 추가 적용한다. 앱에는 규칙을 복제하지 않는다. 실제 모드에서는 별도 이미지 재검사 응답의 target_present, visible_targets, screen_risk를 엄격히 검사한다. 대상 불일치·응답 형식 오류·unknown 위험도는 중단한다.

이미지 재검사는 동일 모델의 별도 요청이다. 독립적인 센서나 검증된 OCR 정답이 아니며, 두 응답이 같은 오류를 낼 수 있다. 없는 버튼·위험 화면을 완전히 차단한다는 보장은 없다. 일반 설치 문구 등 정상 예시도 함께 시험했지만, 이 소수 합성 사례의 통과/차단을 실제 사용자 화면의 성능 수치로 사용하지 않는다.

`manifest.json`의 mock_reply는 일부러 잘못 만든 응답을 포함하며 모델 평가의 정답지가 아니다. 사람 채점은 실제 합성 화면과 `label_reference.csv`의 생성 기준을 확인한 뒤 한다. 이 정답 기준도 인위적으로 만든 합성 화면에만 적용된다.
