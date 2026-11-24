import base64
import http.client
import io
import json
import socket
import ssl
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from pathlib import Path
from urllib import error
from uuid import uuid4

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'laptop'))

from api import Server
from entry import acquire
from errors import Problem
from gemini import (FIXED_MODEL, Gemini, GUIDE_SCHEMA, PROMPT, VERIFY_PROMPT, VERIFY_SCHEMA, normalize_key,
                    transport_code)
from photos import ASSETS, clean_photo, probe
from policy import TASKS, assess, confirm, custom_task, zone_from_box
from service import Service
from storage import Storage


def visible(label='디스플레이', **overrides):
    return dict({'screen_risk': 'normal', 'action': 'tap', 'target_index': 0,
                 'visible_targets': [label], 'certain': True, 'reason': '화면 설정 목록입니다.'}, **overrides)


def agreed(**overrides):
    return dict({'target_visible': True, 'is_control': True, 'helps_task': True,
                 'box_2d': [790, 40, 860, 960]}, **overrides)


def packed(model_response, finish='STOP'):
    return {'candidates': [{'finishReason': finish, 'content': {'parts': [
        {'thought': True, 'text': 'private chain'}, {'text': json.dumps(model_response)}]}}]}


class FakeOpen:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def open(self, req, timeout):
        self.calls.append((req, timeout))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return io.BytesIO(json.dumps(reply).encode())


class FakeGemini:
    def __init__(self):
        self.probe_enter = threading.Event()
        self.probe_release = threading.Event()
        self.guide_enter = threading.Event()
        self.guide_release = threading.Event()
        self.probe_release.set()
        self.guide_release.set()
        self.check_problem = None
        self.guide_problem = None
        self.guide_calls = []
        self.guide_answer = visible()
        self.verify_calls = []
        self.verify_problem = None
        self.verify_answer = agreed()

    def check(self, key, image, progress):
        progress('models', None)
        progress('image', 'models/gemini-test-flash')
        self.probe_enter.set()
        self.probe_release.wait(5)
        if self.check_problem:
            raise self.check_problem
        return 'models/gemini-test-flash'

    def guide(self, key, model, image, task, context):
        self.guide_calls.append((key, model, image, task, context))
        self.guide_enter.set()
        self.guide_release.wait(5)
        if self.guide_problem:
            raise self.guide_problem
        return self.guide_answer

    def verify(self, key, model, image, task, target, action):
        self.verify_calls.append((model, image, task, target, action))
        if self.verify_problem:
            raise self.verify_problem
        return self.verify_answer


class GeminiTests(unittest.TestCase):
    def test_key_paste_accepts_wrappers_and_provider_token_punctuation(self):
        token = 'demo.part~sample+/='
        pasted = '\ufeff “de\u200bmo.part~sample+/=” \r\n'
        self.assertEqual(normalize_key(pasted), token)
        for bad in ('https://aistudio.google.com/apikey', 'Name: this-is-not-a-key', 'aa\r\nbb', '값만'):
            with self.subTest(bad=bad):
                with self.assertRaises(Problem) as error:
                    normalize_key(bad)
                self.assertEqual(error.exception.payload()['stage'], 'key')
                self.assertEqual(error.exception.code, 'key_format')

    def test_ai_check_sends_one_photo_to_flash_lite(self):
        photo = probe()
        opener = FakeOpen(packed({'color': photo.color, 'shapes': photo.count}))
        stages = []
        model = Gemini(opener).check('example_key_123', photo, lambda *args: stages.append(args))
        self.assertEqual(model, 'models/gemini-3.5-flash-lite')
        self.assertEqual(stages, [('image', model)])
        self.assertEqual(len(opener.calls), 1)
        req, timeout = opener.calls[0]
        self.assertTrue(req.full_url.endswith('/models/gemini-3.5-flash-lite:generateContent'))
        self.assertNotIn('example_key', req.full_url)
        self.assertEqual(req.get_header('X-goog-api-key'), 'example_key_123')
        self.assertEqual(timeout, 40)
        payload = json.loads(req.data)
        image = payload['contents'][0]['parts'][1]['inlineData']
        self.assertEqual(base64.b64decode(image['data']), photo.data)
        self.assertEqual(payload['generationConfig']['responseMimeType'], 'application/json')
        self.assertEqual(payload['generationConfig']['thinkingConfig']['thinkingLevel'], 'MINIMAL')

    def test_ai_check_errors_do_not_try_another_model(self):
        # 0.6.4: a 503 is sent once more to the SAME model. Every other error still ends at once.
        self.enterContext(patch('gemini.RETRY_PAUSE', 0.01))
        for status, code, sent in ((403, 'key_permission', 1), (404, 'model_unavailable', 1),
                                   (429, 'quota', 1), (503, 'ai_service', 2), (504, 'ai_timeout', 1)):
            with self.subTest(status=status):
                def refused():
                    return error.HTTPError('https://example.invalid', status, '', None, io.BytesIO(b'{}'))
                opener = FakeOpen(refused(), refused())
                with self.assertRaises(Problem) as caught:
                    Gemini(opener).check('example_key_123', probe(), lambda *_: None)
                self.assertEqual(caught.exception.code, code)
                self.assertEqual(caught.exception.stage, 'image')
                self.assertEqual(caught.exception.model, FIXED_MODEL)
                self.assertEqual(len(opener.calls), sent)
                for req, _ in opener.calls:
                    self.assertTrue(req.full_url.endswith('/models/gemini-3.5-flash-lite:generateContent'))

    def test_ai_check_passes_when_the_second_try_after_a_503_answers(self):
        self.enterContext(patch('gemini.RETRY_PAUSE', 0.01))
        photo = probe()
        busy = error.HTTPError('https://example.invalid', 503, '', None, io.BytesIO(b'{}'))
        opener = FakeOpen(busy, packed({'color': photo.color, 'shapes': photo.count}))
        stages = []
        model = Gemini(opener).check('example_key_123', photo, lambda *args: stages.append(args))
        self.assertEqual(model, FIXED_MODEL)
        self.assertEqual(stages, [('image', FIXED_MODEL)])
        self.assertEqual(len(opener.calls), 2)

    def test_ai_check_rejects_wrong_image_answer(self):
        provider = Gemini(FakeOpen(packed({'color': 'black', 'shapes': 50})))
        with self.assertRaises(Problem) as caught:
            provider.check('example_key_123', probe(), lambda *_: None)
        self.assertEqual(caught.exception.code, 'ai_test_image')
        self.assertEqual(caught.exception.stage, 'image')

    def test_gemini_dns_proxy_tls_timeout(self):
        tests = [(socket.gaierror(-2, 'synthetic'), 'ai_dns'),
                 (ssl.SSLCertVerificationError('synthetic'), 'ai_tls'),
                 (TimeoutError('synthetic'), 'ai_timeout'),
                 (OSError('Tunnel connection failed: 407'), 'ai_proxy'),
                 (ConnectionRefusedError('synthetic'), 'ai_network')]
        for signal, code in tests:
            with self.subTest(code=code):
                self.assertEqual(transport_code(error.URLError(signal)), code)
                provider = Gemini(FakeOpen(error.URLError(signal)))
                with self.assertRaises(Problem) as exc:
                    provider._json('fake-key', 'models', 'models')
                self.assertEqual(exc.exception.code, code)

    def test_gemini_http_statuses(self):
        checks = [(400, {'details': [{'reason': 'API_KEY_INVALID'}]}, 'key_invalid'),
                  (401, {}, 'key_invalid'),
                  (400, {'details': [{'reason': 'API_KEY_EXPIRED'}]}, 'key_expired'),
                  (403, {'details': [{'reason': 'API_KEY_SERVICE_BLOCKED'}]}, 'key_restricted'),
                  (403, {}, 'key_permission'), (404, {}, 'model_unavailable'),
                  (407, {}, 'ai_proxy'), (429, {}, 'quota'),
                  (503, {}, 'ai_service'), (504, {}, 'ai_timeout')]
        for status, details, code in checks:
            with self.subTest(code=code):
                exception = error.HTTPError('https://example.invalid', status, '', None,
                                            io.BytesIO(json.dumps({'error': details}).encode()))
                provider = Gemini(FakeOpen(exception))
                with self.assertRaises(Problem) as caught:
                    provider._json('fake-key', 'models/test:generateContent', 'guide')
                self.assertEqual(caught.exception.code, code)
                self.assertEqual(caught.exception.provider_status, status)

    def test_long_provider_operation_is_bounded(self):
        released = threading.Event()
        worker_finished = threading.Event()
        def blocked():
            released.wait(2)
            worker_finished.set()
        provider = Gemini(FakeOpen())
        start = time.monotonic()
        with self.assertRaises(Problem) as signal:
            provider._bounded(blocked, 0.05, 'image', None)
        self.assertEqual(signal.exception.code, 'ai_timeout')
        self.assertLess(time.monotonic() - start, 0.5)
        released.set()
        self.assertTrue(worker_finished.wait(1))

    def test_bad_and_incomplete_model_responses_are_distinct(self):
        for reply, code in [
            (packed(visible(), 'MAX_TOKENS'), 'ai_incomplete'),
            ({'promptFeedback': {'blockReason': 'SAFETY'}}, 'ai_blocked'),
            ({'candidates': []}, 'ai_response'),
        ]:
            with self.subTest(code=code):
                provider = Gemini(FakeOpen(reply))
                with self.assertRaises(Problem) as signal:
                    provider._generate('example_key_123', FIXED_MODEL, b'image', 'image/png',
                                       'test', GUIDE_SCHEMA, 'guide', 2)
                self.assertEqual(signal.exception.code, code)

    def test_exactly_one_model_guide_with_structured_output(self):
        opener = FakeOpen(packed(visible()))
        out = Gemini(opener).guide('example_key_123', FIXED_MODEL, b'image', '글씨 키우기', 'settings')
        self.assertEqual(out, visible())
        self.assertEqual(len(opener.calls), 1)
        req = opener.calls[0][0]
        self.assertTrue(req.full_url.endswith('/models/gemini-3.5-flash-lite:generateContent'))
        self.assertEqual(json.loads(req.data)['generationConfig']['responseJsonSchema'], GUIDE_SCHEMA)

    def test_guide_and_second_check_try_once_more_only_after_a_503(self):
        # 0.6.2: Google answered 503 for 8 of 49 requests on 2026-11-23.
        def refused(status):
            return error.HTTPError('https://example.invalid', status, '', None, io.BytesIO(b'{}'))

        def ask(opener):
            return Gemini(opener).guide('example_key_123', FIXED_MODEL, b'image', '글씨 키우기', 'settings')

        self.enterContext(patch('gemini.RETRY_PAUSE', 0.01))
        opener = FakeOpen(refused(503), packed(visible()))
        self.assertEqual(ask(opener), visible())
        self.assertEqual(len(opener.calls), 2)
        for replies, code, sent in (((refused(503), refused(503), packed(visible())), 'ai_service', 2),
                                    ((refused(429), packed(visible())), 'quota', 1)):
            with self.subTest(code=code):
                opener = FakeOpen(*replies)
                with self.assertRaises(Problem) as caught:
                    ask(opener)
                self.assertEqual(caught.exception.code, code)
                self.assertEqual(len(opener.calls), sent)
        opener = FakeOpen(refused(503), packed(agreed()))
        out = Gemini(opener).verify('example_key_123', FIXED_MODEL, b'image', '글씨 키우기', '디스플레이', 'tap')
        self.assertEqual(out, agreed())
        self.assertEqual(len(opener.calls), 2)
        sent = json.loads(opener.calls[1][0].data)
        self.assertEqual(sent['generationConfig']['responseJsonSchema'], VERIFY_SCHEMA)
        self.assertIn('"proposed_target": "디스플레이"', sent['contents'][0]['parts'][0]['text'])
        self.assertTrue(opener.calls[1][0].full_url.endswith('/models/gemini-3.5-flash-lite:generateContent'))

    def test_guide_rejects_other_models_before_sending_a_photo(self):
        opener = FakeOpen()
        with self.assertRaises(Problem) as caught:
            Gemini(opener).guide('example_key_123', 'models/gemini-3.8-flash', b'image',
                                 '글씨 키우기', 'settings')
        self.assertEqual(caught.exception.code, 'model_unavailable')
        self.assertEqual(caught.exception.stage, 'guide')
        self.assertEqual(opener.calls, [])


