import asyncio
import hashlib
import os
import sys
import unittest
import copy
ROOT = os.path.dirname(os.path.dirname(__file__))
LIB = os.path.join(ROOT, 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)
from esp32cam.auth import AuthManager, _pbkdf2
from esp32cam.config import Config, DEFAULTS


class TestPasswordDerivation(unittest.TestCase):
    def test_pbkdf2_matches_standard(self):
        password, salt = b'correct horse battery staple', b'0123456789abcdef'
        self.assertEqual(_pbkdf2(password, salt, 25),
                         hashlib.pbkdf2_hmac('sha256', password, salt, 25))

    def fresh(self):
        cfg = Config()
        cfg._data = copy.deepcopy(DEFAULTS)
        return cfg, AuthManager(cfg)

    def test_setup_and_verify(self):
        cfg, auth = self.fresh()
        self.assertFalse(auth.is_configured())
        with self.assertRaises(ValueError):
            asyncio.run(auth.setup_password('short'))
        asyncio.run(auth.setup_password('a-long-test-password'))
        self.assertTrue(auth.is_configured())
        self.assertTrue(asyncio.run(auth.verify_password('a-long-test-password')))
        self.assertFalse(asyncio.run(auth.verify_password('incorrect-password')))

    def test_password_saved_by_1_2_still_works(self):
        cfg, auth = self.fresh()
        salt = b'0123456789abcdef'
        cfg.set('auth.password_salt', salt.hex())
        cfg.set('auth.password_hash', hashlib.pbkdf2_hmac(
            'sha256', b'an old password', salt, 20000).hex())
        self.assertTrue(asyncio.run(auth.verify_password('an old password')))

    def test_lockout_after_five_failures(self):
        cfg, auth = self.fresh()
        asyncio.run(auth.setup_password('a-long-test-password'))
        for _ in range(5):
            asyncio.run(auth.verify_password('wrong'))
        self.assertTrue(auth.locked)
        self.assertFalse(asyncio.run(auth.verify_password('a-long-test-password')))

    def test_sessions_expire_and_require_csrf(self):
        cfg, auth = self.fresh()
        asyncio.run(auth.setup_password('a-long-test-password'))
        token, csrf = auth.create_session()
        self.assertTrue(auth.validate_session(token))
        self.assertFalse(auth.validate_session(token, 'wrong', True))
        self.assertTrue(auth.validate_session(token, csrf, True))
        self.assertTrue(auth.logout(token))
        self.assertFalse(auth.validate_session(token))

    def test_cookie_parser(self):
        self.assertEqual(AuthManager.cookie_value('a=1; esp32cam_session=abc; b=2', 'esp32cam_session'), 'abc')


if __name__ == '__main__':
    unittest.main()
