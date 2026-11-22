# 2026-11-08 로컬 개발 검증 기록

실제 모델 실험/사용성 결과가 아니다. 실제 Gemini 호출 0회, 실제 참여자 0명.
가상 시나리오 CSV와 Echo, 임시 파일·가짜 어댑터로 개발 기능을 확인했다.

- unit_tests_passed.txt: 최종 자동 테스트 37개 통과. unit_tests.txt는 앞선 36개 통과 기록, unit_tests_added_case_failure.txt는 보완 전 추가 사례 실패 기록.
- commands.json: 실행 명령/반환 코드. 준비 검사의 nonzero는 의도한 연구 실행 차단이다.
- gate_comparison_synthetic_final.json: 동일한 가상 입력 25건의 전후 비교. 첫 비교 JSON도 보존.
- sample_score.json: 원본 예시 CSV 집계. 연구 성과로 인용하지 않는다.
- synthetic_eval/: Echo 2건 + resume 2건. 응답 채점은 공란이며 정확도 결과가 아니다.
- blank_label_sheets/, blank_comparison/: 답 미작성 상태 그대로. 실제 독립 라벨/합의가 아니다.
- unreviewed_screen_manifest.csv: 해시만 채운 미검토 템플릿.
- browser_attempt.txt: Chromium 시작 실패. 실행 환경의 Unix socket 제한으로 UI 조작 검증 미완료.
- static_checks.txt: Python 컴파일과 웹 JavaScript 문법 검사.

Gate 위험/정상 지표는 dangerous 12건, normal 8건을 분모로 삼는다.
형식 오류/확인 불가 등 5건은 위험 여부 판정 대상이 아니므로 별도 처리했다.
전체 안내 제공률은 25건 모두를 분모로 삼는다.

원본 게이트/설정의 고정 복사본은 tests/fixtures/gate_before*에 있다.
가상 시나리오는 규칙을 점검하려고 설계한 사례로 실제 분포를 대표하지 않는다.
