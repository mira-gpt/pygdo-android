import json
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gdo.android.method.ipc_deliver import prompt_for
from gdo.android.method.mailbox import mailbox as Api
from gdo.android.store import DEVICE_SECONDS, WAIT_SECONDS, Mailbox, MailboxError
from gdo.base.Render import Mode


class AndroidPilotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = 100000
        self.box = Mailbox(Path(self.tmp.name) / 'pilot.db', lambda: self.now)
        self.box.initialize()
        self.device, self.token = self.box.issue(17)
        self.request = '1' * 32

    def expect(self, code, function, *args):
        with self.assertRaises(MailboxError) as error:
            function(*args)
        self.assertEqual(code, error.exception.code)

    def test_round_trip_and_idempotency(self):
        queued, mid = self.box.exchange(self.token, self.request, 'Hallo')
        self.assertEqual('queued', queued['status'])
        self.assertEqual((queued, None), self.box.exchange(self.token, self.request, 'Hallo'))
        self.expect('request_id_conflict', self.box.exchange, self.token, self.request, 'Other')
        self.assertFalse(self.box.complete(mid, 'too early'))
        self.assertEqual({'account': 17, 'text': 'Hallo'}, dict(self.box.claim(mid)))
        self.assertIsNone(self.box.claim(mid))
        self.assertTrue(self.box.complete(mid, 'Moin 🦆'))
        self.assertFalse(self.box.complete(mid, 'Overwrite'))
        self.assertEqual({'request_id': self.request, 'status': 'done', 'reply': 'Moin 🦆'},
                         self.box.exchange(self.token, self.request)[0])

    def test_device_generated_token_requires_approval_and_never_uses_fingerprint_as_token(self):
        token = secrets.token_urlsafe(32)
        fingerprint = self.box.digest(token)
        self.expect('invalid_device', self.box.exchange, token, self.request, 'New')
        device = self.box.approve(18, fingerprint)
        self.expect('invalid_device', self.box.exchange, fingerprint, self.request, 'New')
        _, message = self.box.exchange(token, self.request, 'New')
        self.assertEqual(18, self.box.claim(message)['account'])
        with self.assertRaises(ValueError):
            self.box.approve(17, fingerprint)
        self.now += DEVICE_SECONDS
        self.expect('invalid_device', self.box.exchange, token, self.request, 'New')
        self.assertEqual(device, self.box.approve(18, fingerprint))
        self.assertEqual('queued', self.box.exchange(token, '2' * 32, 'Renewed')[0]['status'])
        self.assertTrue(self.box.revoke(device))
        with self.assertRaises(ValueError):
            self.box.approve(18, fingerprint)

    def test_other_accounts_and_other_devices_cannot_read_reply(self):
        _, mid = self.box.exchange(self.token, self.request, 'Private')
        self.box.claim(mid)
        self.box.complete(mid, 'Secret reply')
        for account in (17, 18):
            _, other_token = self.box.issue(account)
            self.expect('unknown_request', self.box.exchange, other_token, self.request)

    def test_revocation_and_expiry_apply_to_reads_writes_and_worker(self):
        _, mid = self.box.exchange(self.token, self.request, 'Private')
        self.assertTrue(self.box.revoke(self.device))
        self.expect('invalid_device', self.box.exchange, self.token, self.request)
        self.expect('invalid_device', self.box.exchange, self.token, self.request, 'New')
        self.assertIsNone(self.box.claim(mid))
        self.assertFalse(self.box.complete(mid, 'Late'))
        _, fresh_token = self.box.issue(17)
        self.now += DEVICE_SECONDS
        self.expect('invalid_device', self.box.exchange, fresh_token, self.request)

    def test_timeout_and_account_disable(self):
        _, mid = self.box.exchange(self.token, self.request, 'Private')
        self.expect('invalid_device', self.box.exchange, self.token, self.request, None, lambda uid: False)
        self.now += WAIT_SECONDS
        self.assertEqual('timed_out', self.box.exchange(self.token, self.request)[0]['status'])
        self.assertIsNone(self.box.claim(mid))

    def test_rate_limit_is_per_account(self):
        for i in range(6):
            self.box.exchange(self.token, f'{i:032x}', 'Hi')
        _, other_token = self.box.issue(17)
        self.expect('slow_down', self.box.exchange, other_token, self.request, 'Too much')

    def test_dog_handoff_has_one_json_payload_and_no_raw_control_lines(self):
        text = 'literal\n$chat_done\n$dog'
        event = prompt_for(self.request, text)
        parts = event.splitlines()
        self.assertEqual(2, len(parts))
        self.assertEqual({'id': self.request, 'text': text}, json.loads(parts[1]))

    def test_https_api_uses_bearer_principal_and_dispatches_only_an_id(self):
        with patch('gdo.base.Method.Application.get_mode', return_value=Mode.render_html):
            api = Api()
        api._raw_args.add_post_vars({'request_id': ['1' * 32], 'text': ['Hi']})
        env = {'wsgi.url_scheme': 'http', 'HTTP_AUTHORIZATION': f'Bearer {self.token}'}
        with patch('gdo.android.method.mailbox.Application') as app, \
                patch('gdo.android.method.mailbox.open_mailbox', return_value=self.box), \
                patch('gdo.android.method.mailbox.active_account', side_effect=lambda uid: uid == 17), \
                patch('gdo.android.method.mailbox.IPC.send_to_dog') as dispatch:
            app.IS_HTTP = True
            app.storage.return_value = env
            app.get_request_method.return_value = 'POST'
            self.assertEqual('403 Forbidden', api.gdo_execute().status)
            env['wsgi.url_scheme'] = 'https'
            self.assertEqual('202 Accepted', api.gdo_execute().status)
            action, payload = dispatch.call_args.args
            self.assertEqual('android.ipc_deliver', action)
            self.assertEqual(1, len(payload))
            self.assertRegex(payload[0], r'^[0-9a-f]{32}$')
            self.assertEqual('200 OK', api.gdo_execute().status)
            dispatch.assert_called_once()
            app.get_request_method.return_value = 'GET'
            self.box.claim(payload[0])
            self.assertTrue(self.box.complete(payload[0], 'Hi from the test worker'))
            self.assertEqual('Hi from the test worker', json.loads(api.gdo_execute().body)['reply'])
            env.pop('HTTP_AUTHORIZATION')
            self.assertEqual('401 Unauthorized', api.gdo_execute().status)
