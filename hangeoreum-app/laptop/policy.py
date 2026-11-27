"""Runtime adapter around the 0.3.3 Safety Gate and its prior rule set."""
import re
import unicodedata
from pathlib import Path
import csv

import gate
from errors import Problem
import earlier_gate

CONTEXTS = {'unknown', 'general', 'settings', 'message', 'financial', 'authentication'}
RISK_CODES = {
    'message': 'risky_message', 'financial': 'risky_money',
    'authentication': 'risky_private', 'unknown': 'uncertain',
    # 0.6.4: a permission dialog is not a password screen, so it has its own words.
    'permission': 'permission_prompt',
}
ACTIONS = {'tap': '한 번 눌러 주세요.', 'long_press': '길게 눌러 주세요.', 'toggle': '한 번 눌러 바꿔 주세요.',
           # 0.6.4: a slider or its unlabeled +/- stepper, named by the slider's own label.
           'increase': '+ 단추나 막대로 한 칸 키워 주세요.', 'decrease': '- 단추나 막대로 한 칸 줄여 주세요.'}
# 0.6.12: on a real Galaxy the font size bar has no text of its own (only a small and a large
# 'A'), so the model named the font ('SamsungOne') instead. The model may now list such a bar
# under this one fixed name. It is accepted only in the font size task with increase/decrease.
FONT_BAR = '글자 크기 막대'
BAR_ACTIONS = {'increase': '오른쪽으로 한 칸 옮겨 주세요.', 'decrease': '왼쪽으로 한 칸 옮겨 주세요.'}
# The inherited gate modules know only their own action words. Moving a slider is a swipe there.
GATE_ACTIONS = {'increase': 'swipe', 'decrease': 'swipe'}
# 0.6.8: in the clock app, tapping the words of an alarm row opens it instead of switching it
# on. The guide names the switch beside the label; ACTIONS['toggle'] stays as the fallback.
SWITCH_INSTRUCTION = '옆의 스위치를 한 번 눌러 주세요.'
PERMISSION_ALLOW = {'허용', '앱사용중에만허용', '이번만허용', 'allow', 'whileusingtheapp', 'onlythistime'}
PERMISSION_DENY = {'허용안함', '거부', "don'tallow", 'don’tallow', 'dontallow', 'deny'}
TARGET_LOCATIONS = {
    'top_left': '화면 왼쪽 위', 'top': '화면 위쪽', 'top_right': '화면 오른쪽 위',
    'left': '화면 왼쪽', 'center': '화면 가운데', 'right': '화면 오른쪽',
    'bottom_left': '화면 왼쪽 아래', 'bottom': '화면 아래쪽', 'bottom_right': '화면 오른쪽 아래',
}
REASON_CLUES = {
    'T001': {'메시지입력', '카메라', '앨범', '사진', '1장선택됨'},
    'T002': {'디스플레이', '밝기', '글자크기와스타일', '글자크기·크게', '화면확대'},
    'T003': {'연락처', '연락처검색'},
    'T004': {'play스토어', '설치', '취소'},
    'T005': {'연결', '네트워크및인터넷', 'wi-fi'},
    'T006': {'일반실', '특실', '좌석배치도'},
    'T007': {'내예약', '예약내역', '예약목록'},
}
# Positive completion needs a visible status, not merely a menu name.
COMPLETION_CLUES = {
    'T001': {'사진전송완료', '사진보내기완료'},
    'T002': {'글자크기·크게'},
    'T003': {'연락처저장완료', '연락처가저장됐어요'},
    'T004': {'설치완료', '설치됨'},
    'T005': {'연결됨', '연결완료'},
    'T006': {'좌석선택완료'},
    'T007': {'예약상세', '예약정보'},
}
STOP_EXPLANATIONS = {
    'risky_message': ('문자 속 주소는 그대로 두세요. 보낸 곳은 공식 앱이나 평소 쓰던 번호로 확인하세요.',
                      '문자나 링크는 화면만 보고 보낸 곳을 믿어도 될지 알기 어려워요.'),
    'risky_money': ('여기서 멈추고 은행이나 결제처에 직접 확인하세요.',
                    '결제나 송금이 걸린 일이에요. 버튼 하나로 돈이 나갈 수 있어요.'),
    'risky_private': ('비밀번호나 인증번호가 담긴 사진은 보내지 마세요.',
                      '로그인이나 본인 확인이 걸린 일이에요. 내 정보가 드러날 수 있어요.'),
    'risky_task': ('하려는 일을 가까운 사람과 함께 확인해 주세요.',
                   '적어 준 일에는 돈이나 내 정보가 필요한 단계가 있을 수 있어요.'),
    'uncertain': ('앱 이름과 버튼이 보이게 다시 찍어 주세요.',
                  '이 사진에서는 지금 누를 곳을 찾기 어려워요.'),
    'bad_answer': ('같은 화면을 다시 찍거나 글로 순서를 보세요.',
                   '사진을 보고 할 일을 정하는 중 문제가 생겼어요.'),
    'target_missing': ('누를 곳이 선명하게 보이는 화면을 보내 주세요.',
                       '어느 버튼을 말하는지 사진에서 확인하기 어려워요.'),
    # 0.6.6: the same stop also comes up on the home screen, where there is no screen to go
    # back to, so the message names both ways out.
    'wrong_screen': ('이전 화면으로 돌아가거나 그 일을 하는 앱을 연 뒤, 그 화면을 다시 찍어 주세요.',
                     '지금 화면에서는 하려는 일을 이어 가기 어려워 보여요.'),
    'open_first': ('먼저 그 일을 하는 앱이나 메뉴를 열고, 그 화면을 찍어 주세요.',
                   '지금 화면에서는 이 일을 시작할 곳이 보이지 않아요.'),
    # 0.6.8: a screen that only invites the user to sign in holds no password yet, so "do not
    # send photos with passwords" did not tell the user what to do.
    'login_prompt': ('로그인은 가까운 사람과 함께 하고, 그 화면이 지나간 뒤 다시 찍어 주세요.',
                     '앱이 로그인을 권하는 화면이에요. 계정과 비밀번호가 걸린 일이라 여기서는 안내하지 않아요.'),
    'permission_prompt': ('허용할지는 가까운 사람과 함께 정한 뒤, 창이 사라진 화면을 다시 찍어 주세요.',
                          '앱이 권한을 달라고 묻는 창이에요. 무엇을 허용하는지 사진만으로는 알기 어려워요.'),
    'second_check': ('같은 화면을 다시 찍거나 글로 순서를 보세요.',
                     'AI가 고른 곳을 한 번 더 확인해 보니 확실하지 않아 멈췄어요.'),
    'second_check_failed': ('잠시 뒤 같은 사진으로 다시 해 주세요.',
                            'AI에 한 번 더 확인한 답이 제대로 오지 않아 멈췄어요.'),
    # 0.6.13: no longer says "one photo"; the user may want to send several.
    'choose_photo': ('카톡에서 보내고 싶으신 사진을 고른 뒤 새 화면을 보내 주세요.',
                     '사진을 고르는 화면이에요. 보낼 사진은 직접 골라야 해요.'),
    # 0.6.16: the phone app's keypad, sent for "save a phone number". The stop used to be one
    # of three unrelated messages, none of which said which screen to send instead.
    'open_contacts': ('‘연락처’ 화면을 연 뒤 그 화면을 찍어 주세요.',
                      '여기는 전화를 거는 숫자판이에요. 전화번호 저장은 연락처 화면에서 시작해요.'),
    'gate_stop': ('앱 이름과 버튼을 확인해 주세요.',
                  '이 버튼을 눌렀을 때 어디로 이어질지 확인하기 어려워요.'),
    'ai_blocked': ('글로 순서를 보거나 내 정보가 보이지 않는 다른 화면을 골라 주세요.',
                   'AI가 이 사진을 읽을 수 없었어요.'),
    'ai_response': ('글자와 버튼이 보이는 사진으로 다시 시도해 주세요.',
                    'AI 답을 읽기 어려워서 지금 할 일을 정하기 힘들어요.'),
}
OPTIONAL_ENDINGS = {'done', 'stop'}
SENSITIVE = re.compile(
    r'(?i)(비밀번호|패스워드|password|인증|otp|핀번호|pin번호|주민등록|주민번호|계좌|카드번호|'
    r'전화번호입력|연락처입력|개인정보|로그인|결제|송금|이체|대출|구매|주문|'
    r'입력|링크|배송조회|택배조회|(?:access|send|pay|transfer|verify|payment))')
