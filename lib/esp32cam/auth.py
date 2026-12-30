"""Small dependency-free password and session support for the web UI.

Passwords are stored as PBKDF2-HMAC-SHA256 digests. Sessions are in-memory,
expire after 12 hours, and are invalidated on reboot. This protects browser
administration from casual LAN access and cross-site request forgery; plain
HTTP still does not provide confidentiality against a network observer.
"""
import os
import time
try:
    import asyncio
except ImportError:
    import uasyncio as asyncio
try:
    import hashlib
except ImportError:
    import uhashlib as hashlib

# Pure-Python PBKDF2 is slow on an ESP32, so new passwords use fewer rounds.
# The count is stored with the hash; 20000 is what v1.2.0 used.
_ITERATIONS = 2000
_LEGACY_ITERATIONS = 20000
_SESSION_SECONDS = 43200


def _sha256(data):
    h = hashlib.sha256()
    h.update(data)
    return h.digest()


def _hmac_sha256(key, message):
    if len(key) > 64:
        key = _sha256(key)
    key = key + b'\x00' * (64 - len(key))
    outer = bytes((b ^ 0x5c) for b in key)
    inner = bytes((b ^ 0x36) for b in key)
    return _sha256(outer + _sha256(inner + message))


def _pbkdf2_steps(password, salt, rounds):
    """PBKDF2-HMAC-SHA256 (one block) that yields now and then."""
    key = _sha256(password) if len(password) > 64 else password
    key = key + b'\x00' * (64 - len(key))
    outer = bytes((b ^ 0x5c) for b in key)
    inner = bytes((b ^ 0x36) for b in key)
    current = _sha256(outer + _sha256(inner + salt + b'\x00\x00\x00\x01'))
    result = bytearray(current)
    for n in range(1, rounds):
        current = _sha256(outer + _sha256(inner + current))
        for i in range(32):
            result[i] ^= current[i]
        if not n % 100:
            yield
    return bytes(result)


def _pbkdf2(password, salt, rounds=_ITERATIONS):
    steps = _pbkdf2_steps(password, salt, rounds)
    try:
        while True:
            next(steps)
    except StopIteration as done:
        return done.value


async def _pbkdf2_async(password, salt, rounds):
    """Same, but lets streams and other requests run in between."""
    steps = _pbkdf2_steps(password, salt, rounds)
    try:
        while True:
            next(steps)
            await asyncio.sleep(0)
    except StopIteration as done:
        return done.value


def _hex(data):
    return ''.join('%02x' % b for b in data)


def _unhex(value):
    if len(value) % 2:
        raise ValueError('invalid hex')
    return bytes(int(value[i:i + 2], 16) for i in range(0, len(value), 2))


def _constant_time_equal(left, right):
    if len(left) != len(right):
        return False
    diff = 0
    for a, b in zip(left, right):
        diff |= a ^ b
    return diff == 0


class AuthManager:
    def __init__(self, config, max_sessions=3):
        self.config = config
        self.max_sessions = max_sessions
        self._sessions = {}
        self._failures = 0
        self._locked_until = 0

    def is_configured(self):
        return bool(self.config.get('auth.password_hash', '')) and bool(self.config.get('auth.password_salt', ''))

    @staticmethod
    def check_new_password(password):
        if not isinstance(password, str) or not 12 <= len(password) <= 128:
            raise ValueError('Password must be 12-128 characters')

    async def setup_password(self, password):
        """Set the password in the config object. The caller saves it."""
        self.check_new_password(password)
        salt = os.urandom(16)
        digest = await _pbkdf2_async(password.encode('utf-8'), salt, _ITERATIONS)
        self.config.set('auth.password_salt', _hex(salt))
        self.config.set('auth.password_hash', _hex(digest))
        self.config.set('auth.iterations', _ITERATIONS)
        self._sessions = {}

    @property
    def locked(self):
        return time.time() < self._locked_until

    async def verify_password(self, password):
        now = time.time()
        if now < self._locked_until:
            return False
        ok = False
        if self.is_configured() and isinstance(password, str) and len(password) <= 128:
            try:
                salt = _unhex(self.config.get('auth.password_salt'))
                expected = _unhex(self.config.get('auth.password_hash'))
                rounds = self.config.get('auth.iterations') or _LEGACY_ITERATIONS
                actual = await _pbkdf2_async(password.encode('utf-8'), salt, rounds)
                ok = _constant_time_equal(actual, expected)
            except ValueError:
                pass
        if ok:
            self._failures = 0
            self._locked_until = 0
        else:
            self._record_failure(now)
        return ok

    def _record_failure(self, now):
        self._failures += 1
        if self._failures >= 5:
            self._locked_until = now + 60
            self._failures = 0

    def create_session(self):
        token = _hex(os.urandom(24))
        csrf = _hex(os.urandom(16))
        now = time.time()
        self._sessions[token] = (csrf, now + _SESSION_SECONDS)
        if len(self._sessions) > self.max_sessions:
            oldest = min(self._sessions, key=lambda key: self._sessions[key][1])
            if oldest != token:
                del self._sessions[oldest]
        return token, csrf

    def validate_session(self, token, csrf=None, require_csrf=False):
        if not token:
            return False
        session = self._sessions.get(token)
        if not session:
            return False
        expected, expires = session
        if time.time() > expires:
            del self._sessions[token]
            return False
        if require_csrf and (not csrf or not _constant_time_equal(csrf.encode(), expected.encode())):
            return False
        return True

    def logout(self, token):
        return self._sessions.pop(token, None) is not None

    @staticmethod
    def cookie_value(cookie_header, name):
        for item in (cookie_header or '').split(';'):
            item = item.strip()
            if '=' in item:
                key, value = item.split('=', 1)
                if key == name:
                    return value
        return ''
