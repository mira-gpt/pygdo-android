import unittest
from unittest.mock import patch

from gdo.android.connector.Android import Android
from gdo.android.module_android import module_android


class AndroidInstallTest(unittest.IsolatedAsyncioTestCase):
    async def test_install_creates_android_server_only_if_missing(self):
        module = module_android()
        with patch('gdo.android.module_android.GDO_Server.get_by_connector') as lookup, \
                patch('gdo.android.module_android.GDO_Server.blank') as blank:
            lookup.side_effect = [None, blank.return_value]
            await module.gdo_install()
            await module.gdo_install()
        self.assertEqual([('android',), ('android',)], [call.args for call in lookup.call_args_list])
        blank.assert_called_once_with({
            'serv_name': 'android',
            'serv_connector': 'android',
            'serv_trigger': '.',
        })
        blank.return_value.insert.assert_called_once_with()

    def test_android_is_registered_as_a_text_connector(self):
        with patch('gdo.android.module_android.Connector.register') as register:
            module_android().gdo_init_gdts()
        register.assert_called_once_with(Android)
        self.assertTrue(Android().gdo_allow_user_displayname())
