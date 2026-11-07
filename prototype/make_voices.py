"""늘 같은 문장(미리 듣기, 멈춤 안내)을 목소리마다 미리 만들어 prototype/voices/ 에 저장한다.

음성 모델은 무료로 하루 10회·분당 3회뿐이라, 늘 쓰는 문장은 한 번만 만들어 저장소에 넣어 둔다.
지금은 문장 2개 × 목소리 3개 = 6회를 쓴다. 이미 있는 파일은 건너뛰므로 여러 번 돌려도 된다.
한도가 다 찼으면(429) 멈춘다. 한국 시간 오후 5시 이후에 다시 돌린다.

사용법:
    python prototype/make_voices.py
"""

from __future__ import annotations

import time

import server

PER_MINUTE_WAIT = 21   # 분당 3회


def main() -> None:
    folder = server.VOICE_DIRS[0]
    made = skipped = 0
    for key, text in server.PHRASES.items():
        for voice in server.SPEECH.VOICES:
            name = server.SPEECH.file_name(text, voice)
            if (folder / name).exists():
                skipped += 1
                continue
            if made:
                time.sleep(PER_MINUTE_WAIT)
            audio, err = server.SPEECH.call(text, voice)
            if audio is None:
                print(f"실패 {key}/{voice}: {err}")
                if err and "429" in err:
                    print("오늘 한도를 다 썼습니다. 한국 시간 오후 5시 이후에 다시 돌려 주세요.")
                    break
                continue
            server.keep_voice(text, voice, audio, folder)
            made += 1
            print(f"만듦 {key}/{voice} → {name}")
        else:
            continue
        break
    print(f"새로 만듦 {made}개, 이미 있음 {skipped}개")


if __name__ == "__main__":
    main()
