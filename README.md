# 디지털 동행 — DAP 2026-2

스마트폰 화면 안내 AI의 정확도를 재고, 틀릴 것 같으면 멈추는 안내 카드를 만든다.

대구대학교 2026-2학기 문제해결형 답(DAP, DU Active PBL) / AI·디지털 영역
팀 거제야허 · 지도교수 (컴퓨터소프트웨어)

## 폴더

```
CLAUDE.md          프로젝트 맥락 — Claude Code가 먼저 읽는다
data/
  tasks.csv        측정할 과업 목록 (1차시에 채움)
  steps.csv        과업별 정답 경로 (2차시에 채움)
  screens/         스크린샷 — 개인정보 가린 것만
  LABELING.md      라벨링 지침
src/
  models.py        모델 호출 어댑터 (여기만 API를 안다)
  run_eval.py      정답 경로를 따라가며 응답 수집
  score.py         채점 결과 집계
results/           실행별 결과 (run_id/model/ 아래로 쌓임)
docs/              회의록, 주간보고서, 포트폴리오
```

## 해보기

아직 모델을 안 정했어도 배관은 확인할 수 있습니다.

```bash
pip install pandas
python src/score.py data/results_sample.csv     # 샘플 집계
python src/run_eval.py --model echo --run demo  # 가짜 모델로 파이프라인 확인
```

## 흐름

1. `data/tasks.csv` 에 과업 15종을 채운다 (1차시)
2. 스크린샷을 찍어 `data/screens/` 에 넣고 `steps.csv` 에 정답 경로를 라벨링한다 (2차시)
3. `src/models.py` 의 TODO 두 곳에 모델을 붙인다
4. `run_eval.py` 로 응답을 모으고, 사람이 0/1 채점을 넣는다
5. `score.py` 로 집계한다 (3차시)

## 규칙

`CLAUDE.md` 에 있습니다. 특히 개인정보와 고위험 과업 항목은 신청서에 약속한 내용이라
반드시 지켜야 합니다.
