import base64
import json
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from gdo.android.method.signup import signup
from gdo.android.store import Mailbox, MailboxError
from gdo.login.module_login import module_login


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

    async def test_named_login(self):
        with tempfile.TemporaryDirectory() as directory:
            box = Mailbox(Path(directory) / 'mailbox')
            box.initialize()
            env = {'REMOTE_ADDR': '192.0.2.1'}
            user = MagicMock()
            user.get_id.return_value = '42'
            user.get_name.return_value = 'Mira.Test'
            async def submit(credentials):
                env['HTTP_AUTHORIZATION'] = 'Basic ' + base64.b64encode(credentials.encode()).decode()
                return await signup().gdo_execute()

            with patch('gdo.android.method.signup.Application') as app, \
                    patch('gdo.android.method.mailbox.Application'), \
                    patch('gdo.android.method.signup.mailbox', return_value=box), \
                    patch('gdo.android.method.signup.GDO_Server.get_by_connector') as lookup, \
                    patch('gdo.android.method.signup.android_account', return_value=(user, None)) as active, \
                    patch.object(module_login, 'instance', return_value=object.__new__(module_login)):
                app.IS_HTTP = True
                app.get_request_method.return_value = 'POST'
                app.storage.return_value = env
                app.is_tls.return_value = False
                credentials = 'Mira.Test:secret:äß'
                self.assertEqual('403 Forbidden', (await submit(credentials)).status)
                app.is_tls.return_value = True
                for bad in ('android' + 'a'*24 + ':password', 'abc:short', 'bad name:password', 'x:' + 'ä'*37):
                    self.assertEqual('400 Bad Request', (await submit(bad)).status)
                server = lookup.return_value
                server.get_user_by_name.return_value = None
                server.create_user = AsyncMock(return_value=user)
                created = await submit(credentials)
                self.assertEqual('201 Created', created.status)
                user.get_setting_val.return_value = user.save_setting.call_args.args[1]
                server.get_user_by_name.return_value = user
                self.assertEqual('401 Unauthorized', (await submit('Mira.Test:bad password')).status)
                again = await submit(credentials)
                self.assertEqual('200 OK', again.status)
                active.return_value = None
                self.assertEqual('401 Unauthorized', (await submit(credentials)).status)
                server.create_user.assert_awaited_once()
                tokens = {json.loads(response.body)['token'] for response in (created, again)}
                self.assertEqual(2, len(tokens))
                with box.db() as db:
                    self.assertEqual(2, db.execute('SELECT COUNT(*) FROM device').fetchone()[0])
                    for token in tokens:
                        self.assertEqual(42, box.authenticate(db, token)['account'])

    def test_registration_rate_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            box = Mailbox(Path(directory) / 'mailbox')
            box.initialize()
            for _ in range(12):
                box.check_signup_rate('first')
            with self.assertRaises(MailboxError):
                box.check_signup_rate('first')
            box.check_signup_rate('other')