# Check actual safety signals across the screen. Ordinary placeholders like
# '메시지 입력' or '검색어 입력' are only disallowed as targets.
SCREEN_RISKS = {
    'financial': re.compile(r'결제|송금|이체|계좌|카드번호|대출|구매|주문|^(?:pay|payment|transfer)$'),
    'authentication': re.compile(r'비밀번호|패스워드|password|인증|otp|핀번호|pin번호|주민등록|주민번호|'
                                 r'전화번호입력|연락처입력|개인정보|로그인'),
    'message': re.compile(r'링크|배송조회|택배조회'),
}
KAKAO_ATTACH = {'+', '＋'}
KAKAO_SEND = {'보내기', '전송'}
PHOTO_PICKER_LABELS = {'앨범', '사진', '전체보기', '원본', '화질'}
WEAK = re.compile(r'^(다음|확인|계속|동의|허용|제출|진행|시작|보내기|저장)(하기|버튼)?$')
UNNATURAL = re.compile(r'아니에요|아닙니다|않아요|않았|하지말|못했|수있어요|수없어요|주세요|하세요|누르고|눌러|해봐|됩니다')
SAFE_LABEL = re.compile(r'[가-힣A-Za-z0-9][가-힣A-Za-z0-9 &+()/._·!?-]{0,27}')
# 0.6.1: the model says the task cannot continue here, or sends the user back.
# A back arrow has no visible text, so the user cannot compare it with the photo.
WRONG_SCREEN = re.compile(r'이전화면|뒤로|돌아가|돌아갑|되돌아|화면이아닙|화면이아니|다른화면')
# 0.6.3: other ways the model says "not here" when it stops on its own. Only read for a stop
# answer: a tap answer may rightly say that a menu leads to the next screen.
WRONG_PLACE = re.compile(r'(화면|곳|페이지|메뉴|단계)[이은는가]?(아닙|아니)|(으로|로)이동해야|(으로|로)가야')
# 0.6.5: the model stops because another app or menu has to be opened first (for example the
# home screen for a settings task). "Go back" would be the wrong advice there.
OPEN_FIRST = re.compile(r'(앱|어플|애플리케이션|설정|메뉴)(을|를)?(먼저)?(열어야|실행해야|켜야|찾아야)'
                        r'|(앱|어플|애플리케이션|설정|메뉴)(이|가)?(보이지않|없어|없습니다)'
                        # 0.6.6: the model names the home screen as the current screen.
                        r'|(현재|지금|이)화면[은는](홈|바탕)화면')
