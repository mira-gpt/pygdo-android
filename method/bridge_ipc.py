import asyncio
import re

from gdo.android.connector.Android import AndroidMessage
from gdo.android.runtime import android_account, mailbox
from gdo.android.store import REQUEST_ID
from gdo.base.Application import Application
from gdo.base.Logger import Logger
from gdo.base.Method import Method
from gdo.base.Render import Mode
from gdo.core.GDT_String import GDT_String
from gdo.date.Time import Time


def private_chat_event(user, server, dispatch_id, text):
    from gdo.mira.module_mira import module_mira
    clean = re.sub(r'[\x00-\x1f\x7f-\x9f\u2028\u2029]+', ' ', text).strip()
    display = user.get_effective_user().get_displayname() or user.get_displayname()
    record = f'{Time.get_date()} #- {user.get_name_sid()} {clean}'
    return module_mira.chat_event(None, record, user, private_display_name=display,
                                  private_trigger=server.get_trigger(), reply_request=dispatch_id)


class bridge_ipc(Method):
    @classmethod
    def gdo_trigger(cls):
        return ''

    def gdo_method_hidden(self):
        return True

    def gdo_transactional(self):
        return False

    def gdo_parameters(self):
        return [GDT_String('id').maxlen(32).not_null().positional()]

    async def gdo_execute(self):
        if not (Application.IS_DOG and not Application.IS_HTTP and self._env_user.is_system()):
            return self.empty()
        dispatch_id = self.param_val('id')
        if not REQUEST_ID.fullmatch(dispatch_id or ''):
            return self.empty()
        store = mailbox()
        if not (row := store.claim(dispatch_id, bridge=True)):
            return self.empty()
        try:
            if not (identity := android_account(row['account'])):
                store.fail(dispatch_id, bridge=True)
                return self.empty()
            user, server = identity
            text = row['text']
            if text.startswith(server.get_trigger()) or AndroidMessage.is_trigger_query(text):
                message = AndroidMessage(text, Mode.render_txt)
                message.android_dispatch_id = dispatch_id
                message.android_teapot = row['android_teapot']
                message.env_user(user, True).env_server(server).origin_authentication(True)
                await asyncio.create_task(message.execute())
                store.complete(dispatch_id, 'Dog did not return a response.', bridge=True)
            else:
                from gdo.mira.util import send_to_mira
                send_to_mira(private_chat_event(user, server, dispatch_id, text), interrupt=False)
        except Exception:
            store.fail(dispatch_id, bridge=True)
            Logger.warning('Android bridge delivery failed')
        return self.empty()
