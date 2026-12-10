import hashlib
import ipaddress
import secrets

from gdo.android.method.mailbox import mailbox as MailboxMethod
from gdo.android.runtime import android_account, mailbox
from gdo.android.store import MailboxError, TOKEN
from gdo.base.Application import Application
from gdo.base.Logger import Logger
from gdo.core.GDO_Server import GDO_Server
from gdo.login.connector_account import register_connector_account


class signup(MailboxMethod):
    def gdo_parameters(self):
        return []

    async def gdo_execute(self):
        if not Application.IS_HTTP:
            return self.empty()
        if not Application.is_tls():
            return self.respond('403 Forbidden', {'error': 'https_required'})
        if Application.get_request_method() != 'POST':
            return self.respond('405 Method Not Allowed', {'error': 'method_not_allowed'})
        env = Application.storage('environ', {}) or {}
        headers = env.get('headers') or {}
        auth = env.get('HTTP_AUTHORIZATION') or headers.get('authorization', '')
        if not auth:
            return self.respond('401 Unauthorized', {'error': 'missing_device_token'})
        token = auth[7:] if auth[:7].lower() == 'bearer ' else ''
        if not TOKEN.fullmatch(token):
            return self.respond('401 Unauthorized', {'error': 'invalid_signup'})
        client = env.get('client')
        try:
            remote = ipaddress.ip_address(env.get('REMOTE_ADDR') or (client[0] if client else ''))
        except ValueError:
            return self.respond('403 Forbidden', {'error': 'client_address_required'})
        if remote.version == 6 and remote.ipv4_mapped:
            remote = remote.ipv4_mapped
        peer = (str(remote) if remote.version == 4 else
                str(ipaddress.ip_network((remote, 64), strict=False)))
        store = mailbox()
        stage = 'rate_limit'
        try:
            store.check_signup_rate(hashlib.sha256(peer.encode('ascii')).hexdigest())
            stage = 'connector'
            server = GDO_Server.get_by_connector('android')
            if not server:
                return self.respond('503 Service Unavailable', {'error': 'android_unavailable'})
            digest = store.digest(token)
            db = Application.db()
            lock = 'android_signup_' + digest[:48]
            stage = 'lock'
            if not db.lock(lock, 0):
                return self.respond('409 Conflict', {'error': 'signup_in_progress'})
            try:
                stage = 'lookup_device'
                known = store.device_for_signup(digest)
                if known:
                    identity = android_account(known)
                    if not identity:
                        return self.respond('401 Unauthorized', {'error': 'invalid_device'})
                    return self.respond('200 OK', {'username': identity[0].get_name()})
                # Generate a new name. Never look up or bind an existing account by name.
                # The initial display name must fit GDT_UserName's 32 characters.
                name = 'android' + secrets.token_hex(12)
                stage = 'create_account'
                if server.get_user_by_name(name):
                    return self.respond('409 Conflict', {'error': 'signup_in_progress'})
                user = await register_connector_account(server, name, token)
                stage = 'save_device'
                store.approve(int(user.get_id()), digest, enrolled=True)
                return self.respond('201 Created', {'username': user.get_name()})
            finally:
                db.unlock(lock)
        except MailboxError as error:
            return self.respond(error.status, {'error': error.code})
        except Exception as error:
            Logger.warning(f'Android signup failed at {stage}: {type(error).__name__}')
            return self.respond('503 Service Unavailable', {'error': 'signup_unavailable'})
