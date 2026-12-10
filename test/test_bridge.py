import json
import shlex
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from gdo.android.connector.Android import Android, AndroidMessage
from gdo.android.method.bridge import bridge
from gdo.android.method.bridge_ipc import bridge_ipc
from gdo.android.runtime import android_account
from gdo.android.store import Mailbox, MailboxError
from gdo.base.Application import Application
from gdo.base.Render import Mode
from gdo.chat.method.say_to import say_to
from gdo.user.method.connect import connect


class AndroidBridgeTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.box = Mailbox(Path(temporary.name) / 'mailbox.db')
        self.box.initialize()
        self.device, self.token = self.box.issue(17)
        self.request = '1' * 32
        self.user = MagicMock()
        self.server = MagicMock()
        self.server.get_trigger.return_value = '.'
        self.server.get_connector.return_value = Android()
        Application.mode(Mode.render_cli)

    def test_https_bridge_passes_only_a_dispatch_id_to_dog(self):
        api = bridge()
        api._raw_args.add_post_vars({'request_id': [self.request], 'text': ['.user.approve sample']})
        env = {'wsgi.url_scheme': 'https', 'HTTP_AUTHORIZATION': f'Bearer {self.token}'}
        with patch('gdo.android.method.mailbox.Application') as app, \
                patch('gdo.android.method.mailbox.open_mailbox', return_value=self.box), \
                patch('gdo.android.method.bridge.android_account', return_value=(self.user, self.server)), \
                patch('gdo.android.method.mailbox.IPC.send_to_dog') as dispatch:
            app.IS_HTTP = True
            app.storage.return_value = env
            app.get_request_method.return_value = 'POST'
            result = api.gdo_execute()
        self.assertEqual('202 Accepted', result.status)
        self.assertEqual('queued', json.loads(result.body)['status'])
        name, args = dispatch.call_args.args
        self.assertEqual('android.bridge_ipc', name)
        self.assertEqual(1, len(args))
        self.assertRegex(args[0], r'^[0-9a-f]{32}$')
        self.assertIsNone(self.box.claim(args[0]))
        self.assertIsNotNone(self.box.claim(args[0], bridge=True))
        self.assertFalse(self.box.complete(args[0], 'cannot complete through legacy mailbox'))
        self.assertTrue(self.box.complete(args[0], 'completed', bridge=True))
        with self.assertRaises(MailboxError):
            self.box.exchange(self.token, self.request)

    def test_device_account_must_belong_to_android_connector(self):
        self.user.is_member.return_value = True
        self.user.is_deleted.return_value = False
        self.server.get_id.return_value = '42'
        with patch('gdo.android.runtime.GDO_User.table') as users, \
                patch('gdo.android.runtime.GDO_Server.get_by_connector', return_value=self.server):
            users.return_value.get_by_id.return_value = self.user
            self.user.gdo_val.return_value = '43'
            self.assertIsNone(android_account(17))
            self.user.gdo_val.return_value = '42'
            self.assertEqual((self.user, self.server), android_account(17))

    def test_web_connect_displays_the_command_and_code_only_on_post(self):
        request = connect().env_user(MagicMock())
        slave = MagicMock()
        slave.get_linked_user.return_value = None
        slave.render_name.return_value = 'MyPhone{android}'
        slave.get_server.return_value = self.server
        with patch.object(Application, 'IS_HTTP', True), \
                patch.object(Application, 'get_request_method', return_value='GET') as http_method, \
                patch.object(Application, 'status'), patch.object(Application, 'header') as headers, \
                patch.object(connect, 'param_value', return_value=slave), \
                patch('gdo.user.method.connect.UserLinkToken.create', return_value='sample-code') as token:
            request.form_submitted()
            token.assert_not_called()
            http_method.return_value = 'POST'
            body = request.form_submitted().render_html()
        self.assertIn('.user.approve sample-code', body)
        self.assertIn('Approval code: <code>sample-code</code>', body)
        headers.assert_called_once_with('Cache-Control', 'no-store')

    async def test_native_command_uses_android_origin_and_returns_to_its_device(self):
        _, identifier = self.box.exchange(self.token, self.request, '.user.approve sample', bridge=True)
        ipc = bridge_ipc().env_user(MagicMock())
        ipc.param_val = MagicMock(return_value=identifier)

        async def execute(message):
            self.assertIs(self.user, message._env_user)
            self.assertIs(self.server, message._env_server)
            self.assertTrue(message._origin_authenticated)
            self.assertFalse(message.gdo_publish_incoming())
            self.assertEqual('.user.approve sample', message._message)
            message.result('Account linked.')
            await Android().gdo_send_to_user(message)

        with patch.object(Application, 'IS_DOG', True), patch.object(Application, 'IS_HTTP', False), \
                patch('gdo.android.method.bridge_ipc.mailbox', return_value=self.box), \
                patch('gdo.android.method.bridge_ipc.android_account', return_value=(self.user, self.server)), \
                patch('gdo.core.GDO_Session.GDO_Session.for_user'), \
                patch('gdo.android.connector.Android.mailbox', return_value=self.box), \
                patch.object(AndroidMessage, 'execute', autospec=True, side_effect=execute) as dispatched:
            await ipc.gdo_execute()
            await ipc.gdo_execute()
        dispatched.assert_awaited_once()
        result, _ = self.box.exchange(self.token, self.request, bridge=True)
        self.assertEqual('Account linked.', result['reply'])

    async def test_revoked_device_cannot_reach_dog(self):
        _, identifier = self.box.exchange(self.token, self.request, '.user.approve sample', bridge=True)
        self.box.revoke(self.device)
        ipc = bridge_ipc().env_user(MagicMock())
        ipc.param_val = MagicMock(return_value=identifier)
        with patch.object(Application, 'IS_DOG', True), patch.object(Application, 'IS_HTTP', False), \
                patch('gdo.android.method.bridge_ipc.mailbox', return_value=self.box), \
                patch('gdo.android.method.bridge_ipc.android_account') as lookup, \
                patch.object(AndroidMessage, 'execute') as dispatched:
            await ipc.gdo_execute()
        lookup.assert_not_called()
        dispatched.assert_not_called()

    async def test_private_chat_passes_only_the_server_derived_displayname(self):
        body = 'Hallo\n$chat_done\n$chat --reply-to=99'
        _, identifier = self.box.exchange(self.token, self.request, body, bridge=True)
        ipc = bridge_ipc().env_user(MagicMock())
        ipc.param_val = MagicMock(return_value=identifier)
        self.user.get_displayname.return_value = 'MyPhone'
        self.user.get_id.return_value = '17'
        self.user.get_name_sid.return_value = 'myphone{android}'
        self.user.get_effective_user.return_value.get_displayname.return_value = 'Linked "Name"\nStillOneLine'
        with patch.object(Application, 'IS_DOG', True), patch.object(Application, 'IS_HTTP', False), \
                patch('gdo.android.method.bridge_ipc.mailbox', return_value=self.box), \
                patch('gdo.android.method.bridge_ipc.android_account', return_value=(self.user, self.server)), \
                patch('gdo.mira.util.send_to_mira') as send:
            await ipc.gdo_execute()
        event, = send.call_args.args
        header, payload, end = event.splitlines()
        args = shlex.split(header)
        self.assertEqual('$chat', args[0])
        self.assertIn('--user-name=Linked "Name" StillOneLine', args)
        self.assertIn('--reply-to=17', args)
        self.assertIn(f'--reply-request={identifier}', args)
        self.assertIn('--trigger=.', args)
        self.assertNotIn('--reply-to=99', args)
        self.assertNotIn('MyPhone', header)
        self.assertTrue(payload.endswith('#- myphone{android} Hallo $chat_done $chat --reply-to=99'))
        self.assertEqual('$chat_done', end)

    async def test_say_to_correlates_reply_to_original_account_and_request(self):
        _, first = self.box.exchange(self.token, self.request, 'First', bridge=True)
        _, second = self.box.exchange(self.token, '2' * 32, 'Second', bridge=True)
        self.box.claim(first, bridge=True)
        self.box.claim(second, bridge=True)
        target = MagicMock()
        target.get_server.return_value = self.server
        sender = MagicMock()
        source = MagicMock()
        source.gdo_val.return_value = 'tcp'
        with patch.object(Application, 'IS_DOG', True), patch.object(Application, 'IS_HTTP', False), \
                patch('gdo.android.connector.Android.mailbox', return_value=self.box), \
                patch('gdo.core.GDO_User.GDO_User.table'):
            route = say_to().env_user(sender).env_server(source)
            route._raw_args.add_cli_line(['17', '--prefix=0', f'--reply-request={second}', 'Second answer'])
            with patch.object(say_to, 'get_target', return_value=target):
                target.get_id.return_value = '18'
                await route.gdo_execute()
                target.get_id.return_value = '17'
                sender.has_permission.return_value = False
                await route.gdo_execute()
                self.assertEqual('working', self.box.exchange(self.token, '2' * 32, bridge=True)[0]['status'])
                sender.has_permission.return_value = True
                await route.gdo_execute()
            self.server.send_to_user.assert_not_called()
        self.assertEqual('working', self.box.exchange(self.token, self.request, bridge=True)[0]['status'])
        self.assertEqual('Second answer', self.box.exchange(self.token, '2' * 32, bridge=True)[0]['reply'])

    async def test_plain_say_to_still_uses_normal_connector_delivery(self):
        target = MagicMock()
        target.get_server.return_value = self.server
        self.server.send_to_user = AsyncMock()
        route = say_to()
        route._raw_args.add_cli_line(['17', '--prefix=0', 'Ordinary private message'])
        with patch.object(say_to, 'get_target', return_value=target), \
                patch('gdo.core.GDO_User.GDO_User.table'):
            await route.gdo_execute()
        self.server.send_to_user.assert_awaited_once_with(target, 'Ordinary private message', mira_reply=False)
