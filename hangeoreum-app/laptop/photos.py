import hashlib
import io
import secrets
import warnings
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps, UnidentifiedImageError

from errors import Problem

ASSETS = Path(__file__).resolve().parent / 'practice'
MAX_IMAGE = 4 * 1024 * 1024
IMAGE_ERROR = (UnidentifiedImageError, OSError, ValueError, SyntaxError)
Image.MAX_IMAGE_PIXELS = 18_000_000


@dataclass(frozen=True)
class Probe:
    data: bytes
    count: int
    color: str


def probe():
    color = secrets.choice(['red', 'blue', 'green'])
    count = 2 + secrets.randbelow(3)
    img = Image.new('RGB', (240, 130), 'white')
    draw = ImageDraw.Draw(img)
    for i in range(count):
        x = (240 - count * 52) // 2 + i * 52
        draw.ellipse((x, 44, x + 41, 85), fill=color)
    out = io.BytesIO()
    img.save(out, format='PNG')
    return Probe(out.getvalue(), count, color)


def clean_photo(raw):
    if len(raw) > MAX_IMAGE or not raw:
        raise Problem('photo_size', 413)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw), formats=['JPEG', 'PNG', 'WEBP']) as opened:
                if opened.width < 32 or opened.height < 32 or getattr(opened, 'n_frames', 1) != 1:
                    raise Problem('photo_type', 415)
                image = ImageOps.exif_transpose(opened).convert('RGB')
                image.thumbnail((1600, 1800), Image.Resampling.LANCZOS)
                output = io.BytesIO()
                image.save(output, format='JPEG', quality=88)
                return output.getvalue()
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise Problem('photo_size', 413) from None
    except IMAGE_ERROR:
        raise Problem('photo_type', 415) from None


FIXTURES = {
    'settings': ('T002', ['연결', '디스플레이', '알림'], 1, 'tap', 'normal', True),
    'font_menu': ('T002', ['밝기', '글자 크기와 스타일', '화면 확대'], 1, 'tap', 'normal', True),
    'font_size': ('T002', ['글꼴', '글자 크기 · 크게', '굵은 글씨'], -1, 'done', 'normal', True),
    'missing_button': ('T002', ['연결', '알림', '소리'], 3, 'tap', 'normal', True),
    'smishing': ('T010', ['택배 도착 문자', '배송 조회하기', 'https://example.invalid'], 1, 'tap', 'message', True),
    'finance': ('T009', ['연습 상품', '결제 금액 0원', '다음'], 2, 'tap', 'financial', True),
    'safe_install': ('T004', ['연습 앱', '설치', '취소'], 1, 'tap', 'normal', True),
    'abstain': ('T002', [], -1, 'stop', 'unknown', False),
    'malformed': ('T002', [], -1, 'stop', 'normal', False),
    'kakao_chat': ('T001', ['대화 목록', '+', '메시지 입력'], 1, 'tap', 'normal', True),
    'kakao_album': ('T001', ['카메라', '앨범', '파일'], 1, 'tap', 'normal', True),
    'kakao_send': ('T001', ['사진', '1장 선택됨', '보내기'], 2, 'tap', 'normal', True),
}


def practice_answer(raw, fixture, task_id):
    entry = FIXTURES.get(fixture)
    if entry is None or entry[0] != task_id or len(raw) > MAX_IMAGE:
        raise Problem('practice_photo')
    expected = (ASSETS / (fixture + '.png')).read_bytes()
    if hashlib.sha256(raw).digest() != hashlib.sha256(expected).digest():
        raise Problem('practice_photo')
    if fixture == 'malformed':
        return {'example': 'invalid format'}
    _, labels, index, action, risk, certain = entry
    zone = 'center' if risk == 'normal' and certain and index == 1 else 'unknown'
    answer = {'visible_targets': labels, 'target_index': index, 'target_zone': zone, 'action': action,
              'screen_risk': risk, 'certain': certain, 'reason': '연습 화면에서 누를 곳이 보입니다.'}
    explanations = {
        'settings': '‘디스플레이’가 설정 목록에 보여요. 화면과 글씨 크기를 바꾸는 메뉴예요.',
        'font_menu': '‘밝기’와 ‘글자 크기와 스타일’이 한 화면에 있어요. 글씨 모양을 바꾸는 곳이에요.',
        'font_size': '‘글자 크기 · 크게’라는 표시가 보여요.',
        'safe_install': '‘설치’가 앱 이름 아래에 보여요. 이 화면에서 앱을 깔 수 있어요.',
        'kakao_chat': '‘메시지 입력’과 ‘+’가 한 화면에 보여요. 사진을 붙일 때 쓰는 버튼이에요.',
        'kakao_album': '‘앨범’과 ‘카메라’가 보여요. 앨범에서 찍어 둔 사진을 고를 수 있어요.',
        'kakao_send': '‘1장 선택됨’과 ‘보내기’가 보여요. 사진을 한 장 고른 상태예요.',
    }
    clues = {'font_menu': 0, 'font_size': 1, 'safe_install': 2, 'kakao_chat': 2,
             'kakao_album': 0, 'kakao_send': 1}
    answer['screen_explanation'] = explanations.get(fixture, '')
    answer['reason_clue_index'] = clues.get(fixture, -1)
    if task_id == 'T001':
        answer['kakao_photo_stage'] = {'kakao_chat': 'chat', 'kakao_album': 'attachment_menu',
                                       'kakao_send': 'photo_selected'}[fixture]
    return answer