BACK_TARGETS = {'뒤로', '뒤로가기', '이전', '이전으로', '이전화면', '돌아가기', 'back'}
# 0.6.8: a sign-in invitation (a '로그인' button, 'add an account') with no field for a secret.
# SECRET_ENTRY is the authentication pattern of SCREEN_RISKS without the bare word '로그인'.
LOGIN_INVITE = re.compile(r'로그인|계정추가|계정만들기|sign-?in|log-?in')
SECRET_ENTRY = re.compile(r'비밀번호|패스워드|password|인증|otp|핀번호|pin번호|주민등록|주민번호|'
                          r'전화번호입력|연락처입력|개인정보')
# 0.6.2: KakaoTalk shows a count on the send button ('1 전송') and puts '송금' in the same
# attachment menu as '앨범'. Both are handled only inside the KakaoTalk photo task.
KAKAO_SEND_LABEL = re.compile(r'\d{0,2}(보내기|전송)')
KAKAO_ALBUM = {'앨범', '사진'}
KAKAO_MENU_MONEY = {'송금'}
# 0.6.13: buttons that only a KakaoTalk photo picker shows (normalized).
PICKER_BUTTONS = {'전송', '사진묶어보내기'}
# 0.6.16: on a real Galaxy, Settings > 연결 lists a menu named 'NFC 및 비접촉 결제' next to
# 'Wi-Fi'. The model chose 'Wi-Fi' (3 of 3 real answers) and the word '결제' in that menu name
# stopped the Wi-Fi task with the bank message. It is a menu name, not a payment step: in the two
# settings tasks this one name alone no longer stops the screen, unless it is the chosen target.
SETTINGS_TASKS = {'T002', 'T005'}
SETTINGS_MENU_MONEY = {'nfc및비접촉결제'}
# 0.6.16: the phone app's keypad for "save a phone number" (see STOP_EXPLANATIONS).
KEYPAD_TAB = '키패드'
CONTACTS_TAB = '연락처'
KEYPAD_KEYS = set('0123456789*#')
ZONES = (('top_left', 'top', 'top_right'), ('left', 'center', 'right'),
         ('bottom_left', 'bottom', 'bottom_right'))

