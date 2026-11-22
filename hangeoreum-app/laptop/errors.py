"""Messages for the laptop and phone. Diagnostic codes carry no user data."""
MESSAGES = {
    'key_missing': '컴퓨터에서 AI 키를 넣어 주세요.',
    'key_format': 'Google AI Studio에서 복사 버튼을 눌러 키만 붙여 넣어 주세요.',
    'key_invalid': 'Google에서 키를 거절했어요. AI Studio에서 키를 다시 복사해 주세요.',
    'key_expired': 'AI Studio에서 새 키를 만들어 붙여 넣어 주세요.',
    'key_restricted': 'AI Studio에서 이 키가 Gemini API에 쓸 수 있는지 확인해 주세요.',
    'key_permission': 'Google AI Studio에서 키와 사용 권한을 확인해 주세요.',
    'key_storage': 'AI 키 저장 공간을 확인해 주세요.',
    'key_not_remembered': '이번에는 이 창을 켜 둔 동안 키를 써요. 다음에 열 때 키를 확인해 주세요.',
    'model_unavailable': '컴퓨터에서 AI 시험을 다시 해 주세요.',
    'quota': 'AI 사용 한도에 닿았어요. 잠시 뒤 다시 해 주세요.',
    'ai_dns': 'Google 주소를 찾기 어려워요. 컴퓨터의 DNS 설정을 확인해 주세요.',
    'ai_proxy': '컴퓨터의 인터넷 중계 설정을 확인해 주세요.',
    'ai_tls': '컴퓨터의 날짜와 인터넷 인증서를 확인해 주세요.',
    'ai_timeout': 'AI 답이 늦어요. 잠시 뒤 다시 해 주세요.',
    'ai_network': '컴퓨터에서 Google로 가는 연결을 확인해 주세요.',
    'ai_service': 'Google AI가 쉬고 있어요. 잠시 뒤 다시 해 주세요.',
    'ai_request': 'Google AI의 요청 형식을 확인해 주세요.',
    'ai_incomplete': 'AI 답이 중간에 끊겼어요. 다시 해 주세요.',
    'ai_response': 'AI 답을 읽기 어려워요. 다시 해 주세요.',
    'ai_blocked': 'AI가 이 사진의 안내를 멈췄어요.',
    'ai_test_image': 'AI 시험 사진의 답이 달라요. 시험을 다시 해 주세요.',
    'ai_checking': '컴퓨터에서 AI를 시험하고 있어요.',
    'ai_unchecked': '컴퓨터에서 AI 시험을 해 주세요.',
    'pair_expired': '컴퓨터에서 새 QR을 띄워 주세요.',
    'pair_busy': '잠시 뒤 새 QR로 연결해 주세요.',
    'auth': '컴퓨터에서 QR을 띄우고 다시 연결해 주세요.',
    'session_changed': '연결 상태가 바뀌었어요. 사진을 다시 골라 주세요.',
    'request_repeat': '같은 사진을 확인 중이에요. 새로 시작해 주세요.',
    'busy': '다른 사진을 보고 있어요. 잠시 뒤 다시 해 주세요.',
    'photo_type': '열 수 있는 사진을 골라 주세요.',
    'photo_size': '크기가 작은 사진을 골라 주세요.',
    'privacy': '사진 속 이름, 전화번호, 비밀번호를 먼저 가려 주세요.',
    'practice_photo': '화면에서 연습 사진을 골라 주세요.',
    'guide_expired': '사진을 다시 골라 안내를 받아 주세요.',
    'bad_input': '입력한 내용을 확인해 주세요.',
    'record_conflict': '이미 저장된 기록이에요.',
    'not_found': '앱과 컴퓨터의 버전을 확인해 주세요.',
    'storage': '컴퓨터의 저장 공간과 폴더 권한을 확인해 주세요.',
    'port': '한 걸음 창을 닫고 다시 켜 주세요.',
    'startup': 'ZIP을 새 폴더에 모두 풀고 다시 열어 주세요.',
}

class Problem(Exception):
    def __init__(self, code, status=400, *, provider_status=None, stage=None, model=None):
        super().__init__(code)
        self.code, self.status = code, status
        self.provider_status, self.stage, self.model = provider_status, stage, model

    def payload(self):
        return {k: v for k, v in {
            'code': self.code, 'message': MESSAGES[self.code], 'stage': self.stage,
            'http_status': self.provider_status, 'model': self.model,
        }.items() if v is not None}
