"""Exercise shipped native transport on a JVM against the Python HTTPS server."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

import qrcode
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'laptop'))
from api import Server
from photos import ASSETS
from service import Service
from storage import Storage


def main():
    java = shutil.which('java') or 'java'
    compiler = [shutil.which('javac')] if shutil.which('javac') else [java, '-m', 'jdk.compiler/com.sun.tools.javac.Main']
    android = ROOT / 'android/app'
    source = android / 'src/main/java/kr/ac/daegu/hangeoreum'
    zxing = android / 'libs/zxing-core-3.5.3.jar'
    example_ip = '192.168.127.20'
    with tempfile.TemporaryDirectory(prefix='한 걸음 JVM ') as directory:
        folder = Path(directory)
        service = Service(Storage(folder))
        service.set_mode('practice')
        server = Server(service, address='127.0.0.1', port_candidates=(0,), loopback=True)
        server.start()
        try:
            text = f'HG4|{example_ip}|{server.server_port}|{server.fingerprint}|{service.new_pair()}'
            qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=4)
            qr.add_data(text)
            matrix = qr.get_matrix()
            box = 224 // len(matrix)
            pad = (224 - len(matrix) * box) // 2
            frame = Image.new('RGB', (224, 224), 'white')
            for y, line in enumerate(matrix):
                for x, dot in enumerate(line):
                    if dot:
                        frame.paste('black', (pad + x * box, pad + y * box,
                                              pad + (x + 1) * box, pad + (y + 1) * box))
            frame.save(folder / 'qr.png')
            subprocess.run([*compiler, '-encoding', 'UTF-8', '-cp', str(zxing), '-d', str(folder),
                            str(source / 'Link.java'), str(source / 'LanTransport.java'),
                            str(ROOT / 'tests/TransportCheck.java')], check=True)
            subprocess.run([java, '-cp', os.pathsep.join((str(folder), str(zxing))),
                            'kr.ac.daegu.hangeoreum.TransportCheck', str(folder / 'qr.png'), str(ASSETS / 'settings.png')], check=True)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == '__main__':
    main()