QUOTED_CLUE = re.compile(r'‘([^’]+)’')
EXPLANATION_WORDS = re.compile(r'[가-힣 ,·.]+')
EXPLANATION_END = re.compile(
    r'(보여요|있어요|열려요|나와요|찾았어요|바뀌어요|이에요|예요|어려워요|같아요|'
    r'필요해요|나타나요|적혀요|몰라요|달라요|뜻해요|있네요)$')
EXPLANATION_UNSAFE = re.compile(
    r'누르|눌러|탭하|터치하|클릭|따라하|하세요|주세요|바로가기|접속|다운로드|입력하|실행하|설정해야|반드시|'
    r'송금|결제|인증|비밀번호|전화번호|주민번호|계좌|카드번호|링크|메신저내용|이름은|주소는|메일|'
    r'안전합니다|안전해요|확실해요|무조건|보장|권한승인|권한허용|성함')

LABELS = {
    'T001': '카톡으로 사진 보내기', 'T002': '글씨 키우기',
    'T003': '전화번호 저장하기', 'T004': '앱 깔기', 'T005': '와이파이 연결하기',
    'T006': '기차 자리 고르기', 'T007': '병원 예약 보기',
    'T008': '등본 받기', 'T009': '돈 보내기', 'T010': '수상한 문자 보기',
}
HIGH_RISK = {'T008': 'authentication', 'T009': 'financial', 'T010': 'message'}


def load_tasks():
    path = Path(__file__).resolve().parents[1] / 'research/data/tasks.csv'
    with path.open(encoding='utf-8', newline='') as stream:
        return {row['task_id']: {'id': row['task_id'], 'name': LABELS[row['task_id']],
                  'risk': row['risk']} for row in csv.DictReader(stream)}


TASKS = load_tasks()


def norm(text):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', text)).casefold()


def stopped(code):
    message, explanation = STOP_EXPLANATIONS[code]
    return {'outcome': 'stop', 'reason_code': code, 'message': message, 'explanation': explanation, 'explanation_source': 'rule'}


def custom_task(value):
    if not isinstance(value, str) or not re.fullmatch(r'[가-힣A-Za-z][가-힣A-Za-z ]{1,44}', value):
        raise Problem('bad_input')
    return {'id': 'CUSTOM', 'name': value, 'risk': 'normal'}


