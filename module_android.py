from gdo.base.GDO_Module import GDO_Module
from gdo.android.connector.Android import Android
from gdo.core.Connector import Connector
from gdo.core.GDO_Server import GDO_Server
from gdo.ui.GDT_Link import GDT_Link


class module_android(GDO_Module):
    def gdo_dependencies(self) -> list:
        return ['mira', 'file', 'user', 'login']

    def gdo_init_gdts(self):
        Connector.register(Android)

    def gdo_init_sidebar(self, page):
        page._right_bar.add_field(
            GDT_Link().href(self.href('apk')).text('link_android_download').icon('download'))

    async def gdo_install(self):
        if not GDO_Server.get_by_connector('android'):
            GDO_Server.blank({'serv_name': 'android', 'serv_connector': 'android', 'serv_trigger': '.'}).insert()
