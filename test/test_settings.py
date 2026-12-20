import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from gdo.android.method.settings import settings
from gdo.android.store import Mailbox
from gdo.base.Application import Application
from gdo.base.Render import Mode
from gdo.core.GDT_Bool import GDT_Bool
from gdo.core.GDT_Int import GDT_Int
from gdo.core.GDT_String import GDT_String
from gdo.core.GDT_UserSetting import GDT_UserSetting


class AndroidSettingsTest(unittest.TestCase):
    def setUp(self):
        Application.mode(Mode.render_cli)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Mailbox(Path(tmp.name) / 'device.db')
        self.store.initialize()
        self.device, self.token = self.store.issue(17)
        self.origin = Mock()
        self.user = self.origin.get_effective_user.return_value
        self.user.is_deleted.return_value = False
        self.user.get_lang_iso.return_value = 'en'
        self.user.get_setting_val.return_value = '1'
        mod = Mock()
        mod.render_name.return_value = 'Test'
        fields = [GDT_Bool('alerts').not_null().label_raw('Alerts'),
                  GDT_Int('digits').min(0).max(9),
                  GDT_String('password').secret(), GDT_String('internal').hidden(),
                  GDT_String('readonly').writable(False)]
        mod.gdo_user_settings.return_value = fields
        known = {f.get_name(): f for f in fields}
        known['config'] = GDT_String('config')
        for p in (patch.dict(GDT_UserSetting.KNOWN, known),
                  patch('gdo.android.method.settings.ModuleLoader.instance', return_value=Mock(enabled=lambda: [mod])),
                  patch('gdo.android.method.settings.android_account', return_value=(self.origin, None)),
                  patch('gdo.android.method.mailbox.open_mailbox', return_value=self.store)):
            p.start()
            self.addCleanup(p.stop)

    def call(self, **args):
        api = settings()
        api._raw_args.add_post_vars({k: [v] for k, v in args.items()})
        env = {'wsgi.url_scheme': 'https', 'HTTP_AUTHORIZATION': 'Bearer ' + self.token}
        with patch('gdo.android.method.mailbox.Application') as app:
            app.storage.return_value = env
            app.get_request_method.return_value = 'POST' if args else 'GET'
            return api.gdo_execute()

    def test_schema(self):
        data = json.loads(self.call().body)
        self.assertEqual([('alerts', 'bool', '1'), ('digits', 'integer', '1')], [
            (f['key'], f['kind'], f['value']) for f in data['fields']])
        self.user.save_setting.assert_not_called()

    def test_effective_account(self):
        self.assertEqual('200 OK', self.call(key='alerts', value='0', user='999').status)
        self.user.save_setting.assert_called_once_with('alerts', '0')
        self.origin.save_setting.assert_not_called()

    def test_reject_unlisted_and_bad_values(self):
        for value in ('-1', '10', 'bad'):
            self.assertEqual('400 Bad Request', self.call(key='digits', value=value).status)
        for key in ('config', 'password', 'internal', 'readonly', 'missing', 'alerts'):
            self.assertEqual('400 Bad Request', self.call(key=key, value='bogus').status)
        self.user.save_setting.assert_not_called()

    def test_revoked(self):
        self.store.revoke(self.device)
        self.assertEqual('401 Unauthorized', self.call().status)
