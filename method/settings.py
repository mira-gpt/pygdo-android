from copy import copy

from gdo.account.method.set_cli import SettingError, save_user_setting
from gdo.android.method.mailbox import mailbox
from gdo.android.runtime import android_account
from gdo.base.Application import Application
from gdo.base.ModuleLoader import ModuleLoader
from gdo.core.GDT_Bool import GDT_Bool
from gdo.core.GDT_Int import GDT_Int
from gdo.core.GDT_Select import GDT_Select
from gdo.core.GDT_String import GDT_String
from gdo.core.GDT_Text import GDT_Text
from gdo.core.GDT_UserSetting import GDT_UserSetting
from gdo.date.GDT_Date import GDT_Date
from gdo.language.GDO_Language import GDO_Language
from gdo.ui.GDT_Link import GDT_Link


def editable(field):
    return (isinstance(field, GDT_String) and not isinstance(field, GDT_Link)
            and field.is_writable() and not field.is_hidden() and not field.is_secret()
            and not field.is_disabled() and not field.is_multiple())


def fields():
    for module in ModuleLoader.instance().enabled():
        for field in module.gdo_user_settings():
            if not editable(field):
                continue
            registered = GDT_UserSetting.KNOWN.get(field.get_name())
            if type(field) is type(registered) and editable(registered):
                yield module, copy(field)


def describe(module, field, user):
    key = field.get_name()
    data = dict(module=module.render_name(), key=key, label=field.render_label() or key,
                value=user.get_setting_val(key) or '', kind='text')
    if field.has_tooltip():
        data['help'] = field.get_tooltip_text()
    if isinstance(field, GDT_Bool) and set(field.init_choices()) == {'0', '1'}:
        data['kind'] = 'bool'
    elif isinstance(field, GDT_Select):
        data.update(kind='select', choices=[
            [str(k), str(v.render_list() if isinstance(v, GDO_Language) else
                         v.render_name() if hasattr(v, 'render_name') else v)]
            for k, v in field.init_choices().items()])
    elif isinstance(field, GDT_Int):
        data.update(kind='integer', min=field._min, max=field._max)
    elif isinstance(field, GDT_Date):
        data['kind'] = 'date'
    return data


class settings(mailbox):
    def gdo_parameters(self):
        return [GDT_String('key'), GDT_Text('value').maxlen(8192)]

    def handle_device(self, store, token, method, env, headers):
        with store.db() as db:
            device = store.authenticate(db, token)
        identity = android_account(device['account'])
        user = identity[0].get_effective_user() if identity else None
        if not user or not user.is_member() or user.is_deleted():
            return self.respond('401 Unauthorized', {'error': 'invalid_device'})
        current = Application.CURRENT_USER.set(user)
        language = Application.set_lang_iso(user.get_lang_iso())
        try:
            if method == 'GET':
                return self.respond('200 OK', {'fields': [describe(m, f, user) for m, f in fields()]})
            key = self.param_val('key', False)
            value = self.param_val('value', False)
            for module, field in fields():
                if field.get_name() != key:
                    continue
                if value is None or len(value) > 8192:
                    break
                field.val(user.get_setting_val(key))
                if isinstance(field, GDT_Int):
                    try:
                        number = int(value)
                    except ValueError:
                        break
                    if ((field._min is not None and number < field._min)
                            or (field._max is not None and number > field._max)):
                        break
                if isinstance(field, GDT_Select) and value not in field.init_choices():
                    break
                try:
                    saved = save_user_setting(user, key, field, value)
                except SettingError:
                    break
                return self.respond('200 OK', {'key': key, 'value': saved or ''})
            return self.respond('400 Bad Request', {'error': 'invalid_setting'})
        finally:
            Application.reset_lang_iso(language)
            Application.CURRENT_USER.reset(current)
