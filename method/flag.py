from gdo.android.connector.Android import AndroidMessage
from gdo.base.Method import Method
from gdo.message.GDT_HTML import GDT_HTML


class flag(Method):
    def gdo_connectors(self):
        return 'android'

    def gdo_needs_authentication(self):
        return True

    def gdo_in_channels(self):
        return False

    def gdo_execute(self):
        if not self.allows_connector():
            return self.err('err_method_connector_not_supported')
        message = getattr(self, '_message', None)
        if (not isinstance(message, AndroidMessage) or message._origin_authenticated is not True
                or not getattr(message, 'android_dispatch_id', None) or self._env_channel is not None
                or not self._env_user.is_authenticated()):
            return self.err('err_android_flag_bridge')
        if message.android_teapot:
            return GDT_HTML().text('Meh... pandroid on android is skiddie')
        origin = self._env_reply_to
        if not origin or str(origin.get_id()) == str(self._env_user.get_id()):
            return self.err('err_android_flag_link')
        try:
            from gdo.mira_challs.PandroidToken import pandroid_token
            token = pandroid_token(self._env_user)
        except (ImportError, OSError, ValueError):
            return self.err('err_android_flag_unavailable')
        return GDT_HTML().text(token)
