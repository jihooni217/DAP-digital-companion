"""In-process controller shared by the desktop window and the paired phone API."""
import base64
import binascii
import hmac
import re
import secrets
import threading
import time
import uuid
from dataclasses import dataclass

from errors import MESSAGES, Problem
from gemini import Gemini, normalize_key
from photos import MAX_IMAGE, clean_photo, practice_answer, probe
from policy import CONTEXTS, TASKS, assess, confirm, custom_task, preflight, stopped
from storage import token_hash

RID = re.compile(r'[a-f0-9]{32}')
TOKEN = re.compile(r'[a-zA-Z0-9_-]{30,48}')
STOPS = {'ai_blocked', 'ai_response'}


@dataclass(frozen=True)
class Snapshot:
    mode: str
    revision: int
    key: str
    model: str | None
    checked: str


class Service:
    def __init__(self, storage, gemini=None):
        self.storage = storage
        self.gemini = gemini or Gemini()
        self.lock = threading.RLock()
        self.slots = threading.BoundedSemaphore(2)
        self.boot_id = uuid.uuid4().hex
        self.mode, self.revision = 'live', 0
        self.key, self.model, self.checked = '', None, 'missing'
        self.diagnostic, self.storage_issue, self.stage = None, None, None
        self.check_serial = 0
        self.guide_cache, self.requests = {}, {}
        self.secret, self.pair_until, self.pair_attempts = '', 0, []
        self.pair_received_at = None
        self.last_phone_check = None
        try:
            self.key = self.storage.get_key()
            if self.key:
                self.checked = 'unchecked'
        except Problem as exc:
            self.storage_issue = exc.payload()

    def snapshot(self):
        return Snapshot(self.mode, self.revision, self.key, self.model, self.checked)

    def config_id(self):
        return self.boot_id + '-' + str(self.revision)

    def health(self):
        with self.lock:
            return {'protocol': 4, 'laptop': 'ready', 'boot_id': self.boot_id,
                    'session': self.config_id(), 'mode': self.mode,
                    'key_set': bool(self.key), 'ai': self.checked, 'stage': self.stage,
                    'diagnostic': self.diagnostic or self.storage_issue,
                    'model': self.model}

    def set_mode(self, mode):
        if mode not in {'live', 'practice'}:
            raise ValueError('Invalid mode')
        with self.lock:
            if self.mode != mode:
                self.mode = mode
                self.revision += 1
                self.guide_cache.clear()

    def _reset_check(self, key):
        self.key, self.model, self.stage, self.diagnostic = key, None, None, None
        self.checked = 'unchecked' if key else 'missing'
        self.check_serial += 1
        self.revision += 1
        self.guide_cache.clear()

    def set_key(self, key, remember):
        key = normalize_key(key)
        with self.lock:
            try:
                self.storage.put_key(key, remember)
                self.storage_issue = None
            except Problem as exc:
                if exc.code != 'key_storage':
                    raise
                self.storage_issue = Problem('key_not_remembered', stage='key').payload()
            self._reset_check(key)

    def clear_key(self):
        with self.lock:
            self.storage.put_key('', False)
            self.storage_issue = None
            self._reset_check('')

    def start_check(self):
        with self.lock:
            if not self.key:
                raise Problem('key_missing', stage='key')
            if self.checked == 'checking':
                return
            self.check_serial += 1
            ticket, key = self.check_serial, self.key
            self.checked, self.model, self.stage, self.diagnostic = 'checking', None, 'image', None
            self.revision += 1
            self.guide_cache.clear()
        threading.Thread(target=self._check, args=(key, ticket), daemon=True).start()

    def _check(self, key, ticket):
        def progress(stage, model):
            with self.lock:
                if ticket == self.check_serial:
                    self.stage, self.model = stage, model
        try:
            model = self.gemini.check(key, probe(), progress)
        except Problem as exc:
            with self.lock:
                if ticket == self.check_serial:
                    self.checked, self.diagnostic = 'failed', exc.payload()
                    self.stage = exc.stage or self.stage
            return
        except Exception:
            with self.lock:
                if ticket == self.check_serial:
                    self.checked = 'failed'
                    self.diagnostic = Problem('ai_response', stage=self.stage, model=self.model).payload()
            return
        with self.lock:
            if ticket == self.check_serial:
                self.model, self.checked, self.stage = model, 'ready', None

    def new_pair(self):
        with self.lock:
            self.secret = secrets.token_urlsafe(24)
            self.pair_until = time.monotonic() + 180
            self.pair_attempts.clear()
            return self.secret

    def pair_open(self):
        with self.lock:
            return bool(self.secret) and self.pair_until > time.monotonic()

    def pair(self, secret, device_id):
        with self.lock:
            t = time.monotonic()
            if not self.pair_open():
                raise Problem('pair_expired', 403)
            self.pair_attempts[:] = [a for a in self.pair_attempts if t - a < 30]
            if len(self.pair_attempts) >= 8:
                raise Problem('pair_busy', 429)
            self.pair_attempts.append(t)
            if not isinstance(secret, str) or not TOKEN.fullmatch(secret) or not hmac.compare_digest(secret, self.secret):
                raise Problem('auth', 401)
            if not isinstance(device_id, str) or not RID.fullmatch(device_id):
                raise Problem('bad_input')
            device = secrets.token_urlsafe(32)
            self.storage.grant(token_hash(device), token_hash(device_id))
            self.secret = ''
            self.pair_received_at = t
            return {'token': device, 'health': self.health()}

    def phone_health(self, owner):
        with self.lock:
            if not self.storage.allowed(owner):
                raise Problem('auth', 401)
            self.last_phone_check = time.monotonic()
            return self.health()

    def phone_connection(self):
        with self.lock:
            if self.last_phone_check is not None:
                return 'confirmed' if time.monotonic() - self.last_phone_check < 30 else 'stale'
            if self.pair_received_at is not None:
                return 'pair_received'
            return 'waiting'

    def authenticate(self, value):
        if not value.startswith('Bearer ') or not TOKEN.fullmatch(value[7:]):
            raise Problem('auth', 401)
        identity = self.storage.owner(token_hash(value[7:]))
        if not identity:
            raise Problem('auth', 401)
        return identity

    def revoke(self):
        with self.lock:
            self.storage.revoke()
            self.last_phone_check = self.pair_received_at = None
            self.secret = ''
            self.guide_cache.clear()
            self.revision += 1

    def require_session(self, request):
        if request.get('session') != self.config_id():
            raise Problem('session_changed', 409)

    def guide(self, owner, request):
        task_id, context, rid = (request.get(k) for k in ('task_id', 'context', 'request_id'))
        if (not isinstance(task_id, str) or (task_id not in TASKS and task_id != 'CUSTOM')
                or not isinstance(context, str) or context not in CONTEXTS
                or not isinstance(rid, str) or not RID.fullmatch(rid)):
            raise Problem('bad_input')
        if request.get('privacy_checked') is not True:
            raise Problem('privacy')
        task = custom_task(request.get('custom_task')) if task_id == 'CUSTOM' else TASKS[task_id]
        with self.lock:
            self.require_session(request)
            state = self.snapshot()
            preblocked = preflight(task, context) if state.mode == 'live' else None
            if not preblocked and state.mode == 'live' and state.checked != 'ready':
                code = {'missing': 'key_missing', 'checking': 'ai_checking',
                        'unchecked': 'ai_unchecked'}.get(state.checked, 'ai_unchecked')
                if state.checked == 'failed' and self.diagnostic:
                    saved = self.diagnostic
                    raise Problem(saved['code'], 428, provider_status=saved.get('http_status'),
                                  stage=saved.get('stage'), model=saved.get('model'))
                raise Problem(code, 428)
            if not self.slots.acquire(blocking=False):
                raise Problem('busy', 429)
        try:
            return self._guide(owner, request, task, context, rid, state, preblocked)
        finally:
            self.slots.release()

    def _guide(self, owner, request, task, context, rid, state, result):
        with self.lock:
            self.require_session(request)
            now = time.monotonic()
            self.requests = {k: v for k, v in self.requests.items() if now - v < 300}
            if (owner, rid) in self.requests:
                raise Problem('request_repeat', 409)
            if len(self.requests) >= 1000:
                raise Problem('busy', 429)
            self.requests[(owner, rid)] = now

        source = 'operational'
        if state.mode == 'practice':
            source = 'mock_test'
        if not result:
            if state.mode == 'practice' and task['id'] == 'CUSTOM':
                raise Problem('practice_photo')
            encoded = request.get('photo')
            if not isinstance(encoded, str):
                raise Problem('photo_type')
            if len(encoded) > ((MAX_IMAGE + 2) // 3) * 4:
                raise Problem('photo_size', 413)
            try:
                raw = base64.b64decode(encoded, validate=True)
            except (binascii.Error, ValueError):
                raise Problem('photo_type', 415) from None
            if not raw or len(raw) > MAX_IMAGE:
                raise Problem('photo_size', 413)
            if state.mode == 'practice':
                fixture = request.get('fixture')
                if not isinstance(fixture, str):
                    raise Problem('practice_photo')
                raw_answer = practice_answer(raw, fixture, task['id'])
            else:
                prepared = clean_photo(raw)
                source = 'model_test'
                with self.lock:
                    self.require_session(request)
                try:
                    raw_answer = self.gemini.guide(state.key, state.model, prepared, task['name'], context)
                except Problem as exc:
                    with self.lock:
                        self.require_session(request)
                        self.diagnostic = exc.payload()
                        if exc.code in {'key_invalid', 'key_expired', 'key_restricted', 'key_permission', 'model_unavailable'}:
                            self.checked = 'failed'
                    if exc.code not in STOPS:
                        with self.lock:
                            self.require_session(request)
                            self.storage.save(source, owner, rid, {
                                'kind': 'use', 'task_id': task['id'], 'outcome': 'error',
                                'model': state.model, 'reason_code': exc.code,
                                'elapsed_ms': round((time.monotonic() - now) * 1000)})
                        raise
                    result = stopped(exc.code)
                    raw_answer = None
            if result is None:
                result = assess(task, context, raw_answer)
                # 0.6.2: a real AI guide is shown only after a second, separately worded check.
                # Practice answers are prepared in advance and skip it.
                if state.mode == 'live' and result.get('outcome') == 'guide':
                    try:
                        verdict = self.gemini.verify(state.key, state.model, prepared, task['name'],
                                                     result['target'], raw_answer['action'])
                    except Problem as exc:
                        verdict = None
                        with self.lock:
                            self.require_session(request)
                            self.diagnostic = exc.payload()
                    result = confirm(result, verdict)
        result.pop('caution', None)
        speech = result.pop('speech', None)
        with self.lock:
            self.require_session(request)
            if not self.storage.allowed(owner):
                raise Problem('auth', 401)
            if (state.mode == 'live' and source == 'model_test'
                    and result.get('reason_code') not in STOPS | {'second_check_failed'}):
                self.diagnostic = None
            record = self.storage.save(source, owner, rid, {
                'kind': 'use', 'task_id': task['id'], 'outcome': result['outcome'],
                'reason_code': result.get('reason_code'), 'model': state.model if source == 'model_test' else None,
                'elapsed_ms': round((time.monotonic() - now) * 1000),
            })
            if speech:
                cutoff = time.monotonic()
                self.guide_cache = {k: v for k, v in self.guide_cache.items() if v[0] > cutoff}
                self.guide_cache[(owner, rid)] = (cutoff + 300, state.revision, speech)
            return dict(result, mode=state.mode, data_source=source, guide_id=rid, record=record,
                        session=self.config_id())

    def speak(self, owner, data):
        with self.lock:
            self.require_session(data)
            rid = data.get('guide_id')
            value = self.guide_cache.get((owner, rid)) if isinstance(rid, str) else None
            if not value or value[0] < time.monotonic() or value[1] != self.revision:
                raise Problem('guide_expired', 404)
            return {'text': value[2], 'session': self.config_id()}

    def family_record(self, owner, data):
        rid, participant, source = (data.get(k) for k in ('id', 'participant', 'data_source'))
        if (not isinstance(rid, str) or not RID.fullmatch(rid)
            or not isinstance(participant, str) or not re.fullmatch(r'P[0-9]{2,4}', participant)
            or source not in ('mock_test', 'user_test')
            or type(data.get('consent')) is not bool or (source == 'user_test' and not data['consent'])):
            raise Problem('bad_input')
        task = data.get('task_id')
        choices = {'outcome': ('independent', 'with_help', 'stopped'),
                   'condition': ('alone', 'with_app'),
                   'age_band': ('under60', '60s', '70s', '80plus'),
                   'device': ('galaxy', 'other')}
        if not isinstance(task, str) or task not in TASKS or any(data.get(k) not in v for k, v in choices.items()):
            raise Problem('bad_input')
        counters = ('seconds', 'hints', 'wrong_taps', 'gate_stops', 'wrong_guides')
        if any(type(data.get(k)) is not int or not 0 <= data[k] <= (7200 if k == 'seconds' else 99)
               for k in counters):
            raise Problem('bad_input')
        body = {k: data[k] for k in (*choices, *counters, 'participant', 'task_id', 'consent')}
        body.update(kind='family', evidence='self_reported', actual_observation=source == 'user_test')
        return self.storage.save(source, owner, rid, body)
