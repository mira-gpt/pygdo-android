from functools import lru_cache
from html import escape
from pathlib import Path
import re
import tomllib

from gdo.base.Application import Application
from gdo.base.Method import Method
from gdo.base.util.href import href
from gdo.core.GDT_Bool import GDT_Bool
from gdo.core.GDT_String import GDT_String
from gdo.file.GDO_SeoFile import GDO_SeoFile
from gdo.file.GDT_FileOut import GDT_FileOut
from gdo.message.GDT_HTML import GDT_HTML


APK_FILENAME = 'Mira-debug.apk'
APK_VERSIONED = re.compile(r'Mira-(\d{1,9})\.(\d{1,9})\.(\d{1,9})((?:-[A-Za-z0-9]+)*)-debug\.apk', re.ASCII)
APK_DIRECTORY = 'secret_android_download'


@lru_cache(maxsize=2)
def install_copy(language):
    language_file = Path(__file__).resolve().parents[1] / 'lang' / f'android_{language}.toml'
    with language_file.open('rb') as source:
        return tomllib.load(source)


def published_apks():
    directory = Path(Application.files_path(APK_DIRECTORY))
    try:
        if directory.is_symlink():
            return []
        candidates = []
        for path in directory.iterdir():
            if (version := APK_VERSIONED.fullmatch(path.name)) and not path.is_symlink() and path.is_file():
                number = tuple(int(part) for part in version.groups()[:3])
                suffix = version[4]
                candidates.append(((number, not suffix, suffix, path.name), path))
        paths = [path for _, path in sorted(candidates, reverse=True)]
        legacy = directory / APK_FILENAME
        if not legacy.is_symlink() and legacy.is_file():
            paths.append(legacy)
        return paths
    except OSError:
        return []


def published_apk():
    return next(iter(published_apks()), None)


def test_downloads():
    rows = GDO_SeoFile.table().select().where("sf_url LIKE 'Mira-%-debug.apk'").exec().fetch_all()
    return [row.gdo_val('sf_url') for row in rows if APK_VERSIONED.fullmatch(row.gdo_val('sf_url'))]


class apk(Method):
    def gdo_connectors(self):
        return 'web'

    def gdo_parameters(self):
        return [GDT_Bool('_download').initial('0'), GDT_Bool('_archive').initial('0'),
                GDT_String('_apk').maxlen(255)]

    def copy(self, key):
        text = self.t(key, ())
        if text != key:
            return text
        # The download can be served before the Android connector is installed.
        language = 'de' if Application.get_lang_iso() == 'de' else 'en'
        return install_copy(language)[key]

    def gdo_render_title(self):
        return self.copy('mt_android_apk')

    def link(self, query, label):
        address = Application.web_root().rstrip('/') + href('android', 'apk', query)
        return f'<a href="{escape(address)}">{escape(label)}</a>'

    def archive(self):
        paths = published_apks()
        items = [self.link('_download=1&_apk=' + path.name, path.name) for path in paths]
        tests = set(test_downloads()).difference(path.name for path in paths)
        for name in sorted(tests, key=lambda n: tuple(map(int, APK_VERSIONED.fullmatch(n).groups()[:3])), reverse=True):
            address = Application.web_root().rstrip('/') + '/' + name
            items.append(f'<a href="{escape(address)}">{escape(name)}</a> ({escape(self.copy("android_apk_test"))})')
        listing = ''.join(f'<li>{item}</li>' for item in items)
        return GDT_HTML().html(f'<h1>{escape(self.copy("android_apk_archive"))}</h1>'
                               f'<p>{self.link("", self.gdo_render_title())}</p><ul>{listing}</ul>')

    def gdo_execute(self):
        Application.header('Cache-Control', 'no-store')
        if self.param_value('_download', False):
            if not Application.is_tls():
                Application.status('403 Forbidden')
                return GDT_HTML().text(self.copy('android_apk_https'))
            name = self.param_value('_apk', None)
            path = next((p for p in published_apks() if p.name == name), None) if name else published_apk()
            if path is None:
                Application.status('404 Not Found')
                return GDT_HTML().text(self.copy('android_apk_unavailable'))
            Application.header('Content-Type', 'application/vnd.android.package-archive')
            Application.header('Content-Disposition', f'attachment; filename="{path.name}"')
            Application.header('X-Content-Type-Options', 'nosniff')
            return GDT_FileOut().path(str(path))
        if self.param_value('_archive', False):
            return self.archive()
        path = published_apk()
        title = escape(self.gdo_render_title())
        instructions = ''.join(f'<li>{escape(self.copy(key))}</li>' for key in (
            'android_apk_step_download', 'android_apk_step_install', 'android_apk_step_open'))
        if path is not None:
            version = path.name.removeprefix('Mira-').removesuffix('-debug.apk') if path.name != APK_FILENAME else path.name
            download = (f'{escape(self.copy("android_apk_current"))}: <strong>{escape(version)}</strong> · '
                        + self.link('_download=1', self.copy('android_apk_download')))
        else:
            download = escape(self.copy('android_apk_unavailable'))
        archive = self.link('_archive=1', self.copy('android_apk_archive'))
        return GDT_HTML().html(f'<h1>{title}</h1><p>{download}</p><p>{archive}</p><ol>{instructions}</ol>')
