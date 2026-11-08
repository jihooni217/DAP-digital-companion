# 디지털 동행 — DAP 2026-2

스마트폰 화면 안내 AI의 정확도를 재고, 틀릴 것 같으면 멈추는 안내 카드를 만든다.

대구대학교 2026-2학기 문제해결형 답(DAP, DU Active PBL) / AI·디지털 영역
팀 거제야허 · 지도교수 (컴퓨터소프트웨어)

> **처음이면 [docs/처음_시작하기.md](docs/처음_시작하기.md) 부터.** GitHub 초대 받기, 내 컴퓨터로 받기,
> 파이썬과 API 키, 시제품 켜기, 고친 것 올리기를 순서대로 적어 두었다.

## 폴더

```
CLAUDE.md          프로젝트 맥락과 지킬 것 — Claude Code가 먼저 읽는다
data/
  tasks.csv        측정할 과업 목록
  steps.csv        과업별 정답 경로 (두 명이 따로 라벨링한 뒤 확정)
  screens/         스크린샷 — 개인정보 가린 것만
  LABELING.md      라벨링·채점 지침
src/
  models.py        모델 호출 어댑터 (여기만 API를 안다). 모델 2종은 1차시에 정함
  run_eval.py      정답 경로를 따라가며 응답 수집
  score.py         채점 결과 집계
prototype/         시제품 「한 걸음」 — 화면을 올리면 안내 카드, 위험하면 멈춤 (prototype/README.md)
survey/            사전 설문 페이지 (결과 요약은 docs/설문_결과.md)
results/           실행별 결과 (덮어쓰지 않고 쌓음)
docs/              회의록, 회의 사이 기록, 설문 결과, 보고서 메모
```

## 해보기

시제품: `prototype/한걸음_켜기.bat` 더블클릭 (자세히는 [처음_시작하기](docs/처음_시작하기.md) 5단계).

측정 배관 확인 (pandas 필요):

```bash
pip install pandas
python src/score.py data/results_sample.csv     # 샘플 집계
python src/run_eval.py --model echo --run demo  # 가짜 모델로 파이프라인 확인 (API 키 필요 없음)
```

## 흐름

1. `data/tasks.csv` 에 측정할 과업을 정한다 (1·2차시)
2. 스크린샷을 찍어 `data/screens/` 에 넣고 `steps.csv` 에 정답 경로를 라벨링한다 (2차시)
3. `run_eval.py` 로 모델 2종의 응답을 모으고, 사람이 0/1 채점을 넣는다
4. `score.py` 로 집계하고 Safety Gate 기준을 정한다 (3차시)
5. 시제품 「한 걸음」으로 가족·지인 3~5명 확인 (4차시)

**만드는 것보다 재는 것이 먼저다.** 정확도가 낮게 나와도 그 자체가 결과물이다.

## 규칙

`CLAUDE.md` 에 있습니다. 특히 개인정보와 고위험 과업 항목은 신청서에 약속한 내용이라
반드시 지켜야 합니다.
