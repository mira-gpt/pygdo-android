import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from gdo.android.method.apk import APK_FILENAME, apk, published_apk
from gdo.android.module_android import module_android
from gdo.base.Application import Application
from gdo.base.Render import Mode


class AndroidApkTest(unittest.TestCase):
    def setUp(self):
        Application.mode(Mode.render_cli)
        patcher = patch.object(apk, 't', side_effect=lambda key, args: key)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_install_page_links_to_download_only_when_present(self):
        with patch.object(apk, 'param_value', return_value=False), \
                patch('gdo.android.method.apk.published_apk', return_value=Path('Mira-0.14.0-pilot-debug.apk')) as artifact, \
                patch.object(Application, 'header'), \
                patch.object(Application, 'get_lang_iso', return_value='en'), \
                patch.object(Application, 'web_root', return_value='/demo/'):
            html = apk().gdo_execute().render_html()
            self.assertIn('/demo/android.apk.html?_download=1', html)
            self.assertIn('Current release: <strong>0.14.0-pilot</strong>', html)
            self.assertIn('/demo/android.apk.html?_archive=1', html)
            self.assertIn('Open the downloaded file.', html)
            artifact.return_value = None
            html = apk().gdo_execute().render_html()
            self.assertNotIn('_download=1', html)
            self.assertIn('No Android pilot APK is available yet.', html)

    def test_sidebar_uses_the_right_menu_and_links_to_install_page(self):
        page = MagicMock()
        with patch.object(Application, 'get_lang_iso', return_value='en'):
            module_android().gdo_init_sidebar(page)
        link, = page._right_bar.add_field.call_args.args
        self.assertIn('/android.apk.html', link.get_href())
        page._left_bar.add_field.assert_not_called()

    def test_archive_and_named_download(self):
        params = {'_archive': True}
        with tempfile.TemporaryDirectory() as temporary, \
                patch.object(apk, 'param_value', side_effect=params.get), \
                patch.object(Application, 'files_path', return_value=temporary), \
                patch.object(Application, 'web_root', return_value='/demo/'), \
                patch.object(Application, 'config', return_value='4096'), \
                patch.object(Application, 'get_lang_iso', return_value='de'), \
                patch.object(Application, 'header'), patch.object(Application, 'status') as status, \
                patch.object(Application, 'is_tls', return_value=True), \
                patch('gdo.android.method.apk.test_downloads', return_value=['Mira-0.20.0-pilot-debug.apk']):
            old = Path(temporary) / 'Mira-0.9.0-debug.apk'
            old.write_bytes(b'old')
            (old.parent / 'Mira-0.10.0-debug.apk').write_bytes(b'new')
            html = apk().gdo_execute().render_html()
            self.assertLess(html.index('0.10.0'), html.index('0.9.0'))
            self.assertIn('/demo/Mira-0.20.0-pilot-debug.apk', html)
            self.assertIn('Separate Testversion', html)
            params.update(_download=True, _apk=old.name)
            self.assertEqual(b'old', b''.join(apk().gdo_execute()))
            params['_apk'] = '../' + old.name
            apk().gdo_execute()
            status.assert_called_with('404 Not Found')

    def test_download_requires_https_and_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as temporary, \
                patch.object(apk, 'param_value', side_effect=lambda key, default: key == '_download'), \
                patch.object(Application, 'files_path', return_value=temporary), \
                patch.object(Application, 'config', return_value='4096'), \
                patch.object(Application, 'get_lang_iso', return_value='en'), \
                patch.object(Application, 'header') as header, \
                patch.object(Application, 'status') as status, \
                patch.object(Application, 'is_tls', return_value=False) as tls:
            path = Path(temporary) / APK_FILENAME
            path.symlink_to(Path(temporary) / 'other')
            self.assertIsNone(published_apk())
            apk().gdo_execute()
            status.assert_called_with('403 Forbidden')
            tls.return_value = True
            apk().gdo_execute()
            status.assert_called_with('404 Not Found')
            path.unlink()
            path.write_bytes(b'fake apk')
            self.assertEqual(b'fake apk', b''.join(apk().gdo_execute()))
            (path.parent / 'Mira-0.9.9-debug.apk').write_bytes(b'old apk')
            (path.parent / 'Mira-1.0.0-debug.apk').symlink_to(path)
            versioned = path.parent / 'Mira-0.10.0-pilot-debug.apk'
            versioned.write_bytes(b'versioned apk')
            self.assertEqual(versioned, published_apk())
            self.assertEqual(b'versioned apk', b''.join(apk().gdo_execute()))
            header.assert_any_call('Content-Disposition', f'attachment; filename="{versioned.name}"')
            header.assert_any_call('Content-Type', 'application/vnd.android.package-archive')