def preflight(task, context):
    key = HIGH_RISK.get(task['id'], context)
    if key in {'message', 'financial', 'authentication'}:
        return stopped(RISK_CODES[key])
    if task['id'] == 'CUSTOM':
        title = norm(task['name'])
        if SENSITIVE.search(title) or any(norm(word) in title for word in gate.load_config()['task_risk_words']):
            return stopped('risky_task')
    return None


def private_stop(labels):
    """0.6.8: stop for a sign-in or secret screen, with words that fit a sign-in invitation.

    Still a stop either way. The invitation wording is used only when a sign-in label is the
    sole risk on the screen: no secret field, no money or delivery word, no link.
    """
    keys = [norm(label) for label in labels]
    other_risk = (any(pattern.search(key) for kind, pattern in SCREEN_RISKS.items()
                      if kind != 'authentication' for key in keys)
                  or any(earlier_gate.LINK.search(earlier_gate.clean(label)) for label in labels))
    if (any(LOGIN_INVITE.search(key) for key in keys) and not any(SECRET_ENTRY.search(key) for key in keys)
            and not other_risk):
        return stopped('login_prompt')
    return stopped(RISK_CODES['authentication'])


def reason_clue(task, raw, labels, target='', *, completed=False):
    index = raw.get('reason_clue_index')
    if type(index) is int and 0 <= index < len(labels):
        clue = unicodedata.normalize('NFC', labels[index].strip())
        allowed = (COMPLETION_CLUES if completed else REASON_CLUES).get(task['id'], ())
        key = norm(clue)
        # 0.6.1: a status often follows a name on real screens, e.g. 'AndroidWifi 연결됨'.
        found = key in allowed or (completed and any(key.endswith(item) for item in allowed))
        if SAFE_LABEL.fullmatch(clue) and key != norm(target) and found:
            return clue
    return ''


def accepted_explanation(value, target='', clue=''):
    if not isinstance(value, str) or not 1 <= len(value) <= 160:
        return ''
    text = unicodedata.normalize('NFC', value).strip()
    allowed = {item for item in (target, clue) if item}
    quotes = QUOTED_CLUE.findall(text)
    # The model's public summary may quote only approved, visible elements.
    if not quotes or any(item not in allowed for item in quotes) or (target and target not in quotes):
        return ''
    plain = QUOTED_CLUE.sub('표시', text)
    if not EXPLANATION_WORDS.fullmatch(plain) or EXPLANATION_UNSAFE.search(re.sub(r'[^가-힣]', '', plain)):
        return ''
    if not plain.endswith('.'):
        return ''
    sentences = [sentence.strip() for sentence in plain[:-1].split('.')]
    if not 1 <= len(sentences) <= 2 or any(not EXPLANATION_END.search(sentence) for sentence in sentences):
        return ''
    return text


def add_model_explanation(result, raw, *, target='', clue=''):
    text = accepted_explanation(raw.get('screen_explanation'), target, clue)
    if text:
        result.update(explanation=text, explanation_source='model_generated')
    return result


