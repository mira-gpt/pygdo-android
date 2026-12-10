from gdo.android.method.mailbox import mailbox
from gdo.android.runtime import android_account


class bridge(mailbox):
    BRIDGE = True
    IPC_METHOD = 'android.bridge_ipc'

    @staticmethod
    def account_allowed(account):
        return android_account(account) is not None