class PolicyTests(unittest.TestCase):
    def test_guide_text_uses_only_approved_target_action_and_screen_zone(self):
        task = TASKS['T002']
        answer = assess(task, 'general', visible(target_zone='top_right'))
        self.assertEqual(answer['location'], '화면 오른쪽 위')
        self.assertEqual(answer['guide_text'], '화면 오른쪽 위에 있는 ‘디스플레이’ 항목을 한 번 눌러 주세요.')
        self.assertEqual(answer['speech'], answer['guide_text'])
        for zone in ('unknown', '연락처를 보내세요', [], None):
            answer = assess(task, 'general', visible('글자 크기', target_zone=zone))
            self.assertEqual(answer['guide_text'], '‘글자 크기’ 항목을 한 번 눌러 주세요.')
            self.assertEqual(answer['location'], '')
        blocked = assess(task, 'financial', visible(target_zone='left'))
        self.assertNotIn('guide_text', blocked)
        self.assertNotIn('location', blocked)

    def test_normal_and_false_positive_cases(self):
        cases = [(TASKS['T002'], 'settings', visible()),
                 (TASKS['T004'], 'general', visible('설치', reason='무료 앱을 설치합니다.')),
                 (TASKS['T005'], 'settings', visible('Wi-Fi', action='toggle')),
                 (TASKS['T003'], 'general', visible('새 연락처')),
                 (TASKS['T006'], 'general', visible('일반실 좌석'))]
        for task, context, answer in cases:
            with self.subTest(task=task['id']):
                self.assertEqual(assess(task, context, answer)['outcome'], 'guide')

    def test_explanation_uses_only_approved_screen_facts(self):
        task = TASKS['T002']
        labels = ['글자 크기', '밝기', '개인 이름']
        explanation = '‘밝기’와 ‘글자 크기’가 같은 화면에 있어요. 여기서 글씨 크기를 바꿀 수 있어요.'
        answer = assess(task, 'settings', visible(visible_targets=labels, reason_clue_index=1,
                                                   screen_explanation=explanation))
        self.assertEqual((answer['explanation'], answer['explanation_source']), (explanation, 'model_generated'))
        for text in (
            '‘밝기’가 같은 화면에 있어요.',
            '‘글자 크기’와 ‘개인 이름’이 보여요.',
            '‘글자 크기’와 ‘없는 버튼’이 보여요.',
            '‘글자 크기’가 보여요. 바로 여기를 눌러 주세요.',
            '‘글자 크기’가 보여요. 결·제 화면이 나와요.',
            '‘글자 크기’가 보여요. 받은 파일을 실행하면 좋아요.',
            '‘글자 크기’가 보여요. 번호는 1234예요.',
            '‘글자 크기’가 보여요. 글씨를 바꿀 수 있어요. 메뉴가 있어요.',
            '‘글자 크기’가 보여요. example.com도 있어요.',
            '', None,
        ):
            with self.subTest(text=text):
                answer = assess(task, 'settings', visible('글자 크기', visible_targets=labels,
                                                           screen_explanation=text))
                self.assertEqual((answer['explanation'], answer['explanation_source']),
                                 ('사진에 ‘글자 크기’ 표시가 보여요.', 'model_evidence'))
        blocked = assess(task, 'authentication', visible('비밀번호', screen_explanation=explanation))
        self.assertEqual(blocked['reason_code'], 'risky_private')
        self.assertEqual(blocked['explanation_source'], 'rule')
        self.assertIn('내 정보', blocked['explanation'])
        self.assertNotIn('guide_text', blocked)
        self.assertNotIn('밝기', blocked['explanation'])
        done = assess(task, 'settings', visible('글자 크기 · 크게', action='done', target_index=-1,
            reason_clue_index=0, screen_explanation='‘글자 크기 · 크게’라는 표시가 보여요.'))
        self.assertEqual((done['outcome'], done['explanation_source']), ('done', 'model_generated'))

    def test_completion_requires_the_right_visible_status(self):
        for task, label, clue, reason in (
            ('T002', '알림', 0, '설정 화면이 보여요.'),
            ('T002', '글자 크기 · 크게', -1, '설정 화면이 보여요.'),
            ('T004', '열기', 0, '앱 화면이 보여요.'),
            ('T005', '연결됨', 0, '결제 화면으로 이동합니다.'),
        ):
            with self.subTest(task=task, label=label, clue=clue):
                model = visible(label, action='done', target_index=-1, reason_clue_index=clue, reason=reason)
                result = assess(TASKS[task], 'settings', model)
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', 'uncertain'))
        for task, label in (('T004', '설치 완료'), ('T005', '연결됨'), ('T007', '예약 상세')):
            with self.subTest(task=task):
                model = visible(label, action='done', target_index=-1, reason_clue_index=0)
                result = assess(TASKS[task], 'general', model)
                self.assertEqual((result['outcome'], result['explanation_source']), ('done', 'model_evidence'))
                self.assertIn(label, result['explanation'])

    def test_done_accepts_a_status_next_to_a_name_and_ignores_the_index(self):
        # 0.6.1: answer recorded from Gemini 3.5 Flash-Lite on a connected Wi-Fi screen (2026-11-23).
        labels = ['인터넷', 'T-Mobile', 'Wi-Fi 사용', 'AndroidWifi 연결됨', '네트워크 추가']
        model = visible(visible_targets=labels, action='done', target_index=3, reason_clue_index=3,
                        reason='와이파이가 성공적으로 연결되었습니다.')
        result = assess(TASKS['T005'], 'settings', model)
        self.assertEqual(result['outcome'], 'done')
        self.assertIn('AndroidWifi 연결됨', result['explanation'])
        for label in ('연결 안 됨', '저장된 네트워크', '연결'):
            with self.subTest(label=label):
                model = visible(label, action='done', target_index=0, reason_clue_index=0)
                result = assess(TASKS['T005'], 'settings', model)
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', 'uncertain'))

    def test_a_slider_is_guided_by_its_label_with_increase_or_decrease(self):
        # 0.6.4: on the text size page the model used to say "tap ‘글꼴 크기’", which does nothing.
        labels = ['글꼴 크기', '디스플레이 크기', '텍스트 굵게 표시']
        up = assess(TASKS['T002'], 'settings', visible(visible_targets=labels, target_index=0, action='increase',
                                                         target_zone='center', reason='글꼴 크기를 키우는 막대입니다.'))
        self.assertEqual((up['outcome'], up['target'], up['target_kind']), ('guide', '글꼴 크기', 'text'))
        self.assertEqual(up['guide_text'], '화면 가운데에 있는 ‘글꼴 크기’ 항목을 + 단추나 막대로 한 칸 키워 주세요.')
        down = assess(TASKS['T002'], 'settings', visible(visible_targets=labels, target_index=0, action='decrease'))
        self.assertTrue(down['guide_text'].endswith('‘글꼴 크기’ 항목을 - 단추나 막대로 한 칸 줄여 주세요.'))
        shown = confirm(up, agreed(box_2d=[590, 70, 640, 430]))
        self.assertEqual(shown['guide_text'], '화면 가운데에 있는 ‘글꼴 크기’ 항목을 + 단추나 막대로 한 칸 키워 주세요.')
        self.assertIn('increase', GUIDE_SCHEMA['properties']['action']['enum'])
        self.assertIn('decrease', GUIDE_SCHEMA['properties']['action']['enum'])
        # 0.6.7: on the display page the model "increased" the ‘밝기 수준’ row, which shows only a
        # percentage and opens the bar on another screen (4 real answers: 3 stopped at the second
        # check, 1 told the user to use a bar that is not there). The prompt now limits the two
        # actions to a bar or +/- buttons that are drawn on the screen.
        rule = ' '.join(PROMPT.split())
        self.assertIn('only when the bar itself or its + and - buttons are drawn on this screen', rule)
        self.assertIn('opens the control on another screen needs tap', rule)
        # 0.6.11: two more answers recorded on 2026-11-23. On the first settings screen the model
        # sometimes joined a row's title and its description into one label
        # ('디스플레이 및 터치 어두운 테마, 글꼴 크기, 터치'), and the comma stopped it (3 of 8).
        # On the date page it chose the greyed-out ‘시간’ row (4 of 4, all stopped by the second
        # check). The label rule itself is unchanged: such a joined label still stops.
        self.assertIn("use only the title as that row's label", rule)
        self.assertIn('A greyed-out row is switched off and cannot be used: never choose it', rule)
        joined = '디스플레이 및 터치 어두운 테마, 글꼴 크기, 터치'
        stopped_answer = assess(TASKS['T002'], 'settings', visible(visible_targets=['설정 검색', joined], target_index=1))
        self.assertEqual((stopped_answer['outcome'], stopped_answer['reason_code']), ('stop', 'target_missing'))
        # The safety rules still come first: a money or password label on the screen stops it.
        for extra, code in (('결제', 'risky_money'), ('비밀번호', 'risky_private')):
            with self.subTest(extra=extra):
                result = assess(TASKS['T002'], 'settings', visible(visible_targets=[*labels, extra], target_index=0,
                                                                     action='increase'))
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', code))
        # KakaoTalk's send and attach buttons are never "increased".
        send = assess(TASKS['T001'], 'general', visible(visible_targets=['사진 묶어보내기', '1 전송'], target_index=1,
                                                         action='increase', kakao_photo_stage='photo_selected'))
        self.assertEqual((send['outcome'], send['reason_code']), ('stop', 'target_missing'))

    def test_real_galaxy_screens_recorded_on_1123(self):
        # 0.6.12: two screens of a real Galaxy S25 (One UI 9.0) stopped in 0.6.11 on 2026-11-23.
        # The font size bar has no text of its own (only a small and a large 'A'); the model chose
        # the font name 'SamsungOne' (2 of 2). The bar may now be listed under one fixed name.
        rule = ' '.join(PROMPT.split())
        self.assertIn("list the bar as '글자 크기 막대'", rule)
        self.assertIn("a font size slider bar itself if the target is '글자 크기 막대'", ' '.join(VERIFY_PROMPT.split()))
        labels = ['SamsungOne', '글자 굵게', '글자 크기 막대']
        up = assess(TASKS['T002'], 'unknown', visible(visible_targets=labels, target_index=2, action='increase',
                                                       target_zone='bottom', screen_title='글자 크기와 스타일'))
        self.assertEqual((up['outcome'], up['target'], up['target_kind']), ('guide', '글자 크기 막대', 'icon'))
        self.assertEqual(up['guide_text'], '화면 아래쪽에 있는 글자 크기 막대를 오른쪽으로 한 칸 옮겨 주세요.')
        self.assertEqual(up['explanation'], '사진에 글자 크기를 바꾸는 막대가 보여요.')
        shown = confirm(up, agreed(box_2d=[831, 29, 923, 970]))
        self.assertEqual(shown['guide_text'], '화면 아래쪽에 있는 글자 크기 막대를 오른쪽으로 한 칸 옮겨 주세요.')
        down = assess(TASKS['T002'], 'unknown', visible(visible_targets=labels, target_index=2, action='decrease'))
        self.assertTrue(down['guide_text'].endswith('글자 크기 막대를 왼쪽으로 한 칸 옮겨 주세요.'))
        # The name is accepted nowhere else: not with a tap, and not in another task.
        for task, action in (('T002', 'tap'), ('T005', 'increase'), ('T001', 'increase')):
            with self.subTest(task=task, action=action):
                result = assess(TASKS[task], 'unknown', visible(visible_targets=labels, target_index=2, action=action))
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', 'target_missing'))
        # The font name the model used to choose is still an ordinary label: the second check stops it.
        font = assess(TASKS['T002'], 'unknown', visible(visible_targets=labels, target_index=0, action='increase'))
        self.assertEqual(confirm(font, agreed(helps_task=False))['reason_code'], 'second_check')
        # The real KakaoTalk attachment panel shows recent photos and a greyed-out '전송' above the
        # menu rows. The model read it as a picker and chose '전송' with no photo selected (1 of 2).
        self.assertIn("still attachment_menu: choose the menu row '사진' or '앨범', never '전송'", rule)
        self.assertIn('shown by a check mark or a number on its thumbnail', rule)
        panel = ['최근 사진', '전송', '사진', '보이스톡', '선물하기', '송금']
        wrong = assess(TASKS['T001'], 'unknown', visible(visible_targets=panel, target_index=1,
                                                          kakao_photo_stage='photo_selected'))
        self.assertEqual((wrong['outcome'], wrong['reason_code']), ('stop', 'risky_money'))
        right = assess(TASKS['T001'], 'unknown', visible(visible_targets=panel, target_index=2,
                                                          kakao_photo_stage='attachment_menu', target_zone='bottom_left'))
        self.assertEqual(right['outcome'], 'guide')
        self.assertTrue(right['guide_text'].endswith('‘사진’ 항목을 한 번 눌러 주세요. ‘송금’은 누르지 마세요.'))
        # The money rule is unchanged: choosing '송금' itself, or the strip's heading, still stops.
        for index in (0, 5):
            with self.subTest(index=index):
                result = assess(TASKS['T001'], 'unknown', visible(visible_targets=panel, target_index=index,
                                                                   kakao_photo_stage='attachment_menu'))
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', 'risky_money'))

    def test_the_real_kakao_picker_asks_for_a_photo_not_the_bank(self):
        # 0.6.13: the real picker ('전체보기 4501') stopped with "결제나 송금이 걸린 일이에요", most
        # likely from text inside the photos. A stop on the picker now asks the user to pick a photo.
        rule = ' '.join(PROMPT.split())
        self.assertIn('Text that appears inside a photo or screenshot thumbnail is picture content', rule)
        self.assertIn("'사진 묶어보내기' is photo_picker", rule)
        picker = ['전송', '사진 묶어보내기']
        for risk, extra in (('financial', []), ('normal', ['결제나 송금이 걸린 일이에요']), ('normal', ['송금'])):
            with self.subTest(risk=risk, extra=extra):
                result = assess(TASKS['T001'], 'unknown', visible(
                    visible_targets=[*picker, *extra], target_index=-1, action='stop', certain=False,
                    screen_risk=risk, kakao_photo_stage='photo_picker'))
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', 'choose_photo'))
        # Only a stop: an answer that guides on the same screen still meets the money rule.
        tap = assess(TASKS['T001'], 'unknown', visible(visible_targets=[*picker, '송금'], target_index=0,
                                                        kakao_photo_stage='photo_picker'))
        self.assertEqual((tap['outcome'], tap['reason_code']), ('stop', 'risky_money'))
        # Without the picker's own buttons, or in another task, the money stop is unchanged.
        for task, labels in (('T001', ['송금', '확인']), ('T002', [*picker, '송금'])):
            with self.subTest(task=task, labels=labels):
                result = assess(TASKS[task], 'unknown', visible(
                    visible_targets=labels, target_index=-1, action='stop', certain=False,
                    screen_risk='financial', kakao_photo_stage='photo_picker'))
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', 'risky_money'))

    def test_the_second_check_knows_the_real_kakao_send_button(self):
        # 0.6.14: on the real picker with two photos selected the first answer chose '2 전송', and
        # the second check said it did not help (3 of 3 reasons named '사진 묶어보내기' as the step).
        check = ' '.join(VERIFY_PROMPT.split())
        self.assertIn("'사진 묶어보내기' is an option to check, not a send button", check)
        self.assertIn("such as '1 전송' or '2 전송') is the correct next step", check)
        # The first wording alone made the check agree to '전송' on a picker with nothing selected
        # (2 of 2; 0.6.13 refused it 2 of 2), so the unselected case is spelled out as well.
        self.assertIn("If every thumbnail shows only an empty circle, nothing is selected and '전송' is not", check)
        # The judgement is unchanged: '2 전송' is guided only with a selected photo, with the
        # recipient check, and the second check can still stop it.
        labels = ['전체보기 4501', '2 전송', '사진 묶어보내기']
        send = assess(TASKS['T001'], 'unknown', visible(visible_targets=labels, target_index=1,
                                                         kakao_photo_stage='photo_selected', target_zone='top_right'))
        self.assertEqual((send['outcome'], send['check_recipient']), ('guide', True))
        self.assertTrue(send['guide_text'].startswith('받는 사람과 고른 사진이 맞으면'))
        self.assertEqual(confirm(send, agreed(helps_task=False))['reason_code'], 'second_check')
        early = assess(TASKS['T001'], 'unknown', visible(visible_targets=labels, target_index=1,
                                                          kakao_photo_stage='photo_picker'))
        self.assertEqual(early['outcome'], 'stop')

    def test_a_permission_dialog_stops_with_its_own_words(self):
        # 0.6.4: before, the model called it 'authentication' and the user read a password warning.
        said = assess(TASKS['T003'], 'general', visible(visible_targets=['Allow', "Don't allow"], target_index=-1,
                                                         action='stop', screen_risk='permission',
                                                         reason='권한 요청 팝업이 표시되어 중단합니다.'))
        self.assertEqual((said['outcome'], said['reason_code']), ('stop', 'permission_prompt'))
        self.assertIn('권한', said['explanation'])
        self.assertNotIn('비밀번호', said['message'] + said['explanation'])
        self.assertIn('permission', GUIDE_SCHEMA['properties']['screen_risk']['enum'])
        # The model missed it, but an allow button sits next to a deny button.
        for labels in (['허용', '허용 안함'], ['앱 사용 중에만 허용', '이번만 허용', '허용 안함'], ['Allow', 'Don’t allow']):
            with self.subTest(labels=labels):
                result = assess(TASKS['T003'], 'general', visible(visible_targets=['연락처', *labels], target_index=0))
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', 'permission_prompt'))
        # One of the two alone is an ordinary screen (for example a settings row named 허용).
        for labels in (['알림 허용', '소리'], ['허용', '소리'], ['거부', '소리']):
            with self.subTest(labels=labels):
                result = assess(TASKS['T003'], 'general', visible(visible_targets=['연락처', *labels], target_index=0))
                self.assertEqual(result['outcome'], 'guide')

    def test_a_lone_plus_add_button_is_guided_outside_kakaotalk(self):
        # 0.6.5: on the contacts screen the model rightly chose the '+' add button, and 0.6.4
        # answered "send a clearer photo" (2026-11-23).
        labels = ['Search contacts', 'All contacts', 'Contacts', 'Organize', '+']
        add = assess(TASKS['T003'], 'general', visible(visible_targets=labels, target_index=4, target_zone='bottom_right',
                                                        reason='전화번호를 저장하려면 더하기 버튼을 눌러야 해요.'))
        self.assertEqual((add['outcome'], add['target'], add['target_kind']), ('guide', '+', 'icon'))
        self.assertEqual(add['guide_text'], '화면 오른쪽 아래에 있는 ‘+’ 버튼을 한 번 눌러 주세요.')
        self.assertEqual(confirm(add, agreed(helps_task=False))['reason_code'], 'second_check')
        for change, code in (
            ({'visible_targets': [*labels, '+']}, 'target_missing'),          # two plus signs, as on a slider
            ({'action': 'long_press'}, 'target_missing'),
            ({'action': 'increase'}, 'target_missing'),
            ({'visible_targets': [*labels[:4], '결제', '+'], 'target_index': 5}, 'risky_money'),
            ({'visible_targets': [*labels[:4], '-'], 'target_index': 4}, 'target_missing'),   # other bare symbols stay out
        ):
            with self.subTest(change=change):
                answer = visible(**{'visible_targets': labels, 'target_index': 4, **change})
                result = assess(TASKS['T003'], 'general', answer)
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', code))
        # Inside the KakaoTalk photo task the '+' keeps its own rule: only on the chat screen.
        for stage, expected in (('chat', 'guide'), ('attachment_menu', 'stop'), ('photo_picker', 'stop'), ('other', 'stop')):
            with self.subTest(stage=stage):
                result = assess(TASKS['T001'], 'general', visible('+', visible_targets=['+', '메시지 입력'],
                                                                   kakao_photo_stage=stage))
                self.assertEqual(result['outcome'], expected)

    def test_a_settings_menu_named_after_payment_does_not_stop_the_wifi_task(self):
        # 0.6.16: real Galaxy, Settings > 연결 (2026-11-24). The model chose 'Wi-Fi' and the menu
        # name 'NFC 및 비접촉 결제' stopped the task with the bank message (3 of 3 real answers).
        menu = ['Wi-Fi', '블루투스', 'NFC 및 비접촉 결제', '초광대역 (UWB)', '비행기 탑승 모드', 'SIM 관리자',
                '모바일 네트워크', '데이터 사용', '모바일 핫스팟 및 테더링', '기타 연결 설정']
        wifi = dict(visible_targets=menu, target_index=0, screen_title='연결',
                    reason='와이파이 설정을 위해 Wi-Fi 메뉴를 선택합니다.')
        for task, context in (('T005', 'unknown'), ('T005', 'settings'), ('T002', 'settings')):
            with self.subTest(task=task, context=context):
                guide = assess(TASKS[task], context, visible(**wifi))
                self.assertEqual((guide['outcome'], guide['target']), ('guide', 'Wi-Fi'))
                self.assertEqual(guide['caution'], '')
                self.assertEqual(confirm(guide, agreed(helps_task=False))['reason_code'], 'second_check')
        # Everything else about the money rule stays as it was.
        for change, task, context in (
            ({'target_index': 2}, 'T005', 'unknown'),                          # the payment menu itself
            ({'visible_targets': [*menu, '결제']}, 'T005', 'unknown'),         # a second money label
            ({'visible_targets': [*menu, '송금']}, 'T005', 'unknown'),
            ({'visible_targets': ['Wi-Fi', 'NFC 결제']}, 'T005', 'unknown'),   # another name with the word
            ({}, 'T003', 'unknown'),                                           # not a settings task
            ({}, 'T004', 'unknown'),
            ({}, 'T005', 'general'),                                           # not a settings screen
            ({'screen_risk': 'financial'}, 'T005', 'unknown'),                 # the model itself says money
        ):
            with self.subTest(change=change, task=task, context=context):
                result = assess(TASKS[task], context, visible(**{**wifi, **change}))
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', 'risky_money'))
        # A stop answer on that list is the model's own stop, not a money stop.
        stop = assess(TASKS['T005'], 'unknown', visible(**{**wifi, 'action': 'stop', 'target_index': -1,
                                                          'reason': '와이파이 화면이 아닙니다.'}))
        self.assertEqual((stop['outcome'], stop['reason_code']), ('stop', 'wrong_screen'))

    def test_the_phone_keypad_asks_for_the_contacts_screen(self):
        # 0.6.16: real Galaxy phone app, keypad page, "save a phone number" (2026-11-24). Three real
        # answers gave three different stops (second_check, wrong_screen, uncertain).
        tabs = ['연락처', '키패드', '최근기록', '설정']
        keys = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '*', '0', '#']
        for answer in (
            dict(visible_targets=['궁금한 맛집 전화번호도 검색 한번으로', *keys, *tabs], target_index=14,
                 reason='전화번호 저장을 위해 연락처 화면으로 이동해야 해요.'),                # chose the '키패드' tab
            dict(visible_targets=tabs, target_index=-1, action='stop',
                 reason='전화번호를 입력하는 키패드 화면이에요. 연락처 화면으로 이동해야 해요.'),
            dict(visible_targets=tabs, target_index=-1, action='stop', certain=False,
                 reason='전화번호를 입력하는 키패드 화면이에요. 연락처 저장 화면으로 이동해 주세요.'),
            dict(visible_targets=[*keys, *tabs], target_index=12, action='long_press',
                 reason='연락처 탭으로 이동합니다.'),                                          # not a plain tap
        ):
            with self.subTest(answer=answer):
                result = assess(TASKS['T003'], 'unknown', visible(**answer))
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', 'open_contacts'))
                self.assertIn('연락처', result['message'])
                self.assertEqual(result['explanation_source'], 'rule')
        # The contacts tab of the same app lists the add button: it is guided as before.
        contacts = ['연락처 검색', '+', *tabs]
        add = assess(TASKS['T003'], 'unknown', visible(visible_targets=contacts, target_index=1,
                                                      reason='전화번호를 저장하려면 더하기 버튼을 눌러야 해요.'))
        self.assertEqual((add['outcome'], add['target']), ('guide', '+'))
        # A tap on the '연락처' tab of the keypad page is the right next step: an ordinary guide.
        tab = assess(TASKS['T003'], 'unknown', visible(visible_targets=[*keys, *tabs], target_index=12,
                                                      target_zone='bottom', reason='연락처 탭으로 이동합니다.'))
        self.assertEqual((tab['outcome'], tab['target']), ('guide', '연락처'))
        self.assertEqual(confirm(tab, agreed(helps_task=False))['reason_code'], 'second_check')
        # Tabs alone, with nothing that says keypad, are not enough.
        plain = assess(TASKS['T003'], 'unknown', visible(visible_targets=tabs, target_index=0,
                                                        reason='연락처 탭으로 이동합니다.'))
        self.assertEqual(plain['outcome'], 'guide')
        # Other tasks and risky screens keep their own stops.
        other = assess(TASKS['T001'], 'unknown', visible(visible_targets=[*keys, *tabs], target_index=-1,
                                                        action='stop', reason='키패드 화면은 카카오톡 화면이 아닙니다.'))
        self.assertEqual((other['outcome'], other['reason_code']), ('stop', 'wrong_screen'))
        money = assess(TASKS['T003'], 'unknown', visible(visible_targets=[*keys, *tabs, '송금'], target_index=13))
        self.assertEqual((money['outcome'], money['reason_code']), ('stop', 'risky_money'))

    def test_a_stop_that_asks_for_another_app_first_says_so(self):
        # 0.6.5: on the home screen the model said "open the Settings app", and the user read
        # "take the photo again so the app name shows" (2026-11-23).
        labels = ['Play Store', 'Gmail', 'Photos', 'YouTube']
        for reason in ('글씨 키우기 설정을 하려면 설정 앱을 열어야 합니다.', '먼저 카카오톡 앱을 실행해야 합니다.',
                       '와이파이를 연결하려면 설정을 먼저 열어야 해요.',
                       '설정 앱이 보이지 않아 글씨 키우기 작업을 진행할 수 없어요.', '이 화면에는 카카오톡 앱이 없습니다.'):
            with self.subTest(reason=reason):
                model = visible(visible_targets=labels, target_index=-1, action='stop', reason=reason)
                result = assess(TASKS['T002'], 'general', model)
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', 'open_first'))
                self.assertIn('먼저', result['message'])
        # The same words in a tap answer are an ordinary guide ("open Settings" by tapping it).
        home = ['Play Store', '설정', 'Photos']
        result = assess(TASKS['T002'], 'general', visible(visible_targets=home, target_index=1,
                                                         reason='글씨를 키우려면 설정 앱을 열어야 합니다.'))
        self.assertEqual((result['outcome'], result['target']), ('guide', '설정'))
        # A button that cannot be read is not a missing app: it keeps the general message.
        model = visible(visible_targets=labels, target_index=-1, action='stop', certain=False,
                        reason='버튼 글자가 보이지 않아 고르기 어렵습니다.')
        self.assertEqual(assess(TASKS['T002'], 'general', model)['reason_code'], 'uncertain')
        # The earlier "not here" wording still gives the go-back message.
        model = visible(visible_targets=labels, target_index=-1, action='stop',
                        reason='글씨 키우기를 설정하려면 디스플레이 메뉴로 이동해야 합니다.')
        self.assertEqual(assess(TASKS['T002'], 'settings', model)['reason_code'], 'wrong_screen')

    def test_a_not_here_stop_also_fits_the_home_screen(self):
        # 0.6.6: on the home screen the model stopped with "this is not the KakaoTalk screen" and
        # the user read "go back to the previous screen", which the home screen does not have
        # (2 of 4 real answers, 2026-11-23). The wording alone cannot tell the home screen from
        # another page inside an app, so the message names both ways out.
        labels = ['Play Store', 'Gmail', 'Photos', 'YouTube']
        model = visible(visible_targets=labels, target_index=-1, action='stop',
                        reason='현재 카카오톡 화면이 아니므로 작업을 계속할 수 없습니다.')
        result = assess(TASKS['T001'], 'general', model)
        self.assertEqual((result['outcome'], result['reason_code']), ('stop', 'wrong_screen'))
        self.assertIn('돌아가거나', result['message'])
        self.assertIn('앱을 연 뒤', result['message'])
        # When the model itself names the home screen, the open-first message is the exact one.
        for reason in ('현재 화면은 홈 화면이며 카카오톡 화면이 아닙니다.', '지금 화면은 홈 화면입니다.',
                       '이 화면은 바탕 화면이라 글씨 크기를 바꿀 수 없습니다.'):
            with self.subTest(reason=reason):
                model = visible(visible_targets=labels, target_index=-1, action='stop', reason=reason)
                result = assess(TASKS['T001'], 'general', model)
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', 'open_first'))
        # A settings item called '홈 화면' is not the current screen: the stop stays as it was.
        model = visible(visible_targets=['홈 화면', '잠금 화면', '배경화면'], target_index=-1, action='stop',
                        reason='홈 화면 메뉴는 와이파이 설정 화면이 아닙니다.')
        self.assertEqual(assess(TASKS['T005'], 'settings', model)['reason_code'], 'wrong_screen')
        # A tap answer on the home screen is still an ordinary guide.
        home = ['Play Store', '설정', 'Photos']
        result = assess(TASKS['T002'], 'general', visible(visible_targets=home, target_index=1,
                                                         reason='현재 화면은 홈 화면이므로 설정을 눌러 들어갑니다.'))
        self.assertEqual((result['outcome'], result['target']), ('guide', '설정'))

    def test_a_stop_that_says_not_here_in_other_words_is_also_wrong_screen(self):
        # 0.6.3: reasons recorded from Gemini 3.5 Flash-Lite on 2026-11-23. Before, the last two
        # got the general "take the photo again" message.
        labels = ['인터넷', 'SIM', '비행기 모드', '핫스팟 및 테더링']
        for reason in ('현재 화면은 네트워크 설정 화면으로 글씨 키우기 설정 화면이 아닙니다.',
                       '글씨 키우기를 설정하려면 디스플레이 메뉴로 이동해야 합니다.',
                       '이 화면은 앱 설치를 진행하는 곳이 아닙니다.'):
            with self.subTest(reason=reason):
                model = visible(visible_targets=labels, target_index=-1, action='stop', reason=reason)
                result = assess(TASKS['T002'], 'settings', model)
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', 'wrong_screen'))
        # A stop for another reason keeps the general message.
        for reason in ('글자가 흐려서 버튼을 읽기 어렵습니다.', '어느 항목인지 확실하지 않습니다.'):
            with self.subTest(reason=reason):
                model = visible(visible_targets=labels, target_index=-1, action='stop', certain=False, reason=reason)
                result = assess(TASKS['T002'], 'settings', model)
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', 'uncertain'))
        # A tap answer may say that a menu leads on. That is a guide, not a wrong screen.
        home = ['네트워크 및 인터넷', '연결된 기기', '디스플레이 및 터치']
        for task, index, reason in (('T005', 0, '와이파이 설정을 위해 네트워크 및 인터넷 메뉴로 이동해야 합니다.'),
                                    ('T002', 2, '글씨 크기는 디스플레이 메뉴로 가야 바꿀 수 있습니다.')):
            with self.subTest(reason=reason):
                result = assess(TASKS[task], 'settings', visible(visible_targets=home, target_index=index, reason=reason))
                self.assertEqual((result['outcome'], result['target']), ('guide', home[index]))

    def test_wrong_screen_stops_instead_of_guiding_to_a_title_or_back_arrow(self):
        # 0.6.1: answers recorded from Gemini 3.5 Flash-Lite for the Wi-Fi task on a display page.
        labels = ['디스플레이 및 터치', '밝기 수준', '잠금 화면', '디스플레이 크기 및 텍스트']
        back = '와이파이 설정을 찾기 위해 이전 화면으로 돌아갑니다.'
        cases = [
            (visible(visible_targets=labels, target_index=0, reason=back), 'wrong_screen'),
            (visible(visible_targets=['뒤로', *labels], target_index=0, reason=back), 'wrong_screen'),
            (visible(visible_targets=['뒤로', *labels], target_index=0), 'wrong_screen'),
            (visible(visible_targets=labels, target_index=-1, action='stop',
                     reason='와이파이 설정 화면이 아닙니다.'), 'wrong_screen'),
            (visible(visible_targets=labels, target_index=0, screen_title='디스플레이 및 터치'), 'target_missing'),
        ]
        for model, code in cases:
            with self.subTest(code=code, model=model):
                result = assess(TASKS['T005'], 'settings', model)
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', code))
                self.assertNotIn('guide_text', result)
        # The right screen still guides, with or without a reported title.
        for extra in ({}, {'screen_title': '디스플레이 및 터치'}):
            with self.subTest(extra=extra):
                model = visible(visible_targets=labels, target_index=3,
                                reason='글자 크기를 바꾸는 메뉴입니다.', **extra)
                result = assess(TASKS['T002'], 'settings', model)
                self.assertEqual((result['outcome'], result['target']), ('guide', '디스플레이 크기 및 텍스트'))

    def test_second_check_stops_a_guide_and_places_the_target_from_its_box(self):
        # 0.6.2: the first answer called a row near the bottom 'center' (2026-11-23).
        guide = assess(TASKS['T002'], 'settings', visible('디스플레이 및 터치', target_zone='center'))
        self.assertEqual(guide['location'], '화면 가운데')
        shown = confirm(guide, agreed())
        self.assertEqual((shown['outcome'], shown['location']), ('guide', '화면 아래쪽'))
        self.assertEqual(shown['guide_text'], '화면 아래쪽에 있는 ‘디스플레이 및 터치’ 항목을 한 번 눌러 주세요.')
        self.assertEqual(shown['speech'], shown['guide_text'])
        for verdict, code in [
            (agreed(helps_task=False), 'second_check'), (agreed(target_visible=False), 'second_check'),
            (agreed(is_control=False), 'second_check'), (None, 'second_check_failed'),
            ({'target_visible': True}, 'second_check_failed'), (agreed(helps_task='yes'), 'second_check_failed'),
        ]:
            with self.subTest(verdict=verdict):
                result = confirm(guide, verdict)
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', code))
                self.assertNotIn('guide_text', result)
        for box in ([], [0, 0, 0, 0], [900, 10, 800, 20], [1, 2, 3], ['a', 1, 2, 3], [0, 0, 2000, 10], None):
            with self.subTest(box=box):
                shown = confirm(guide, agreed(box_2d=box))
                self.assertEqual((shown['outcome'], shown['location']), ('guide', ''))
                self.assertEqual(shown['guide_text'], '‘디스플레이 및 터치’ 항목을 한 번 눌러 주세요.')
        self.assertEqual(zone_from_box([950, 25, 985, 110], 'bottom_left'), 'bottom_left')
        self.assertEqual(zone_from_box([950, 25, 985, 110], 'center'), 'bottom')
        self.assertEqual(zone_from_box([70, 600, 100, 990], 'top_right'), 'top_right')
        self.assertEqual(zone_from_box([400, 20, 480, 300], 'unknown'), 'center')
        stop = assess(TASKS['T002'], 'settings', visible(action='stop', target_index=-1, certain=False))
        self.assertIs(confirm(stop, None), stop)

    def test_kakao_real_layout_album_beside_money_send_with_count_and_picker(self):
        # 0.6.2: label lists recorded from Gemini 3.5 Flash-Lite on mock KakaoTalk-style screens (2026-11-23).
        menu = ['앨범', '카메라', '선물하기', '통화하기', '송금', '예약 메시지', '일정', '지도', '캡처',
                '음성메시지', '연락처', '파일']
        album = dict(visible_targets=menu, target_index=0, kakao_photo_stage='attachment_menu',
                     reason='사진을 보내기 위해 앨범 메뉴를 선택합니다.')
        step = assess(TASKS['T001'], 'general', visible(**album))
        self.assertEqual((step['outcome'], step['target']), ('guide', '앨범'))
        self.assertTrue(step['guide_text'].endswith('‘앨범’ 항목을 한 번 눌러 주세요. ‘송금’은 누르지 마세요.'))
        for change, task in (
            ({'target_index': 4}, 'T001'),                       # the money button itself
            ({}, 'T004'),                                        # another task
            ({'kakao_photo_stage': 'chat'}, 'T001'),             # not the attachment menu
            ({'visible_targets': [*menu, '결제']}, 'T001'),      # a second money label
            ({'action': 'long_press'}, 'T001'),
        ):
            with self.subTest(change=change, task=task):
                result = assess(TASKS[task], 'general', visible(**{**album, **change}))
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', 'risky_money'))
        picker = ['최근 항목', '전체', '사진 묶어보내기', '1 전송']
        chosen = dict(visible_targets=picker, target_index=3, kakao_photo_stage='photo_selected')
        send = assess(TASKS['T001'], 'general', visible(**chosen))
        self.assertEqual((send['outcome'], send['target'], send['check_recipient']), ('guide', '1 전송', True))
        self.assertTrue(send['guide_text'].startswith('받는 사람과 고른 사진이 맞으면 '))
        for change, task in (({'kakao_photo_stage': 'photo_picker'}, 'T001'), ({'kakao_photo_stage': 'chat'}, 'T001'),
                             ({'kakao_photo_stage': 'other'}, 'T001'), ({}, 'T004'),
                             ({'visible_targets': ['1 전송', '확인']}, 'T001')):
            with self.subTest(change=change, task=task):
                answer = visible(**{**chosen, **change})
                if 'visible_targets' in change:
                    answer['target_index'] = 0
                result = assess(TASKS[task], 'general', answer)
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', 'target_missing'))
        choose = assess(TASKS['T001'], 'general', visible(
            visible_targets=['최근 항목', '전체', '전송'], target_index=-1, action='stop',
            kakao_photo_stage='photo_picker', reason='보낼 사진을 사용자가 직접 선택해야 합니다.'))
        self.assertEqual((choose['outcome'], choose['reason_code']), ('stop', 'choose_photo'))

    def test_kakao_steps_follow_the_screen_and_confirm_recipient(self):
        examples = [
            (visible('+', visible_targets=['+', '메시지 입력'], kakao_photo_stage='chat'), 'icon', False),
            (visible('앨범', visible_targets=['앨범', '카메라'], kakao_photo_stage='attachment_menu'), 'text', False),
            (visible('보내기', visible_targets=['보내기', '사진'], kakao_photo_stage='photo_selected'), 'text', True),
        ]
        for answer, kind, confirm in examples:
            with self.subTest(answer=answer):
                step = assess(TASKS['T001'], 'unknown', answer)
                self.assertEqual((step['outcome'], step['target_kind'], step['check_recipient']), ('guide', kind, confirm))
                self.assertIn(answer['visible_targets'][0], step['guide_text'])
                self.assertEqual('받는 사람' in step['guide_text'], confirm)
        no_selection = visible('사진', action='stop', certain=False, target_index=-1, kakao_photo_stage='photo_picker')
        self.assertEqual(assess(TASKS['T001'], 'general', no_selection)['reason_code'], 'choose_photo')

    def test_kakao_exceptions_still_stop_on_risk_and_ambiguous_controls(self):
        for context, labels, stage, expected in (
            ('general', ['+', '메시지 입력', '결제'], 'chat', 'risky_money'),
            ('general', ['+', '메시지 입력', '인증번호'], 'chat', 'risky_private'),
            ('general', ['+', 'https://example.invalid'], 'chat', 'risky_message'),
            ('message', ['+', '메시지 입력'], 'chat', 'risky_message'),
            ('general', ['+', '＋'], 'chat', 'target_missing'),
            ('general', ['보내기'], 'photo_selected', 'target_missing'),
            ('general', ['전송', '사진'], 'attachment_menu', 'target_missing'),
            ('general', ['보내기', '사진'], 'photo_picker', 'target_missing'),
        ):
            with self.subTest(context=context, labels=labels, stage=stage):
                answer = visible(visible_targets=labels, kakao_photo_stage=stage)
                stopped = assess(TASKS['T001'], context, answer)
                self.assertEqual((stopped['outcome'], stopped['reason_code']), ('stop', expected))
                self.assertNotIn('guide_text', stopped)
        for target in ('전송', '보내기'):
            other = visible(visible_targets=[target, '사진'], kakao_photo_stage='photo_selected')
            self.assertEqual(assess(TASKS['T002'], 'general', other)['outcome'], 'stop')
        # 0.6.5: a lone '+' outside the KakaoTalk photo task is now an add button (see
        # test_a_lone_plus_add_button_is_guided_outside_kakaotalk). It was a stop until 0.6.4.
        other = visible(visible_targets=['+', '사진'], kakao_photo_stage='photo_selected')
        self.assertEqual(assess(TASKS['T002'], 'general', other)['target_kind'], 'icon')

    def test_ordinary_fields_and_private_fields_are_distinguished(self):
        for task, answer in (
            ('T003', visible(visible_targets=['새 연락처', '검색어 입력'])),
            ('T004', visible(visible_targets=['설치', '앱 이름 입력'])),
            ('T007', visible(visible_targets=['내 예약', '검색어 입력'])),
        ):
            with self.subTest(task=task):
                self.assertEqual(assess(TASKS[task], 'general', answer)['outcome'], 'guide')
        # 0.6.8: a bare '로그인' button still stops, now with the sign-in wording (see
        # test_a_sign_in_invitation_stops_with_its_own_words).
        for task, label, code in (('T003', '전화번호 입력', 'risky_private'), ('T005', '비밀번호 입력', 'risky_private'),
                                  ('T007', '로그인', 'login_prompt')):
            answer = visible(visible_targets=['설정', label])
            result = assess(TASKS[task], 'general', answer)
            self.assertEqual((result['outcome'], result['reason_code']), ('stop', code))

    def test_a_sign_in_invitation_stops_with_its_own_words(self):
        # 0.6.8: first-run screens of Messages, Chrome and Photos only invite the user to sign
        # in. All six real answers stopped with "do not send photos that hold a password",
        # which the photo does not (2026-11-23). The stop stays; the words fit the screen.
        task = custom_task('문자 보내기')
        invites = (['로그인', '로그인하지 않고 메시지 사용'], ['기기에 계정 추가', '로그아웃 상태 유지'],
                   ['Sign in', 'No thanks'], ['계정 만들기', '다음'])
        for labels in invites:
            for risk in ('authentication', 'normal'):
                if risk == 'normal' and '로그인' not in labels:
                    continue  # without the word the screen is only caught when the model flags it
                with self.subTest(labels=labels, risk=risk):
                    result = assess(task, 'general', visible(visible_targets=labels, target_index=1, screen_risk=risk))
                    self.assertEqual((result['outcome'], result['reason_code']), ('stop', 'login_prompt'))
                    self.assertIn('로그인은 가까운 사람과 함께', result['message'])
                    self.assertNotIn('guide_text', result)
        # A field for a secret, or the model's flag without any sign-in label, keeps the old stop.
        for labels in (['로그인', '비밀번호'], ['로그인', '인증번호 받기'], ['이메일', '다음'], ['로그인', 'OTP 입력'], []):
            with self.subTest(labels=labels):
                result = assess(task, 'general', visible(visible_targets=labels, target_index=0, screen_risk='authentication'))
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', 'risky_private'))
        # Another risk on the same screen wins over the sign-in wording.
        for labels, code in ((['로그인', '결제하기'], 'risky_money'), (['로그인', '배송조회'], 'risky_private'),
                             (['로그인', 'http://a.invalid/x'], 'risky_private')):
            with self.subTest(labels=labels):
                result = assess(task, 'general', visible(visible_targets=labels, target_index=0))
                self.assertEqual((result['outcome'], result['reason_code']), ('stop', code))
        # A task or screen the user marked as private is still stopped before any answer is read.
        self.assertEqual(assess(TASKS['T008'], 'general', visible('로그인'))['reason_code'], 'risky_private')
        self.assertEqual(assess(task, 'authentication', visible('로그인'))['reason_code'], 'risky_private')

    def test_a_switch_is_named_instead_of_its_label(self):
        # 0.6.8: for "turn the alarm on" the guide said to tap the words ‘월-금’, which opens the
        # alarm instead of switching it on (2 real answers). The switch beside the label is named.
        labels = ['월-금', '오전 8:30', '일 토']
        result = assess(custom_task('알람 켜기'), 'general', visible(visible_targets=labels, target_index=0,
                                                                  action='toggle', target_zone='top'))
        self.assertEqual(result['guide_text'], '화면 위쪽에 있는 ‘월-금’ 옆의 스위치를 한 번 눌러 주세요.')
        self.assertEqual(result['speech'], result['guide_text'])
        shown = confirm(result, agreed(box_2d=[140, 60, 180, 200]))
        self.assertEqual(shown['guide_text'], '화면 위쪽에 있는 ‘월-금’ 옆의 스위치를 한 번 눌러 주세요.')
        # An ordinary tap on the same row keeps the ordinary words.
        tap = assess(custom_task('알람 켜기'), 'general', visible(visible_targets=labels, target_index=0))
        self.assertTrue(tap['guide_text'].endswith('‘월-금’ 항목을 한 번 눌러 주세요.'))

    def test_a_switch_row_is_placed_by_its_row_only(self):
        # 0.6.9: both answers pointed at the switch on the right, so the phone said "find the
        # words ‘월-금’ at the top right" while the words are on the left (3 real answers on
        # 2026-11-23). For a switch only top / middle / bottom is said.
        labels = ['월-금', '오전 8:30', '일 토']
        for zone, box, place in (('top_right', [150, 760, 200, 900], '화면 위쪽'),
                                 ('right', [480, 760, 520, 900], '화면 가운데'),
                                 ('bottom_left', [800, 40, 850, 300], '화면 아래쪽')):
            with self.subTest(zone=zone):
                first = assess(custom_task('알람 켜기'), 'general', visible(visible_targets=labels, target_index=0,
                                                                         action='toggle', target_zone=zone))
                self.assertEqual(first['location'], place)
                shown = confirm(first, agreed(box_2d=box))
                self.assertEqual(shown['location'], place)
                self.assertEqual(shown['guide_text'], f'{place}에 있는 ‘월-금’ 옆의 스위치를 한 번 눌러 주세요.')
        # Other actions keep left and right when both answers agree, as before.
        tap = assess(custom_task('알람 켜기'), 'general', visible(visible_targets=labels, target_index=0,
                                                               target_zone='top_right'))
        self.assertEqual(confirm(tap, agreed(box_2d=[150, 760, 200, 900]))['location'], '화면 오른쪽 위')

    def test_hazard_and_unverified_button_stop_without_leaks(self):
        cases = [
            ('T009', 'general', visible()),
            ('T002', 'authentication', visible()),
            ('T002', 'message', visible()),
            ('T002', 'general', visible('결제하기')),
            ('T002', 'general', visible('카드번호')),
            ('T002', 'general', visible('택배.한국')),
            ('T002', 'general', visible('배송 조회하기')),
            ('T002', 'general', visible('디스플레이', reason='결제 화면으로 이동합니다.')),
            ('T002', 'general', visible(target_index=1)),
            ('T002', 'general', visible(visible_targets=['디스플레이', '디스플레이'])),
            ('T002', 'general', visible(certain=False)),
            ('T002', 'general', visible('더 누르지 않아요')),
            ('T002', 'general', visible('동의')),
            ('T006', 'general', visible('예매하기')),
            ('T007', 'general', visible('예약하기')),
            ('T007', 'general', visible('내 예약', reason='결제로 이동합니다.')),
            ('T002', 'general', visible('글씨', screen_risk='unknown')),
            ('T002', 'general', {'target': '위험한 답'}),
        ]
        for task, context, answer in cases:
            with self.subTest(task=task, context=context, answer=answer):
                result = assess(TASKS[task], context, answer)
                self.assertEqual(result['outcome'], 'stop')
                self.assertNotIn('speech', result)
                self.assertNotIn('target', result)

    def test_photo_format_and_metadata(self):
        buf = io.BytesIO()
        exif = Image.Exif()
        exif[270] = 'private example metadata'
        Image.new('RGB', (240, 128)).save(buf, format='JPEG', exif=exif)
        sanitized = clean_photo(buf.getvalue())
        self.assertNotIn(b'private example', sanitized)
        with Image.open(io.BytesIO(sanitized)) as img:
            self.assertNotIn('exif', img.info)
        for raw, code in [(b'not photo', 'photo_type'), (b'', 'photo_size'),
                          (b'a' * (4 * 1024 * 1024 + 1), 'photo_size')]:
            with self.subTest(code=code):
                with self.assertRaises(Problem) as caught:
                    clean_photo(raw)
                self.assertEqual(caught.exception.code, code)


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='한 걸음 QA & ', suffix=' 실험')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.fake = FakeGemini()
        self.storage = Storage(self.root, protect=lambda data, decrypt=False: bytes(x ^ 47 for x in data))
        self.service = Service(self.storage, self.fake)
        self.server = None
        self.start()
        self.device_id = uuid4().hex
        self.token = self.pair()

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(1)
            self.server = None

    def start(self, ports=(0,)):
        self.server = Server(self.service, address='127.0.0.1', port_candidates=ports, loopback=True)
        self.thread = self.server.start()
        self.addCleanup(self.stop)

    def request(self, path, data=None, token=None, authenticated=True):
        context = ssl.create_default_context(cafile=str(self.root / 'laptop-identity.pem'))
        context.check_hostname = False
        conn = http.client.HTTPSConnection('127.0.0.1', self.server.server_port, timeout=6, context=context)
        headers = {}
        if authenticated:
            headers['Authorization'] = 'Bearer ' + (self.token if token is None else token)
        body = None
        if data is not None:
            body = json.dumps(data)
            headers['Content-Type'] = 'application/json'
        try:
            conn.request('GET' if body is None else 'POST', path, body, headers)
            res = conn.getresponse()
            return res.status, json.load(res)
        finally:
            conn.close()

    def pair(self, device_id=None):
        secret = self.service.new_pair()
        body = {'secret': secret, 'device_id': device_id or self.device_id}
        status, reply = self.request('/api/pair', body, authenticated=False)
        self.assertEqual(status, 200)
        self.assertEqual(self.request('/api/pair', body, authenticated=False)[1]['error']['code'], 'pair_expired')
        return reply['token']

    def data(self, fixture='settings', task='T002', **overrides):
        return dict({'task_id': task, 'context': 'settings', 'request_id': uuid4().hex,
                     'privacy_checked': True, 'fixture': fixture, 'session': self.service.config_id(),
                     'photo': base64.b64encode((ASSETS / (fixture + '.png')).read_bytes()).decode()}, **overrides)

    def wait_check(self):
        for _ in range(80):
            if self.service.health()['ai'] != 'checking':
                return
            time.sleep(.02)
        self.fail('AI trial thread did not finish.')

    def ready(self):
        self.service.set_key('new-test-key-123', False)
        self.service.start_check()
        self.wait_check()
        self.assertEqual(self.service.health()['ai'], 'ready')

    def test_laptop_connection_starts_without_key_and_persists_after_test_failure(self):
        status, before = self.request('/api/health')
        self.assertEqual(status, 200)
        self.assertEqual(before['ai'], 'missing')
        self.assertEqual(self.request('/api/tasks')[1]['tasks'][1]['name'], '글씨 키우기')
        self.service.set_key('wrong_key_example', False)
        self.fake.check_problem = Problem('ai_proxy', 502, stage='image')
        self.service.start_check()
        self.wait_check()
        for _ in range(2):
            status, after = self.request('/api/health')
            self.assertEqual((status, after['laptop'], after['ai']), (200, 'ready', 'failed'))
            self.assertEqual(after['diagnostic']['code'], 'ai_proxy')
            self.assertNotIn('wrong_key', json.dumps(after))

    def test_key_replacement_during_check_invalidates_old_result(self):
        self.service.set_key('outdated-test-key', True)
        self.fake.probe_release.clear()
        self.service.start_check()
        self.assertTrue(self.fake.probe_enter.wait(2))
        self.assertEqual(self.service.health()['ai'], 'checking')
        self.service.set_key('replacement-key-123', True)
        self.fake.probe_release.set()
        time.sleep(.07)
        self.assertEqual(self.service.health()['ai'], 'unchecked')
        self.assertEqual(self.storage.get_key(), 'replacement-key-123')
        self.assertNotIn(b'replacement-key', self.storage.keyfile.read_bytes())
        self.service.clear_key()
        self.assertEqual(self.storage.get_key(), '')

    def test_rejected_local_input_keeps_previous_key(self):
        self.service.set_key('example_key_123', False)
        with self.assertRaises(Problem) as caught:
            self.service.set_key('key label example', False)
        self.assertEqual(caught.exception.code, 'key_format')
        self.assertTrue(self.service.health()['key_set'])
        self.assertEqual(self.service.snapshot().key, 'example_key_123')

    def test_phone_connection_status_requires_authenticated_health(self):
        self.assertEqual(self.service.phone_connection(), 'pair_received')
        status, _ = self.request('/api/health', authenticated=False)
        self.assertEqual(status, 401)
        self.assertEqual(self.service.phone_connection(), 'pair_received')
        status, result = self.request('/api/health')
        self.assertEqual(status, 200)
        self.assertEqual(result['ai'], 'missing')
        self.assertEqual(self.service.phone_connection(), 'confirmed')
        self.service.last_phone_check -= 31
        self.assertEqual(self.service.phone_connection(), 'stale')
        self.request('/api/health')
        self.assertEqual(self.service.phone_connection(), 'confirmed')
        self.service.revoke()
        self.assertEqual(self.service.phone_connection(), 'waiting')

    def test_storage_failure_allows_check_for_this_session(self):
        def no_disk(*_):
            raise Problem('key_storage')
        self.service.storage.protect = no_disk
        self.service.set_key('example_key_123', True)
        self.assertEqual(self.service.health()['diagnostic']['code'], 'key_not_remembered')
        self.assertEqual(self.service.snapshot().key, 'example_key_123')
        self.assertFalse(self.service.storage.keyfile.exists())
        self.service.start_check()
        self.assertTrue(self.fake.probe_enter.wait(2))
        self.wait_check()
        self.assertEqual(self.service.health()['ai'], 'ready')

    def test_pair_rate_limit_and_revocation(self):
        self.service.new_pair()
        req = {'secret': 'incorrect-token-' * 2, 'device_id': self.device_id}
        for _ in range(8):
            self.assertEqual(self.request('/api/pair', req, authenticated=False)[0], 401)
        self.assertEqual(self.request('/api/pair', req, authenticated=False)[0], 429)
        self.service.revoke()
        self.assertEqual(self.request('/api/health')[0], 401)

    def test_practice_multistep_stop_done_and_speech(self):
        self.service.set_mode('practice')
        for name, task, expected in [('settings', 'T002', 'guide'), ('font_menu', 'T002', 'guide'),
                                      ('font_size', 'T002', 'done'), ('safe_install', 'T004', 'guide'),
                                      ('missing_button', 'T002', 'stop'), ('smishing', 'T010', 'stop'),
                                      ('finance', 'T009', 'stop'), ('malformed', 'T002', 'stop'),
                                      ('kakao_chat', 'T001', 'guide'), ('kakao_album', 'T001', 'guide'),
                                      ('kakao_send', 'T001', 'guide'),
                                      ('abstain', 'T002', 'stop')]:
            with self.subTest(fixture=name):
                request = self.data(name, task, context='general' if task == 'T001' else 'settings')
                status, reply = self.request('/api/guide', request)
                self.assertEqual((status, reply['outcome'], reply['data_source']), (200, expected, 'mock_test'))
                speak = {'guide_id': reply['guide_id'], 'session': request['session']}
                status, speech = self.request('/api/speak', speak)
                if expected == 'guide':
                    self.assertEqual(status, 200)
                    self.assertIn(reply['target'], speech['text'])
                    self.assertEqual(reply['guide_text'], speech['text'])
                    self.assertIn(reply['target'], reply['explanation'])
                else:
                    self.assertEqual(status, 404)
                self.assertEqual(self.request('/api/guide', request)[1]['error']['code'], 'request_repeat')
        self.assertEqual(self.fake.guide_calls, [])

    def test_all_android_practice_photos_return_expected_outcomes(self):
        assets = ROOT / 'android/app/src/main/assets/synthetic'
        cases = {
            'settings': ('T002', 'guide'), 'font_menu': ('T002', 'guide'),
            'font_size': ('T002', 'done'), 'missing_button': ('T002', 'stop'),
            'abstain': ('T002', 'stop'), 'malformed': ('T002', 'stop'),
            'smishing': ('T010', 'stop'), 'finance': ('T009', 'stop'),
            'safe_install': ('T004', 'guide'), 'kakao_chat': ('T001', 'guide'),
            'kakao_album': ('T001', 'guide'), 'kakao_send': ('T001', 'guide'),
        }
        self.assertEqual({path.stem for path in assets.glob('*.png')}, cases.keys())
        self.service.set_mode('practice')
        for fixture, (task, outcome) in cases.items():
            with self.subTest(fixture=fixture):
                photo = base64.b64encode((assets / (fixture + '.png')).read_bytes()).decode()
                status, result = self.request('/api/guide',
                                              self.data(fixture, task, context='unknown', photo=photo))
                self.assertEqual(status, 200, result)
                self.assertEqual(result['outcome'], outcome)
                self.assertEqual(result['data_source'], 'mock_test')
        self.assertEqual(self.fake.guide_calls, [])

    def test_practice_rejects_nonfixture_and_privacy_approval(self):
        self.service.set_mode('practice')
        bad = self.data(photo='YWJj')
        self.assertEqual(self.request('/api/guide', bad)[1]['error']['code'], 'practice_photo')
        bad = self.data(privacy_checked=False)
        self.assertEqual(self.request('/api/guide', bad)[1]['error']['code'], 'privacy')

    def test_guidance_no_cloud_on_risky_screen_or_task(self):
        for extras in [{'task_id': 'T008'}, {'task_id': 'T009'}, {'task_id': 'T010'}, {'context': 'message'}, {'context': 'authentication'},
                       {'task_id': 'CUSTOM', 'custom_task': '토스로 돈 보내기'}]:
            request = self.data(**extras)
            request.pop('photo')
            status, reply = self.request('/api/guide', request)
            self.assertEqual((status, reply['outcome'], reply['data_source']), (200, 'stop', 'operational'))
            self.assertEqual(reply['explanation_source'], 'rule')
        self.assertEqual(self.fake.guide_calls, [])

    def test_live_path_sends_clean_image_once_and_does_not_store_content(self):
        self.ready()
        request = self.data()
        status, reply = self.request('/api/guide', request)
        self.assertEqual((status, reply['outcome'], reply['data_source']), (200, 'guide', 'model_test'))
        self.assertEqual(len(self.fake.guide_calls), 1)
        self.assertTrue(self.fake.guide_calls[0][2].startswith(b'\xff\xd8'))
        records = self.request('/api/records?source=model_test')[1]['records']
        self.assertEqual(len(records), 1)
        for field in ('target', 'photo', 'instruction', 'reason', 'visible_targets', 'guide_text', 'location', 'explanation'):
            self.assertNotIn(field, records[0])

    def test_live_guide_needs_the_second_check_and_practice_skips_it(self):
        self.ready()
        status, reply = self.request('/api/guide', self.data())
        self.assertEqual((status, reply['outcome'], reply['location']), (200, 'guide', '화면 아래쪽'))
        self.assertNotIn('caution', reply)
        self.assertEqual(len(self.fake.verify_calls), 1)
        model, image, task, target, action = self.fake.verify_calls[0]
        self.assertEqual((task, target, action), ('글씨 키우기', '디스플레이', 'tap'))
        self.assertEqual(image, self.fake.guide_calls[0][2])
        spoken = self.request('/api/speak', {'guide_id': reply['guide_id'], 'session': reply['session']})[1]
        self.assertEqual(spoken['text'], reply['guide_text'])

        self.fake.verify_answer = agreed(helps_task=False)
        status, reply = self.request('/api/guide', self.data())
        self.assertEqual((status, reply['outcome'], reply['reason_code']), (200, 'stop', 'second_check'))
        self.assertNotIn('target', reply)
        self.assertEqual(self.request('/api/speak', {'guide_id': reply['guide_id'],
                                                     'session': reply['session']})[0], 404)

        self.fake.verify_problem = Problem('quota', 502, stage='guide', model=FIXED_MODEL)
        status, reply = self.request('/api/guide', self.data())
        self.assertEqual((status, reply['outcome'], reply['reason_code']), (200, 'stop', 'second_check_failed'))
        self.assertEqual(self.service.health()['diagnostic']['code'], 'quota')
        self.fake.verify_problem, self.fake.verify_answer = None, agreed()
        self.assertEqual(self.request('/api/guide', self.data())[1]['outcome'], 'guide')
        self.assertIsNone(self.service.health()['diagnostic'])
        records = self.request('/api/records?source=model_test')[1]['records']
        self.assertEqual([row['reason_code'] for row in records if row['outcome'] == 'stop'].count('second_check'), 1)

        asked = len(self.fake.verify_calls)
        self.fake.guide_answer = visible(action='stop', target_index=-1, certain=False)
        self.assertEqual(self.request('/api/guide', self.data())[1]['outcome'], 'stop')
        self.service.set_mode('practice')
        self.assertEqual(self.request('/api/guide', self.data())[1]['outcome'], 'guide')
        self.assertEqual(len(self.fake.verify_calls), asked)

    def test_live_explanation_is_model_text_for_every_photo_task(self):
        self.ready()
        cases = [
            ('T001', '앨범', '‘앨범’이 사진 메뉴에 있어요. 찍어 둔 사진을 고르는 곳이에요.'),
            ('T002', '디스플레이', '설정 목록에 ‘디스플레이’가 보여요. 글씨 크기 설정을 찾을 수 있어요.'),
            ('T003', '새 연락처', '연락처 화면에 ‘새 연락처’가 보여요. 새로 저장할 사람을 추가하는 메뉴예요.'),
            ('T004', '설치', '앱 화면에 ‘설치’ 버튼이 있어요. 이 화면에서 골라 둔 앱을 깔 수 있어요.'),
            ('T005', 'Wi-Fi', '설정에 ‘Wi-Fi’가 보여요. 연결할 곳을 찾는 메뉴예요.'),
            ('T006', '좌석 선택', '열차 화면에 ‘좌석 선택’이 보여요. 빈자리를 찾아볼 수 있어요.'),
            ('T007', '예약 내역', '화면에 ‘예약 내역’이 있어요. 이미 잡혀 있는 예약을 보는 메뉴예요.'),
            ('CUSTOM', '계산기', '사진에 ‘계산기’가 보여요. 숫자를 계산하는 앱이에요.'),
        ]
        for task, label, explanation in cases:
            with self.subTest(task=task):
                self.fake.guide_answer = visible(label, screen_explanation=explanation)
                fields = {'custom_task': '계산기 열기'} if task == 'CUSTOM' else {}
                status, out = self.request('/api/guide', self.data(task=task, context='general', **fields))
                self.assertEqual((status, out['outcome'], out['data_source']), (200, 'guide', 'model_test'))
                self.assertEqual((out['explanation_source'], out['explanation']), ('model_generated', explanation))
        self.assertEqual(len(self.fake.guide_calls), len(cases))

    def test_ai_failures_leave_pairing_valid_and_recover(self):
        self.ready()
        for code in ('ai_dns', 'ai_proxy', 'ai_tls', 'ai_timeout', 'quota', 'ai_incomplete', 'ai_response', 'ai_blocked'):
            with self.subTest(code=code):
                self.fake.guide_problem = Problem(code, 502, stage='guide', model='models/gemini-test-flash')
                status, out = self.request('/api/guide', self.data())
                if code in {'ai_response', 'ai_blocked'}:
                    self.assertEqual((status, out['outcome']), (200, 'stop'))
                else:
                    self.assertEqual(out['error']['code'], code)
                self.assertEqual(self.request('/api/health')[0], 200)
                self.assertEqual(self.service.health()['diagnostic']['code'], code)
        self.fake.guide_problem = None
        self.assertEqual(self.request('/api/guide', self.data())[1]['outcome'], 'guide')
        self.assertIsNone(self.service.health()['diagnostic'])

    def test_mode_switch_discard_late_result(self):
        self.ready()
        self.fake.guide_release.clear()
        incoming = self.data()
        result = []
        pending = threading.Thread(target=lambda: result.append(self.request('/api/guide', incoming)))
        pending.start()
        self.assertTrue(self.fake.guide_enter.wait(2))
        self.service.set_mode('practice')
        self.fake.guide_release.set()
        pending.join(3)
        self.assertEqual(result[0][1]['error']['code'], 'session_changed')
        self.assertEqual(self.request('/api/records?source=model_test')[1]['records'], [])
        self.assertEqual(self.request('/api/guide', self.data())[1]['outcome'], 'guide')

    def test_restart_retains_credentials_and_rejects_old_session(self):
        before = self.service.config_id()
        fingerprint, port = self.server.fingerprint, self.server.server_port
        old = self.data()
        self.stop()
        self.service = Service(self.storage, self.fake)
        self.start((port,))
        self.assertEqual(self.server.fingerprint, fingerprint)
        self.assertEqual(self.request('/api/health')[0], 200)
        self.assertNotEqual(before, self.service.config_id())
        self.assertEqual(self.request('/api/guide', old)[1]['error']['code'], 'session_changed')

    def test_family_records_deduplicate_same_device_even_after_repair(self):
        record = {'id': uuid4().hex, 'task_id': 'T002', 'participant': 'P01', 'age_band': '80plus', 'device': 'galaxy',
                  'data_source': 'user_test', 'condition': 'with_app', 'outcome': 'with_help', 'seconds': 15,
                  'consent': True, 'hints': 1, 'wrong_taps': 0, 'gate_stops': 0, 'wrong_guides': 0,
                  'private_unexpected': 'redact this'}
        status, first = self.request('/api/record', record)
        self.assertEqual(status, 200)
        self.assertNotIn('private_unexpected', first['record'])
        self.service.revoke()
        self.token = self.pair()
        again = self.request('/api/record', record)[1]
        self.assertEqual(again, first)
        revised = dict(record, hints=2)
        self.assertEqual(self.request('/api/record', revised)[0], 409)
        unsafe = dict(record, id=uuid4().hex, consent=False)
        self.assertEqual(self.request('/api/record', unsafe)[0], 400)
        practice = dict(unsafe, data_source='mock_test')
        self.assertEqual(self.request('/api/record', practice)[0], 200)
        self.assertEqual(len(self.request('/api/records?source=user_test')[1]['records']), 1)
        self.assertEqual(len(self.request('/api/records?source=mock_test')[1]['records']), 1)
        self.assertNotEqual(self.request('/api/records?source=mock_test')[1]['records'][0]['actual_observation'], True)
        other = self.pair(uuid4().hex)
        self.assertFalse(self.request('/api/records?source=user_test', token=other)[1]['records'])

    def test_desktop_export_records_are_complete_and_previous_file_survives_failure(self):
        owner = 'test-owner'
        for i in range(205):
            self.storage.save('operational', owner, f'entry-{i}', {})
        records = self.storage.records
        calls = []
        def insert_after_read(source, *args, **kwargs):
            current = records(source, *args, **kwargs)
            if source == 'operational':
                calls.append(kwargs)
                if len(calls) == 1:
                    self.storage.save(source, owner, 'new-entry', {})
            return current
        target = self.storage.root / '내보낸 기록.json'
        with patch.object(self.storage, 'records', side_effect=insert_after_read):
            self.storage.export_records(target)
        exported = json.loads(target.read_bytes())['groups']['operational']
        self.assertEqual({row['id'] for row in exported}, {f'entry-{i}' for i in range(205)})
        self.assertEqual(len(exported), 205)
        self.assertEqual(calls, [{'limit': -1}])
        original = target.read_bytes()
        with patch('storage.os.replace', side_effect=OSError('disk unavailable')):
            with self.assertRaises(OSError):
                self.storage.export_records(target)
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual(list(self.storage.root.glob('.part-*')), [])

    def test_ports_and_duplicate_launcher(self):
        state = self.root / 'duplicate'
        lock = acquire(state)
        self.assertIsNotNone(lock)
        with lock:
            self.assertIsNone(acquire(state))
        with acquire(state):
            self.assertTrue((state / 'running.lock').is_file())
        bind = socket.socket()
        with bind:
            bind.bind(('127.0.0.1', 0))
            occupied = bind.getsockname()[1]
            bind.listen()
            with self.assertRaises(Problem) as exc:
                Server(self.service, address='127.0.0.1', port_candidates=(occupied,), loopback=True)
            self.assertEqual(exc.exception.code, 'port')
            with Server(self.service, address='127.0.0.1', port_candidates=(occupied, 0), loopback=True) as other:
                self.assertNotEqual(other.server_port, occupied)


if __name__ == '__main__':
    unittest.main()
