import json
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from gdo.android.method.signup import signup
from gdo.android.store import Mailbox, MailboxError


class AndroidSignupTest(unittest.IsolatedAsyncioTestCase):
    async def test_device_credential_enrolls_a_fresh_member_and_never_rebinds(self):
        with tempfile.TemporaryDirectory() as directory:
            box = Mailbox(Path(directory) / 'mailbox')
            box.initialize()
            token = secrets.token_urlsafe(32)
            env = {'REMOTE_ADDR': '192.0.2.10'}
            user = MagicMock()
            user.get_id.return_value = '42'
            user.get_name.return_value = 'androidexample'
            with patch('gdo.android.method.signup.Application') as app, \
                    patch('gdo.android.method.mailbox.Application'), \
                    patch('gdo.android.method.signup.mailbox', return_value=box), \
                    patch('gdo.android.method.signup.GDO_Server.get_by_connector') as lookup, \
                    patch('gdo.android.method.signup.android_account', return_value=(user, None)), \
                    patch('gdo.login.module_login.module_login.instance') as login:
                app.IS_HTTP = True
                app.is_tls.return_value = True
                app.get_request_method.return_value = 'POST'
                app.storage.return_value = env
                app.db.return_value.lock.return_value = True
                server = lookup.return_value
                server.get_user_by_name.return_value = None
                server.create_user = AsyncMock(return_value=user)
                self.assertEqual('401 Unauthorized', (await signup().gdo_execute()).status)
                env['HTTP_AUTHORIZATION'] = f'Bearer {token}'
                server.get_user_by_name.return_value = user
                self.assertEqual('409 Conflict', (await signup().gdo_execute()).status)
                login.return_value.set_password_for.assert_not_called()
                server.get_user_by_name.return_value = None
                created = await signup().gdo_execute()
                self.assertEqual('201 Created', created.status)
                self.assertEqual({'username': 'androidexample'}, json.loads(created.body))
                self.assertRegex(server.create_user.await_args.args[0], r'^[a-z0-9]{2,32}$')
                login.return_value.set_password_for.assert_called_once_with(user, token)
                self.assertEqual('200 OK', (await signup().gdo_execute()).status)
                server.create_user.assert_awaited_once()
                with box.db() as db:
                    device_id = box.authenticate(db, token)['id']
                self.assertTrue(box.revoke(device_id))
                self.assertEqual('401 Unauthorized', (await signup().gdo_execute()).status)
                server.create_user.assert_awaited_once()

    def test_registration_rate_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            box = Mailbox(Path(directory) / 'mailbox')
            box.initialize()
            for _ in range(12):
                box.check_signup_rate('first')
            with self.assertRaises(MailboxError):
                box.check_signup_rate('first')
            box.check_signup_rate('other')
