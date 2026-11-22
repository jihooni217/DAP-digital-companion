"""Desktop entry point. The Windows ZIP provides its own Python and packages."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# The Windows launcher reserves this code for errors already shown by entry.py.
REPORTED_ERROR = 20


def root_directory():
    if os.name == 'nt':
        return Path(os.environ['LOCALAPPDATA']) / 'Hangeoreum4'
    return Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local/share')) / 'hangeoreum4'


def acquire(root):
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = (root / 'running.lock').open('a+b')
    lock.seek(0)
    try:
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        return None
    return lock


def alert(title, message, code):
    if os.name == 'nt':
        import ctypes
        text = f'{message}\n\n문제 번호 {code}\nCtrl+C를 누르면 문제 내용을 복사할 수 있어요.'
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x10)
    else:
        print(title, message, code, file=sys.stderr)


def main():
    from errors import Problem
    try:
        root = root_directory()
        instance = acquire(root)
        if instance is None:
            alert('한 걸음이 켜져 있어요', '열린 한 걸음 창을 찾아 주세요.', 'already_running')
            return
        with instance:
            from desktop import Desktop
            Desktop(root).run()
    except Problem as exc:
        alert('한 걸음 시작', exc.payload()['message'], exc.code)
    except OSError:
        alert('한 걸음 시작', '폴더를 모두 풀고 저장 공간과 권한을 확인해 주세요.', 'storage')
    except Exception:
        alert('한 걸음 시작', 'ZIP을 새 폴더에 모두 풀고 다시 열어 주세요.', 'startup')
    else:
        return 0
    return REPORTED_ERROR


if __name__ == '__main__':
    raise SystemExit(main())
