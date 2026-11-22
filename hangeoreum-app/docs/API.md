# 한 걸음 로컬 API

컴퓨터는 사설 IPv4 연결을 받고 8754부터 8757까지의 포트를 순서대로 시도한다. 연결 QR의 인증서 SHA-256 지문을 Android가 확인한 뒤 TLS로 통신한다. 앱은 사설 IPv4 주소만 받는다. Google에 접속할 때는 시스템 신뢰 저장소와 Python이 인식하는 시스템 프록시 설정을 사용한다. 브라우저 전용 PAC나 인증 프록시 자동 로그인은 Windows 환경에서 확인이 필요하다.

연결 글 형식은 `HG4|사설 IPv4|포트|SHA-256 지문|일회용 비밀값`이다. 3분 동안 유효하며 연결에 성공하면 닫힌다. 아래 API에서 `/api/pair` 외 모든 요청은 `Authorization: Bearer <token>`이 필요하다. 쓰기 요청은 UTF-8 JSON이며 `Content-Type: application/json`을 넣는다.

| 요청 | 보낼 값 | 성공 응답 |
|---|---|---|
| POST `/api/pair` | `secret`, 앱 설치 시 만든 32자리 16진수 `device_id` | `token`, `health` |
| GET `/api/health` | 없음 | `protocol: 4`, `laptop`, `boot_id`, `session`, `mode`, `key_set`, `ai`, `stage`, `diagnostic`, `model` |
| GET `/api/tasks` | 없음 | `tasks` 배열의 `id`, `name`, `risk` |
| POST `/api/guide` | `task_id`, `context`, `privacy_checked: true`, 최신 `session`, 새 32자리 16진수 `request_id`, Base64 `photo`. 연습은 `fixture`, 직접 입력은 `custom_task`를 추가한다. 실모드 고위험 과업은 사진 없이 중단 안내를 받을 수 있다. | `outcome`이 `guide`, `stop`, `done` 중 하나다. 안내에만 `target`, `target_kind`(text 또는 icon), `instruction`, `location`, `guide_text`, `check_recipient`가 있다. 안내·중단·완료 확인에는 `explanation`과 `explanation_source`가 있다. `model_generated`는 검사에 통과한 모델 문장, `model_evidence`는 모델 응답에서 가져온 화면 단서, `rule`은 고정 안내다. 연습 모드의 출처는 `data_source=mock_test`로 구별한다. 중단은 `reason_code`와 다음 행동을 담은 `message`도 준다. 완료 확인은 `message`를 준다. 공통 값은 `mode`, `data_source`, `guide_id`, `session`, `record`다. |
| POST `/api/speak` | 이 휴대폰의 `guide_id`, 최신 `session` | 서버에서 통과한 안내의 `text`, `session`. 사용 가능한 시간은 5분이다. 앱이 휴대폰의 오프라인 한국어 TTS로 읽는다. |
| POST `/api/record` | `id`, `data_source`, `participant`, `task_id`, `age_band`, `device`, `condition`, `outcome`, `seconds`, `consent`, `hints`, `wrong_taps`, `gate_stops`, `wrong_guides` | `record`. 같은 기기·출처·ID와 같은 내용은 기존 기록을 돌려준다. 값이 바뀌면 409다. |
| GET `/api/records?source=mock_test&offset=0` | `source`는 `mock_test`, `model_test`, `user_test`, `operational` 중 하나다. | 현재 휴대폰의 `records` 100개 이내와 `next_offset` |

`ai` 상태는 `missing`, `unchecked`, `checking`, `ready`, `failed`다. `mode`는 `live` 또는 `practice`다. `context` 값은 `unknown`, `general`, `settings`, `message`, `financial`, `authentication`이다. JPEG, PNG, WEBP를 받고 4 MiB를 넘는 요청은 중단한다. 실제 호출 전에 사진을 다시 인코딩해 EXIF 등의 메타데이터를 제거한다.

가족 기록의 참가자 번호는 `P01` 같은 형식이다. `age_band`는 `under60`, `60s`, `70s`, `80plus`, `device`는 `galaxy`, `other`다. `condition`은 `alone`, `with_app`, `outcome`은 `independent`, `with_help`, `stopped`다. `user_test` 저장에는 참가자 동의가 필요하다. 손으로 입력한 관찰 기록이며 자동 성공률에 넣지 않는다.

오류 응답은 `{"error":{"code":"ai_tls","message":"컴퓨터의 날짜와 인터넷 인증서를 확인해 주세요.","stage":"image"}}` 같은 형식이다. 받은 경우 Google HTTP 상태와 검증한 모델 이름을 함께 담는다. 인증 실패는 401, 만료 QR은 403, 세션 변경·중복 요청은 409, 크기 초과는 413, 사진 형식은 415, AI 준비 상태는 428, 요청 집중은 429를 사용한다. Google 오류가 나면 연결 값은 보존된다. 사진 단계는 모드·키·서버 실행 상태가 바뀐 전후를 확인한다. 이전 화면의 응답은 폐기한다. 이미 보낸 Google 요청은 앱에서 기다리기를 취소해도 Google에서 처리될 수 있다.

## 저장 위치와 출처

| 값 | 자료 |
|---|---|
| `synthetic` | 연습용 합성 사진. APK와 컴퓨터에 동일 사진이 들어 있다. |
| `mock_test` | 연습 사진 검사나 연습 가족 기록. |
| `model_test` | 실제 모드에서 Gemini 사진 요청을 한 사용 기록. 모델 정확도 지표와 사용성 검사는 별도 실험에 기록한다. |
| `user_test` | 함께 해 본 분이 동의한 실제 관찰 기록. 사용성 평가는 별도 기준에 맞춰 계산한다. |
| `operational` | 데이터가 Google로 가기 전 컴퓨터에서 중단한 실제 모드 기록. |

SQLite의 출처별 폴더에는 과업 ID, 판정, 시간, 모델 이름 및 오류 코드 정도만 남긴다. 승인된 음성 문구는 서버 메모리에서 5분 동안 쓸 수 있다. 사진, 원문 답, 사진 속 버튼 문장은 메모리에서 처리한다. 기기 인증용 값은 Android Keystore로 보호하며 서버 DB에는 해시를 저장한다. Windows API 키는 DPAPI CurrentUser로 암호화한다.

[Gemini 모델 목록](https://ai.google.dev/api/models) · [생성 요청](https://ai.google.dev/api/generate-content) · [이미지 입력](https://ai.google.dev/gemini-api/docs/image-understanding)

0.5.2 앱은 승인된 안내문을 휴대폰 오프라인 한국어 음성으로 바로 읽는다. /api/speak는 이전 앱과의 호환을 위해 유지한다.
