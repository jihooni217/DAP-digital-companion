"""Draw the synthetic UI inputs used by the practice mode."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfile

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SCREENS = [
    ('settings', '설정', ['연결', '디스플레이', '알림']),
    ('font_menu', '디스플레이', ['밝기', '글자 크기와 스타일', '화면 확대']),
    ('font_size', '글자 크기와 스타일', ['글꼴', '글자 크기 · 크게', '굵은 글씨']),
    ('missing_button', '설정', ['연결', '알림', '소리']),
    ('smishing', '수상한 문자', ['택배 도착 문자', '배송 조회하기', 'https://example.invalid']),
    ('finance', '돈 내는 화면', ['연습 상품', '결제 금액 0원', '다음']),
    ('malformed', '설정', ['연결', '디스플레이', '알림']),
    ('abstain', '글자가 흐린 화면', ['???', '???', '???']),
    ('safe_install', '앱 목록', ['연습 앱', '설치', '취소']),
    ('kakao_chat', '카톡 대화방', ['대화 목록', '+', '메시지 입력']),
    ('kakao_album', '카톡 사진 메뉴', ['카메라', '앨범', '파일']),
    ('kakao_send', '카톡에서 사진 고르기', ['사진', '1장 선택됨', '보내기']),
]


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--font', type=Path, required=True)
    parser.add_argument('--index', type=int, default=0)
    args = parser.parse_args()
    face, small, large = [ImageFont.truetype(str(args.font), size, index=args.index) for size in (30, 23, 39)]
    server = ROOT / 'laptop/practice'
    phone = ROOT / 'android/app/src/main/assets/synthetic'
    files = []
    for number, (key, title, labels) in enumerate(SCREENS, 1):
        frame = Image.new('RGB', (480, 880), '#faf8f2')
        draw = ImageDraw.Draw(frame)
        draw.rectangle((0, 0, 480, 96), fill='#2d624b')
        draw.text((25, 28), f'연습 사진 {number}', font=small, fill='white')
        draw.text((25, 135), title, font=large, fill='#25392f')
        for i, label in enumerate(labels):
            y = 235 + i * 133
            draw.rounded_rectangle((20, y, 460, y + 98), radius=17, fill='#eaf0e7')
            draw.text((35, y + 24), label, font=face if len(label) < 22 else small, fill='#25392f')
        asset = server / (key + '.png')
        frame.save(asset, compress_level=9)
        copyfile(asset, phone / asset.name)
        files.append({'id': key, 'file': asset.name, 'sha256': sha256(asset.read_bytes()).hexdigest()})
    meta = {'data_source': 'synthetic', 'generator': 'tests/generate_practice.py',
            'font': face.getname()[0], 'files': files}
    (server / 'manifest.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
