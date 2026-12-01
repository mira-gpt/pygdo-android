from gdo.base.Application import Application
from gdo.core.GDO_User import GDO_User

from gdo.android.store import Mailbox


def mailbox():
    return Mailbox(Application.file_path('protected/android-mailbox.sqlite3'))


def active_account(user_id):
    user = GDO_User.table().get_by_id(str(user_id))
    return bool(user and user.is_member() and not user.is_deleted())
