import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, Mock, patch

from gdo.android.connector.Android import Android, AndroidMessage
from gdo.android.method.bridge import bridge
from gdo.android.method.bridge_ipc import bridge_ipc
from gdo.android.method.flag import flag
from gdo.android.store import Mailbox
from gdo.base.Application import Application
from gdo.mira_challs.GDO_Challenge import GDO_Challenge


class PandroidBridgeTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.box = Mailbox(Path(temp.name) / 'mailbox.db')
        self.box.initialize()
        _, self.bearer = self.box.issue(17)
        self.origin = Mock(get_id=Mock(return_value='17'))
        self.user = Mock(get_id=Mock(return_value='42'), is_authenticated=Mock(return_value=True))
        self.user.get_effective_user.return_value = self.user
        self.server = Mock()
        self.server.get_trigger.return_value = '.'
        self.server.get_connector.return_value = Android()
        self.key = Path(temp.name) / 'pandroid.key'
        self.key.write_bytes(b'02' * 32)
        config = patch.dict('os.environ', {'PYGDO_PANDROID_SECRET_PATH': str(self.key)})
        config.start()
        self.addCleanup(config.stop)

    def submit(self, request, headers):
        endpoint = bridge()
        endpoint._raw_args.add_post_vars({'request_id': [request], 'text': ['.android.flag']})
        env = {'wsgi.url_scheme': 'https', 'HTTP_AUTHORIZATION': f'Bearer {self.bearer}', **headers}
        with patch('gdo.android.method.mailbox.Application') as app, \
                patch('gdo.android.method.mailbox.open_mailbox', return_value=self.box), \
                patch('gdo.android.method.bridge.android_account', return_value=(self.origin, self.server)), \
                patch('gdo.android.method.mailbox.IPC.send_to_dog') as dispatch:
            app.IS_HTTP = True
            app.storage.return_value = env
            app.get_request_method.return_value = 'POST'
            response = endpoint.gdo_execute()
        if response.status == '202 Accepted':
            dispatch.assert_called_once()
            return dispatch.call_args.args[1][0]
        self.assertEqual('queued', json.loads(response.body)['status'])
        dispatch.assert_not_called()
        return None

    async def dispatch(self, dispatch_id):
        ipc = bridge_ipc().env_user(MagicMock())
        ipc.param_val = Mock(return_value=dispatch_id)

        async def execute(message):
            command = flag().env_user(self.user).env_server(self.server).env_reply_to(self.origin)
            command._message = message
            message.result(command.gdo_execute().render_txt())
            await Android().gdo_send_to_user(message)

        with patch.object(Application, 'IS_DOG', True), patch.object(Application, 'IS_HTTP', False), \
                patch('gdo.android.method.bridge_ipc.mailbox', return_value=self.box), \
                patch('gdo.android.method.bridge_ipc.android_account', return_value=(self.origin, self.server)), \
                patch('gdo.core.GDO_Session.GDO_Session.for_user'), \
                patch('gdo.android.connector.Android.mailbox', return_value=self.box), \
                patch.object(AndroidMessage, 'execute', autospec=True, side_effect=execute):
            await ipc.gdo_execute()

    async def test_only_the_license_header_on_the_original_post_marks_the_app(self):
        cases = [
            ({'HTTP_X_HTTP_TEAPOT_TEMP_C': '100°C'}, True),
            ({'headers': {'X-HTTP-TEAPOT-TEMP-C': '100'}}, True),
            ({'HTTP_X_TEAPOT_TEMP': '100°C'}, False),
            ({}, False),
        ]
        challenge = GDO_Challenge.load_challenge('pandroid')
        self.assertEqual('pandroid', challenge.install_values()['chall_name'])
        for i, (headers, marked) in enumerate(cases, 1):
            request = f'{i:032x}'
            identifier = self.submit(request, headers)
            self.assertIsNotNone(identifier)
            # Retrying with a different header cannot change the originally accepted request.
            self.assertIsNone(self.submit(request, {} if marked else {'HTTP_X_HTTP_TEAPOT_TEMP_C': '100°C'}))
            await self.dispatch(identifier)
            result, _ = self.box.exchange(self.bearer, request, bridge=True)
            if marked:
                self.assertEqual('Meh... pandroid on android is skiddie', result['reply'])
            else:
                self.assertTrue(challenge.check_answer_for_user(result['reply'], self.user))
                other = Mock()
                other.get_effective_user.return_value.get_id.return_value = '43'
                self.assertFalse(challenge.check_answer_for_user(result['reply'], other))

    def test_command_needs_a_real_bridge_message(self):
        command = flag().env_user(self.user).env_server(self.server)
        command.err = Mock()
        command.gdo_execute()
        command.err.assert_called_once_with('err_android_flag_bridge')
