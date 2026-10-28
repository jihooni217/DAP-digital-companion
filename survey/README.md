# 스마트폰 사용 경험 설문

**설문 링크: https://jihooni217.github.io/smartphone-survey/** — 이 주소를 가족분들께 보낸다.

응답자가 휴대폰으로 직접 입력한다. 응답자 번호·받은 팀원은 기록하지 않는다 (익명성).
4-1번은 40·50대를 고른 분께만 나타난다 (60대 이상 가족이 도움을 청하는 일).

## 공개 페이지와 이 폴더의 관계

- 공개 페이지는 별도 공개 저장소 `jihooni217/smartphone-survey` 의 `index.html` 이다.
- **원본은 이 폴더의 `index.html`** 이다. 고치면 공개 저장소에도 같은 파일을 복사해 올려야 반영된다.
- 이 비공개 저장소(`DAP-digital-companion`)는 공개하지 않는다.

## 저장 위치

Supabase 프로젝트 `dap-survey` (서울). 알바가드 프로젝트와 별개다.

- 웹 폼은 응답을 **넣기만** 할 수 있다. 읽기·수정·삭제는 막혀 있다 (`schema.sql` 의 RLS).
- 페이지에 들어 있는 키는 공개용(publishable) 키다. **secret 키는 절대 여기에 넣지 않는다.**
- 응답 확인과 CSV 내려받기는 대시보드 Table Editor 에서만 한다 (프로젝트 소유자).
  내려받은 CSV는 `data/survey_responses.csv` 로 저장해 분석한다.
