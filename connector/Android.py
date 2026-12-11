from gdo.android.runtime import mailbox
from gdo.base.Message import Message
from gdo.core.Connector import Connector


class AndroidMessage(Message):
    android_teapot = False

    def gdo_publish_incoming(self):
        return False

    async def deliver(self, with_events=True, with_prefix=True):
        await super().deliver(with_events=False, with_prefix=with_prefix)


class Android(Connector):
    def gdo_allow_user_displayname(self) -> bool:
        return True

    def gdo_send_correlated_reply(self, user, request, message) -> bool:
        return mailbox().complete(request, message, bridge=True, account=int(user.get_id()))

    async def gdo_send_to_user(self, msg, notice=False):
        if isinstance(msg, AndroidMessage) and (dispatch_id := getattr(msg, 'android_dispatch_id', None)):
            mailbox().complete(dispatch_id, msg._result, bridge=True)
