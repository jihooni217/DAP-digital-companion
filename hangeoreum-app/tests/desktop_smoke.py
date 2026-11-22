"""Exercise the actual Tk window with local TLS and a fake provider."""
import http.client
import json
from pathlib import Path
import ssl
import sys
import tempfile
import time
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'laptop'))

from desktop import Desktop
from errors import Problem


class ErrorProvider:
    def check(self, key, image, progress):
        progress('models', None)
        progress('image', 'models/gemini-test-flash')
        raise Problem('ai_tls', 502, stage='image', model='models/gemini-test-flash')


def main():
    with tempfile.TemporaryDirectory(prefix='한 걸음 첫 실행 & ') as directory:
        with patch('desktop.local_addresses', return_value=['192.168.127.20']):
            desktop = Desktop(Path(directory))
        desktop.server.loopback = True
        try:
            desktop.window.update()
            assert desktop.status.get().startswith('컴퓨터 켜짐')
            assert desktop.phone_status.get() == '휴대폰 연결 대기 중'
            assert desktop.qr.find_all()
            assert desktop.ai_status.get() == 'AI 키를 넣어 주세요.'
            context = ssl.create_default_context(cafile=str(Path(directory) / 'laptop-identity.pem'))
            context.check_hostname = False
            conn = http.client.HTTPSConnection('127.0.0.1', desktop.server.server_port, context=context, timeout=3)
            secret = desktop.qr_value.split('|')[-1]
            conn.request('POST', '/api/pair', json.dumps({'secret': secret, 'device_id': uuid4().hex}),
                         {'Content-Type': 'application/json'})
            with conn.getresponse() as response:
                assert response.status == 200
                token = json.load(response)['token']
            desktop.refresh_status()
            assert '확인 중' in desktop.phone_status.get()
            conn.close()
            conn.request('GET', '/api/health', headers={'Authorization': 'Bearer ' + token})
            with conn.getresponse() as response:
                assert response.status == 200
                response.read()
            conn.close()
            desktop.refresh_status()
            assert desktop.phone_status.get() == '휴대폰이 연결됐어요.'
            desktop.key.set('잘못 붙여 넣은 글')
            desktop.start_check()
            assert '키 붙여넣기' in desktop.detail.get()
            assert 'key_format' in desktop.detail.get()
            desktop.service.gemini = ErrorProvider()
            desktop.copy('\ufeff “not-a-real.test-key” \r\n')
            desktop.paste_key()
            desktop.remember.set(False)
            desktop.start_check()
            for _ in range(100):
                desktop.window.update()
                if desktop.service.health()['ai'] == 'failed':
                    break
                time.sleep(.02)
            desktop.refresh_status()
            desktop.copy_issue()
            assert 'ai_tls' in desktop.detail.get()
            assert json.loads(desktop.window.clipboard_get())['code'] == 'ai_tls'
            assert 'not-a-real.test-key' not in desktop.window.clipboard_get()
            assert desktop.key.get() == ''
            desktop.change_mode('practice')
            assert desktop.mode_text.get() == '현재 · 연습'
            conn = http.client.HTTPSConnection('127.0.0.1', desktop.server.server_port, context=context, timeout=3)
            conn.request('GET', '/api/health', headers={'Authorization': 'Bearer ' + token})
            with conn.getresponse() as response:
                assert response.status == 200
                assert json.load(response)['mode'] == 'practice'
            conn.close()
            desktop.new_qr()
            desktop.window.update()
            if len(sys.argv) > 1:
                import subprocess
                subprocess.run(['import', '-window', 'root', sys.argv[1]], check=True)
        finally:
            desktop.close()
    print('Tk window, key paste and validation, authenticated pairing confirmation, error copy, and practice mode passed.')


if __name__ == '__main__':
    main()
