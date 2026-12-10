from gdo.android.runtime import mailbox
from gdo.android.store import REQUEST_ID
from gdo.base.Application import Application
from gdo.base.Method import Method
from gdo.core.GDT_RestOfText import GDT_RestOfText
from gdo.core.GDT_String import GDT_String


class reply(Method):
    def gdo_user_permission(self):
        return 'owner'

    def gdo_method_hidden(self):
        return True

    def gdo_parameters(self):
        return [GDT_String('id').maxlen(32).not_null().positional(),
                GDT_RestOfText('text').maxlen(4000).not_null()]

    def gdo_execute(self):
        if (not Application.IS_DOG or Application.IS_HTTP
                or not self._env_server or self._env_server.gdo_val('serv_connector') != 'tcp'):
            return self.empty()
        mid = self.param_val('id')
        if REQUEST_ID.fullmatch(mid or ''):
            store, text = mailbox(), self.param_val('text')
            if store.complete(mid, text) or store.complete(mid, text, bridge=True):
                return self.empty('Android reply saved.')
        return self.empty('Android reply not saved: unknown, expired, or already completed request.')