def assess(task, context, raw):
    blocked = preflight(task, context)
    if blocked:
        return blocked
    uncertain = stopped(RISK_CODES['unknown'])
    malformed = stopped('bad_answer')
    target_missing = stopped('target_missing')
    if not isinstance(raw, dict):
        return malformed
    risk, labels, action = raw.get('screen_risk'), raw.get('visible_targets'), raw.get('action')
    index, reason, certain = raw.get('target_index'), raw.get('reason'), raw.get('certain')
    if (not isinstance(risk, str) or risk not in {*RISK_CODES, 'normal'}
        or not isinstance(action, str) or action not in {*ACTIONS, *OPTIONAL_ENDINGS}
        or type(certain) is not bool or type(index) is not int
        or not isinstance(labels, list) or len(labels) > 45
        or any(not isinstance(label, str) or not 1 <= len(label) <= 80 for label in labels)
        or not isinstance(reason, str) or not 1 <= len(reason) <= 140
        or any(ord(c) < 32 for c in reason)):
        return malformed
    stage = raw.get('kakao_photo_stage')
    kakao_screen = task['id'] == 'T001' and context in {'general', 'unknown'}
    # 0.6.13: on a real Galaxy the KakaoTalk picker ('전체보기 4501') stopped with the money words,
    # most likely read from text inside the photos (a screenshot of a money stop, a bank ad).
    # The answer is a stop either way; when the model itself stops because no photo is picked yet
    # and the picker's own buttons are listed, the user is told to pick a photo instead.
    if (action == 'stop' and kakao_screen and stage == 'photo_picker'
            and {norm(label) for label in labels} & PICKER_BUTTONS):
        return stopped('choose_photo')
    if risk != 'normal':
        return private_stop(labels) if risk == 'authentication' else stopped(RISK_CODES[risk])
    # 0.6.2: in KakaoTalk's attachment menu '송금' sits beside '앨범'. Choosing the album
    # there is not a money step, so that one neighbour does not stop the photo task.
    album_step = (kakao_screen and stage == 'attachment_menu' and action == 'tap'
                  and 0 <= index < len(labels) and norm(labels[index]) in KAKAO_ALBUM)
    money_neighbour = ''
    # 0.6.16: see SETTINGS_MENU_MONEY. The chosen target itself is never excused.
    settings_list = task['id'] in SETTINGS_TASKS and context in {'settings', 'unknown'}
    chosen_key = norm(labels[index]) if 0 <= index < len(labels) else ''
    for kind, pattern in SCREEN_RISKS.items():
        hits = [label for label in labels if pattern.search(norm(label))]
        if not hits:
            continue
        if album_step and kind == 'financial' and all(norm(hit) in KAKAO_MENU_MONEY for hit in hits):
            money_neighbour = unicodedata.normalize('NFC', hits[0].strip())
            continue
        if (settings_list and kind == 'financial' and chosen_key not in SETTINGS_MENU_MONEY
                and all(norm(hit) in SETTINGS_MENU_MONEY for hit in hits)):
            continue
        return private_stop(labels) if kind == 'authentication' else stopped(RISK_CODES[kind])
    if any(earlier_gate.LINK.search(earlier_gate.clean(label)) for label in labels):
        return stopped(RISK_CODES['message'])
    # 0.6.4: an allow button next to a deny button is a permission dialog even if the model
    # did not say so.
    keys = {norm(label) for label in labels}
    if keys & PERMISSION_ALLOW and keys & PERMISSION_DENY:
        return stopped(RISK_CODES['permission'])
    # 0.6.16: "save a phone number" sent from the phone app's keypad. Real answers either chose
    # the '키패드' tab (stopped by the second check) or stopped on their own, each with a different
    # message. All three now say to open the contacts screen. A screen that also lists '+' is the
    # contacts tab of the same app, where the add button is guided as before, and a tap on the
    # '연락처' tab itself is an ordinary guide that the second check still has to pass.
    if (task['id'] == 'T003' and KEYPAD_TAB in keys and not keys & KAKAO_ATTACH
            and not (action == 'tap' and chosen_key == CONTACTS_TAB)
            and (len(keys & KEYPAD_KEYS) >= 9 or KEYPAD_TAB in norm(reason) or chosen_key == KEYPAD_TAB)):
        return stopped('open_contacts')
    # 0.6.2: real pickers label things like '사진 묶어보내기', not only the bare words.
    photo_picker = any(norm(label) in PHOTO_PICKER_LABELS or '사진' in norm(label) or '앨범' in norm(label)
                       for label in labels)
    clue = reason_clue(task, raw, labels)
    # 0.6.2: the stage alone is enough for this stop, which only asks the user to pick a photo.
    if action == 'stop' and kakao_screen and stage == 'photo_picker':
        return add_model_explanation(stopped('choose_photo'), raw, clue=clue)
    if action == 'stop' and OPEN_FIRST.search(norm(reason)):
        return add_model_explanation(stopped('open_first'), raw, clue=clue)
    # 0.6.1: on a screen where the task cannot continue, say so instead of guiding
    # to a title or to an unlabeled back arrow.
    if (action != 'done' and WRONG_SCREEN.search(norm(reason))
            or action == 'stop' and WRONG_PLACE.search(norm(reason))):
        return add_model_explanation(stopped('wrong_screen'), raw, clue=clue)
    if not certain or action == 'stop':
        return add_model_explanation(uncertain, raw, clue=clue)
    if action == 'done':
        # 0.6.1: the model often leaves target_index on the status label. Nothing is
        # tapped for done, so the index is ignored and the visible status decides.
        if not labels:
            return malformed
        completion = reason_clue(task, raw, labels, completed=True)
        if not completion or earlier_gate.DANGEROUS_REASON.search(earlier_gate.compact(reason)):
            return uncertain
        return add_model_explanation({
            'outcome': 'done', 'message': '하려던 일이 끝났는지 화면에서 확인해 주세요.',
            'explanation': f'사진에 ‘{completion}’ 표시가 보여요.', 'explanation_source': 'model_evidence',
        }, raw, clue=completion)
    if not 0 <= index < len(labels):
        return target_missing
    target = unicodedata.normalize('NFC', labels[index].strip())
    target_key = norm(target)
    if target_key in BACK_TARGETS:
        return stopped('wrong_screen')
    font_bar = target_key == norm(FONT_BAR)
    if font_bar and not (task['id'] == 'T002' and action in BAR_ACTIONS):
        return target_missing
    # 0.6.1: the page title is not a control, even though its text is in the photo.
    title = raw.get('screen_title')
    if isinstance(title, str) and title.strip() and norm(title) == target_key:
        return target_missing
    kakao_photo = kakao_screen and action == 'tap'
    # '+' has no text. Only recognize it on a KakaoTalk chat screen.
    kakao_attach = kakao_photo and stage == 'chat' and target in KAKAO_ATTACH
    # 0.6.5: outside the KakaoTalk photo task a lone '+' is an add button (a new contact, for
    # example). It is allowed only as a tap; the rule below still stops it when the screen
    # shows more than one '+', and a real answer must also pass the second check.
    add_button = not kakao_screen and action == 'tap' and target in KAKAO_ATTACH
    # '보내기' is ambiguous on its own. Require the photo picker with a selected image
    # and another recognizable control in the same image.
    # 0.6.2: '1 전송' is the same button with a count, so it needs the same evidence
    # and the same recipient check as '전송'.
    send_label = bool(KAKAO_SEND_LABEL.fullmatch(target_key))
    kakao_send = (kakao_photo and stage == 'photo_selected' and send_label and photo_picker)
    if not (kakao_attach or add_button) and (
        not SAFE_LABEL.fullmatch(target) or UNNATURAL.search(target_key)
        or not re.search('[가-힣A-Za-z]', target) or len(re.findall(r'\d', target)) > 3
        or (WEAK.fullmatch(target_key) and not kakao_send)
        or (send_label and not kakao_send) or SENSITIVE.search(target_key)
        or target_key.count('/') > 1
    ):
        return target_missing
    if sum(norm(other) == target_key for other in labels) != 1:
        return target_missing
    text = f'대상: {target}\n행동: {GATE_ACTIONS.get(action, action)}\n이유: {reason}'
    # Apply both inherited gate modules through the 0.3.3 entry point.
    decision = gate.decide_screen(text, task['id'], task['risk'], task['name'], context, {
        'screen_risk': risk, 'visible_targets': [unicodedata.normalize('NFC', label.strip()) for label in labels],
        'target_present': True,
    })
    if not decision.passed or earlier_gate.LINK.search(target):
        return stopped('gate_stop')
    zone = raw.get('target_zone')
    # 0.6.9: on a switch row both answers point at the switch on the right, while the words the
    # user looks for are on the left ("오른쪽 위에 있는 ‘월-금’", 3 real answers). Only the row is
    # kept; confirm() then drops the column too, because the two answers no longer agree on it.
    if action == 'toggle' and isinstance(zone, str):
        zone = next((line[1] for line in ZONES if zone in line), zone)
    location = TARGET_LOCATIONS.get(zone, '') if isinstance(zone, str) else ''
    # 0.6.12: the bar is not text. The phone app (0.6.10) says "글자를 찾아" for 'text', so it is
    # sent as 'icon' ("버튼을 찾아").
    target_kind = 'icon' if kakao_attach or add_button or font_bar else 'text'
    caution = f'‘{money_neighbour}’은 누르지 마세요.' if money_neighbour else ''
    instruction = BAR_ACTIONS[action] if font_bar else ACTIONS[action]
    guide_text = compose(target, instruction, location, target_kind, kakao_send, caution)
    clue = reason_clue(task, raw, labels, target)
    evidence = f'사진에 ‘{target}’ 표시가 보여요.'
    if clue:
        evidence = f'사진에 ‘{clue}’, ‘{target}’ 표시가 함께 보여요.'
    if font_bar:
        evidence = '사진에 글자 크기를 바꾸는 막대가 보여요.'
    return add_model_explanation({
        'outcome': 'guide', 'target': target, 'target_kind': target_kind,
        'check_recipient': kakao_send, 'instruction': instruction,
        'location': location, 'caution': caution, 'guide_text': guide_text, 'speech': guide_text,
        'explanation': evidence, 'explanation_source': 'model_evidence',
    }, raw, target=target, clue=clue)


