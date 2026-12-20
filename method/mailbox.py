import sqlite3

from gdo.android.runtime import active_account, mailbox as open_mailbox
from gdo.android.store import MailboxError
from gdo.base.Application import Application
from gdo.base.GDT_RawResponse import GDT_RawResponse
from gdo.base.IPC import IPC
from gdo.base.Logger import Logger
from gdo.base.Method import Method
from gdo.core.GDT_String import GDT_String
from gdo.core.GDT_Text import GDT_Text


class mailbox(Method):
    BRIDGE = False
    IPC_METHOD = 'android.ipc_deliver'
    @staticmethod
    def account_allowed(account):
        return active_account(account)

    @classmethod
    def gdo_trigger(cls):
        return ''

    def gdo_method_hidden(self):
        return True

    def gdo_transactional(self):
        return False

    def gdo_parameters(self):
        return [GDT_String('request_id').maxlen(32), GDT_Text('text').maxlen(2000)]

    def respond(self, status, payload):
        Application.header('Cache-Control', 'no-store')
        return GDT_RawResponse.json(payload, status=status)

    def gdo_execute(self):
        if not Application.IS_HTTP:
            return self.empty()
        env = Application.storage('environ', {}) or {}
        scheme = env.get('REQUEST_SCHEME') or env.get('wsgi.url_scheme') or env.get('scheme')
        if scheme != 'https':
            return self.respond('403 Forbidden', {'error': 'https_required'})
        method = Application.get_request_method()
        if method not in ('GET', 'POST'):
            return self.respond('405 Method Not Allowed', {'error': 'method_not_allowed'})
        headers = env.get('headers') or {}
        auth = env.get('HTTP_AUTHORIZATION') or headers.get('authorization', '')
        token = auth[7:] if auth[:7].lower() == 'bearer ' else None
        if not token:
            return self.respond('401 Unauthorized', {'error': 'invalid_device'})
        try:
            return self.handle_device(open_mailbox(), token, method, env, headers)
        except MailboxError as error:
            return self.respond(error.status, {'error': error.code})
        except sqlite3.Error:
            Logger.warning('Android mailbox is unavailable')
            return self.respond('503 Service Unavailable', {'error': 'mailbox_unavailable'})

    def handle_device(self, store, token, method, env, headers):
        text = (self.param_val('text', False) or '') if method == 'POST' else None
        # A client-supplied marker used only by the pandroid puzzle, never for auth.
        teapot = self.BRIDGE and method == 'POST' and ('HTTP_X_HTTP_TEAPOT_TEMP_C' in env or
                  any(key.lower() == 'x-http-teapot-temp-c' for key in headers))
        result, dispatch_id = store.exchange(token, self.param_val('request_id', False), text,
                                             self.account_allowed, bridge=self.BRIDGE, teapot=teapot)
        if dispatch_id:
            # Only a server-generated ID crosses into Dog, never input text or credentials.
            try:
                IPC.send_to_dog(self.IPC_METHOD, [dispatch_id])
            except Exception:
                Logger.warning('Android message could not be queued to Dog')
                store.fail(dispatch_id, bridge=self.BRIDGE)
                return self.respond('503 Service Unavailable', {'error': 'dog_unavailable'})
        return self.respond('202 Accepted' if dispatch_id else '200 OK', result)