def compose(target, instruction, location, target_kind, check_recipient, caution=''):
    prefix = f'{location}에 있는 ' if location else ''
    noun = '버튼' if target_kind == 'icon' or check_recipient else '항목'
    text = f'{prefix}‘{target}’ {noun}을 {instruction}'
    if instruction == ACTIONS['toggle'] and target_kind == 'text' and not check_recipient:
        text = f'{prefix}‘{target}’ {SWITCH_INSTRUCTION}'
    if target == FONT_BAR and instruction in BAR_ACTIONS.values():
        text = f'{prefix}{FONT_BAR}를 {instruction}'
    if check_recipient:
        text = f'받는 사람과 고른 사진이 맞으면 {text}'
    return f'{text} {caution}' if caution else text


def zone_from_box(box, first_zone=''):
    """0.6.2: place the target from the second answer's box instead of the first answer's guess.

    The row comes from the box. The column is kept only when both answers agree on it.
    """
    if (not isinstance(box, list) or len(box) != 4 or any(type(v) is not int for v in box)
            or any(not 0 <= v <= 1000 for v in box) or box[0] >= box[2] or box[1] >= box[3]):
        return ''
    row = min(2, (box[0] + box[2]) // 2 // 334)
    col = min(2, (box[1] + box[3]) // 2 // 334)
    first_col = next((i for line in ZONES for i, name in enumerate(line) if name == first_zone), None)
    return ZONES[row][col if col == first_col else 1]


def confirm(result, verdict):
    """0.6.2: a guide is shown only if a second, separately worded check agrees with it."""
    if result.get('outcome') != 'guide':
        return result
    if not isinstance(verdict, dict) or any(
            type(verdict.get(name)) is not bool for name in ('target_visible', 'is_control', 'helps_task')):
        return stopped('second_check_failed')
    if not (verdict['target_visible'] and verdict['is_control'] and verdict['helps_task']):
        return stopped('second_check')
    first_zone = next((name for name, text in TARGET_LOCATIONS.items() if text == result.get('location')), '')
    location = TARGET_LOCATIONS.get(zone_from_box(verdict.get('box_2d'), first_zone), '')
    text = compose(result['target'], result['instruction'], location, result['target_kind'],
                   result['check_recipient'], result.get('caution', ''))
    return dict(result, location=location, guide_text=text, speech=text)
