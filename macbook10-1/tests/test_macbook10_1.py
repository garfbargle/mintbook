"""Unit tests for MacBook10,1 Cinnamon configuration and tooling."""
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent


def load_script(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class JisKeysTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_script('jis_keys_mod', ROOT / 'bin' / 'jis-keys')

    def test_parse_and_check_default_keymap_reports_mismatches(self):
        sample = '\n'.join([
            'keycode  22 = BackSpace BackSpace BackSpace BackSpace',
            'keycode  62 = Shift_R NoSymbol Shift_R',
            'keycode  65 = space NoSymbol space',
            'keycode  97 =',
            'keycode 101 = Hiragana_Katakana NoSymbol Hiragana_Katakana',
            'keycode 102 = Muhenkan NoSymbol Muhenkan',
            'keycode 132 =',
        ])
        parsed = self.mod.parse_xmodmap_pke(sample)
        mismatches = self.mod.check_keymap(parsed)
        self.assertEqual(len(mismatches), 3)
        self.assertEqual({m[0] for m in mismatches}, {101, 102, 132})

    def test_apply_expressions_leave_right_shift_untouched(self):
        exprs = self.mod.build_apply_expressions()
        self.assertEqual(exprs, [
            'keycode 101 = space space space space',
            'keycode 102 = space space space space',
            'keycode 132 = BackSpace BackSpace BackSpace BackSpace',
        ])
        self.assertFalse(any('97' in e or 'Shift_R' in e for e in exprs))

    def test_check_passes_when_applied(self):
        sample = '\n'.join([
            'keycode 101 = space space space space',
            'keycode 102 = space space space space',
            'keycode 132 = BackSpace BackSpace BackSpace BackSpace',
        ])
        parsed = self.mod.parse_xmodmap_pke(sample)
        self.assertEqual(self.mod.check_keymap(parsed), [])

    def test_snapshot_saved_once_and_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            snap_file = os.path.join(tmp, 'snap.json')
            parsed = self.mod.parse_xmodmap_pke(
                'keycode 101 = Hiragana_Katakana\nkeycode 102 = Muhenkan\nkeycode 132 =\n'
            )
            self.assertTrue(self.mod.save_snapshot_if_missing(parsed, path=snap_file))
            # Second call must preserve original snapshot, not overwrite it
            applied = self.mod.parse_xmodmap_pke(
                'keycode 101 = space\nkeycode 102 = space\nkeycode 132 = BackSpace\n'
            )
            self.assertFalse(self.mod.save_snapshot_if_missing(applied, path=snap_file))
            content = Path(snap_file).read_text(encoding='utf-8')
            self.assertIn('Muhenkan', content)


class CpuAppletInstallerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_script('cpu_applet_install_mod', ROOT / 'bin' / 'cpu-applet-install')

    def test_add_and_remove_applet_entry_idempotent(self):
        initial = [
            'panel1:left:0:menu@cinnamon.org:0',
            'panel1:right:0:systray@cinnamon.org:3',
            'panel1:right:1:network@cinnamon.org:7',
            'panel1:right:2:sound@cinnamon.org:8',
            'panel1:right:3:power@cinnamon.org:9',
        ]
        added, changed = self.mod.add_applet_entry(initial)
        self.assertTrue(changed)
        self.assertTrue(any(':mintbook-cpu@garfbargle:10' in item for item in added))

        # Idempotent second add
        added_again, changed_again = self.mod.add_applet_entry(added)
        self.assertFalse(changed_again)
        self.assertEqual(added, added_again)

        # Clean removal
        removed, removed_changed = self.mod.remove_applet_entry(added)
        self.assertTrue(removed_changed)
        self.assertFalse(any('mintbook-cpu@garfbargle' in item for item in removed))


class ConfigAndSleepHookTests(unittest.TestCase):
    def test_libinput_quirks_cover_keyboard_and_pad(self):
        text = (ROOT / 'config/libinput/local-overrides.quirks').read_text(encoding='utf-8')
        self.assertIn('MatchName=Apple SPI Keyboard', text)
        self.assertIn('AttrKeyboardIntegration=internal', text)
        self.assertIn('MatchName=Apple SPI Touchpad', text)
        self.assertIn('AttrSizeHint=112x69', text)

    def test_wireplumber_softvol_matches_macbook10_1_card(self):
        text = (ROOT / 'config/wireplumber/51-macbook-cs4208-softvol.lua').read_text(encoding='utf-8')
        self.assertIn('alsa_card.pci-0000_00_1f.3', text)
        self.assertIn('["api.alsa.soft-mixer"] = true', text)

    def test_sleep_hook_enforces_nvme_d3cold_zero_and_reloads_wifi(self):
        hook = ROOT / 'config/systemd/system-sleep/macbook10-1-sleep'
        self.assertTrue(bool(hook.stat().st_mode & stat.S_IXUSR))
        with tempfile.TemporaryDirectory() as tmp:
            fake_d3cold = Path(tmp) / 'd3cold_allowed'
            fake_d3cold.write_text('1\n', encoding='utf-8')
            fake_modules = Path(tmp) / 'modules'
            fake_modules.write_text(
                'brcmfmac_wcc 12288 0 - Live 0x0\nbrcmfmac 536576 1 brcmfmac_wcc, Live 0x0\n',
                encoding='utf-8',
            )
            call_log = Path(tmp) / 'modprobe.log'
            fake_modprobe = Path(tmp) / 'modprobe'
            fake_modprobe.write_text(
                f'#!/bin/sh\necho "$@" >> "{call_log}"\n',
                encoding='utf-8',
            )
            fake_modprobe.chmod(0o755)
            env = dict(os.environ)
            env['MACBOOK10_1_NVME_D3COLD'] = str(fake_d3cold)
            env['MACBOOK10_1_PROC_MODULES'] = str(fake_modules)
            env['MACBOOK10_1_MODPROBE'] = str(fake_modprobe)
            env['MACBOOK10_1_SLEEP_STATE_DIR'] = tmp

            res_pre = subprocess.run(
                [str(hook), 'pre', 'suspend'],
                env=env, capture_output=True, text=True, check=True,
            )
            self.assertEqual(res_pre.returncode, 0)
            self.assertEqual(fake_d3cold.read_text(encoding='utf-8').strip(), '0')

            fake_d3cold.write_text('1\n', encoding='utf-8')
            res_post = subprocess.run(
                [str(hook), 'post', 'suspend'],
                env=env, capture_output=True, text=True, check=True,
            )
            self.assertEqual(res_post.returncode, 0)
            self.assertEqual(fake_d3cold.read_text(encoding='utf-8').strip(), '0')

            calls = call_log.read_text(encoding='utf-8').splitlines()
            self.assertEqual(calls, [
                '-r brcmfmac_wcc',
                '-r brcmfmac',
                'brcmfmac_wcc',
                'brcmfmac',
            ])

    def test_sleep_hook_unloads_and_reloads_facetimehd_when_loaded(self):
        hook = ROOT / 'config/systemd/system-sleep/macbook10-1-sleep'
        with tempfile.TemporaryDirectory() as tmp:
            fake_d3cold = Path(tmp) / 'd3cold_allowed'
            fake_d3cold.write_text('0\n', encoding='utf-8')
            fake_modules = Path(tmp) / 'modules'
            fake_modules.write_text(
                'facetimehd 122880 0 - Live 0x0\nbrcmfmac 536576 0 - Live 0x0\n',
                encoding='utf-8',
            )
            call_log = Path(tmp) / 'modprobe.log'
            fake_modprobe = Path(tmp) / 'modprobe'
            fake_modprobe.write_text(
                f'#!/bin/sh\necho "$@" >> "{call_log}"\n',
                encoding='utf-8',
            )
            fake_modprobe.chmod(0o755)
            env = dict(os.environ)
            env['MACBOOK10_1_NVME_D3COLD'] = str(fake_d3cold)
            env['MACBOOK10_1_PROC_MODULES'] = str(fake_modules)
            env['MACBOOK10_1_MODPROBE'] = str(fake_modprobe)
            env['MACBOOK10_1_SLEEP_STATE_DIR'] = tmp

            subprocess.run([str(hook), 'pre', 'suspend'], env=env, capture_output=True, text=True, check=True)
            self.assertTrue((Path(tmp) / 'macbook10-1-sleep-facetimehd').exists())
            subprocess.run([str(hook), 'post', 'suspend'], env=env, capture_output=True, text=True, check=True)
            self.assertFalse((Path(tmp) / 'macbook10-1-sleep-facetimehd').exists())

            calls = call_log.read_text(encoding='utf-8').splitlines()
            self.assertEqual(calls, [
                '-r facetimehd',
                '-r brcmfmac',
                'brcmfmac_wcc',
                'brcmfmac',
                'facetimehd',
            ])

    def test_shell_scripts_pass_syntax_check(self):
        for rel in (
            'bin/system-install',
            'bin/audio-install',
            'bin/camera-install',
            'bin/camera-diag',
            'bin/firefox-video',
            'bin/service-trim',
            'config/systemd/system-sleep/macbook10-1-sleep',
        ):
            res = subprocess.run(['bash', '-n', str(ROOT / rel)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f'{rel}: {res.stderr}')

    def test_thermald_early_module_and_dropin_configs(self):
        mods = (ROOT / 'config/modules-load.d/macbook10-1-thermal.conf').read_text(encoding='utf-8')
        self.assertIn('coretemp', mods)
        self.assertIn('intel_rapl_msr', mods)
        dropin = (ROOT / 'config/systemd/thermald-wait-sensors.conf').read_text(encoding='utf-8')
        self.assertIn('After=systemd-modules-load.service', dropin)
        self.assertIn('/sys/class/powercap/intel-rapl:0', dropin)

    def test_applet_metadata_valid_json(self):
        import json
        meta = json.loads(
            (ROOT / 'applet/mintbook-cpu@garfbargle/metadata.json').read_text(encoding='utf-8')
        )
        self.assertEqual(meta['uuid'], 'mintbook-cpu@garfbargle')


class FirefoxVideoAndSleepReportTests(unittest.TestCase):
    def test_firefox_video_apply_check_undo_keeps_vp9(self):
        script = ROOT / 'bin/firefox-video'
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ)
            env['FIREFOX_PROFILE_DIR'] = tmp
            # apply
            r1 = subprocess.run([str(script)], env=env, capture_output=True, text=True, check=True)
            self.assertEqual(r1.returncode, 0)
            user_js = (Path(tmp) / 'user.js').read_text(encoding='utf-8')
            self.assertIn('user_pref("media.av1.enabled", false);', user_js)
            self.assertNotIn('vp9', user_js.lower().split('user_pref', 1)[1])
            # idempotent second apply
            subprocess.run([str(script)], env=env, capture_output=True, text=True, check=True)
            self.assertEqual(user_js, (Path(tmp) / 'user.js').read_text(encoding='utf-8'))
            # check
            r_chk = subprocess.run([str(script), '--check'], env=env, capture_output=True, text=True, check=True)
            self.assertIn('OK:', r_chk.stdout)
            # undo
            subprocess.run([str(script), '--undo'], env=env, capture_output=True, text=True, check=True)
            self.assertFalse((Path(tmp) / 'user.js').exists())

    def test_sleep_report_compute_drain_math(self):
        mod = load_script('sleep_report_mod', ROOT / 'bin/sleep-report')
        before = {'sleep_mode': 'deep', 'nvme_d3cold': '0', 'battery': {'percent': 80.0, 'wh': 26.0}}
        after = {'sleep_mode': 'deep', 'nvme_d3cold': '0', 'battery': {'percent': 76.0, 'wh': 24.7}}
        rep = mod.compute_report(before, after, sleep_sec=7200)
        self.assertEqual(rep['drain_percent'], 4.0)
        self.assertEqual(rep['drain_percent_per_hour'], 2.0)
        self.assertAlmostEqual(rep['drain_watts'], 0.65, places=2)


class TouchpadFeelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_script('touchpad_feel_mod', ROOT / 'bin/touchpad-feel')

    def test_parse_scroll_distance(self):
        sample = '\tlibinput Scrolling Pixel Distance (353):\t30\n\tlibinput Scrolling Pixel Distance Default (354):\t15\n'
        self.assertEqual(self.mod.parse_scroll_distance(sample), 30)

    def test_apply_idempotent_check_and_revert_preserves_existing_xsessionrc(self):
        with tempfile.TemporaryDirectory() as tmp:
            xrc = Path(tmp) / '.xsessionrc'
            xrc.write_text('export FOO=bar\n', encoding='utf-8')

            self.mod.apply_config(distance=30, home=tmp, apply_live=False)
            self.assertTrue(self.mod.check_config(home=tmp, check_live=False)['ok'])
            first_xrc = xrc.read_text(encoding='utf-8')
            self.assertIn('export FOO=bar', first_xrc)
            self.assertIn('export MOZ_USE_XINPUT2=1', first_xrc)

            # Second apply with new distance updates autostart without duplicating ~/.xsessionrc block
            self.mod.apply_config(distance=35, home=tmp, apply_live=False)
            self.assertEqual(first_xrc, xrc.read_text(encoding='utf-8'))
            auto = (Path(tmp) / '.config/autostart/macbook10-1-touchpad-feel.desktop').read_text(encoding='utf-8')
            self.assertIn('"libinput Scrolling Pixel Distance" 35', auto)

            # Revert restores pre-existing ~/.xsessionrc cleanly and removes managed files
            orig = self.mod.revert_config(home=tmp, apply_live=False)
            self.assertEqual(orig, 15)
            self.assertEqual(xrc.read_text(encoding='utf-8').strip(), 'export FOO=bar')
            self.assertFalse((Path(tmp) / '.config/autostart/macbook10-1-touchpad-feel.desktop').exists())
            self.assertFalse((Path(tmp) / '.config/environment.d/60-mintbook-touchpad.conf').exists())


class MintdropInstallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_script('mintdrop_install_mod', ROOT / 'bin/mintdrop-install')

    def test_drop_applet_metadata_valid_json(self):
        import json
        meta = json.loads(
            (ROOT / 'applet/mintbook-drop@garfbargle/metadata.json').read_text(encoding='utf-8')
        )
        self.assertEqual(meta['uuid'], 'mintbook-drop@garfbargle')

    def test_install_and_revert_user_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.mod.install_user(home=tmp, enable_live=False)
            p = self.mod.user_paths(tmp)
            self.assertTrue((p['bin'] / 'mintdrop').is_symlink())
            self.assertTrue((p['bin'] / 'mintdrop-menu').is_symlink())
            self.assertTrue((p['units'] / 'mintbook-drop.socket').is_symlink())
            self.assertTrue(p['nemo_action'].exists())
            nemo_txt = p['nemo_action'].read_text(encoding='utf-8')
            self.assertIn('[Nemo Action]', nemo_txt)
            self.assertIn('mintdrop-menu', nemo_txt)
            self.assertTrue((p['applet'] / 'applet.js').exists())

            self.mod.revert_user(home=tmp, enable_live=False)
            self.assertFalse((p['bin'] / 'mintdrop').exists())
            self.assertFalse(p['nemo_action'].exists())
            self.assertFalse(p['applet'].exists())

    def test_add_and_remove_drop_applet_entry(self):
        initial = [
            'panel1:right:0:mintbook-cpu@garfbargle:10',
            'panel1:right:1:network@cinnamon.org:7',
        ]
        added, changed = self.mod.add_applet_entry(initial)
        self.assertTrue(changed)
        self.assertTrue(any(':mintbook-drop@garfbargle:11' in x for x in added))
        removed, r_changed = self.mod.remove_applet_entry(added)
        self.assertTrue(r_changed)
        self.assertFalse(any('mintbook-drop@garfbargle' in x for x in removed))


class ScreenshotAndSunThemeTests(unittest.TestCase):
    def test_screenshot_list_helpers_and_apply_revert(self):
        mod = load_script('screenshot_keys_mod', ROOT / 'bin/screenshot-keys')
        merged = mod.merge_list(['custom0'], ['mintbook-shot-area', 'mintbook-shot-full'])
        self.assertEqual(merged, ['custom0', 'mintbook-shot-area', 'mintbook-shot-full'])
        self.assertEqual(mod.merge_list(merged, ['mintbook-shot-area']), merged)
        self.assertEqual(mod.strip_list(merged, ['mintbook-shot-area']), ['custom0', 'mintbook-shot-full'])
        self.assertEqual(
            mod.parse_gsettings_list("@as []"),
            [],
        )
        self.assertEqual(
            mod.parse_gsettings_list("['Print', '<Shift><Super>3']"),
            ['Print', '<Shift><Super>3'],
        )
        with tempfile.TemporaryDirectory() as tmp:
            mod.apply_shortcuts(home=tmp, enable_live=False)
            p = mod.paths(tmp)
            self.assertTrue(p['snap'].is_symlink())
            self.assertTrue(p['toast'].is_symlink())
            self.assertTrue(p['config'].exists())
            mod.revert_shortcuts(home=tmp, enable_live=False)
            self.assertFalse(p['snap'].exists())
            self.assertFalse(p['toast'].exists())
            self.assertFalse(p['config'].exists())

    def test_snap_unique_filename_avoids_collisions(self):
        import datetime as dt

        mod = load_script('snap_mod', ROOT / 'bin/snap')
        now = dt.datetime(2026, 11, 30, 12, 34, 56)
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            first = mod.unique_filename(d, now=now)
            self.assertEqual(first.name, 'Screenshot_2026-11-30_12-34-56.png')
            first.write_bytes(b'png')
            second = mod.unique_filename(d, now=now)
            self.assertEqual(second.name, 'Screenshot_2026-11-30_12-34-56_2.png')

    def test_sun_theme_tokyo_november_sunrise_sunset_and_phase(self):
        import datetime as dt
        from zoneinfo import ZoneInfo

        mod = load_script('sun_theme_mod', ROOT / 'bin/sun-theme')
        sr, ss = mod.compute_sun_times(dt.date(2026, 11, 30), 35.6762, 139.6503, 'Asia/Tokyo')
        self.assertIsNotNone(sr)
        self.assertIsNotNone(ss)
        # Tokyo late November: sunrise ~06:31, sunset ~16:29 JST
        self.assertEqual(sr.hour, 6)
        self.assertTrue(20 <= sr.minute <= 45, f'unexpected Tokyo sunrise: {sr}')
        self.assertEqual(ss.hour, 16)
        self.assertTrue(20 <= ss.minute <= 45, f'unexpected Tokyo sunset: {ss}')

        tz = ZoneInfo('Asia/Tokyo')
        self.assertEqual(mod.solar_phase(dt.datetime(2026, 11, 30, 10, 0, tzinfo=tz), 35.6762, 139.6503, 'Asia/Tokyo')[0], 'day')
        self.assertEqual(mod.solar_phase(dt.datetime(2026, 11, 30, 18, 0, tzinfo=tz), 35.6762, 139.6503, 'Asia/Tokyo')[0], 'night')

    def test_sun_theme_derives_matching_mint_theme_pairs(self):
        mod = load_script('sun_theme_mod', ROOT / 'bin/sun-theme')
        self.assertEqual(mod.derive_theme_pair('Mint-Y'), ('Mint-Y', 'Mint-Y-Dark'))
        self.assertEqual(mod.derive_theme_pair('Mint-Y-Dark'), ('Mint-Y', 'Mint-Y-Dark'))
        self.assertEqual(mod.derive_theme_pair('Mint-Y-Pink'), ('Mint-Y-Pink', 'Mint-Y-Dark-Pink'))
        self.assertEqual(mod.derive_theme_pair('Mint-Y-Dark-Aqua'), ('Mint-Y-Aqua', 'Mint-Y-Dark-Aqua'))
        self.assertEqual(mod.derive_theme_pair('Mint-L-Darker-Blue'), ('Mint-L-Blue', 'Mint-L-Dark-Blue'))

    def test_sun_theme_install_uninstall_and_respects_manual_override(self):
        import datetime as dt
        from zoneinfo import ZoneInfo

        mod = load_script('sun_theme_mod', ROOT / 'bin/sun-theme')
        with tempfile.TemporaryDirectory() as tmp:
            mod.install_timer(lat=35.6762, lon=139.6503, tz_name='Asia/Tokyo', home=tmp, enable_live=False)
            p = mod.paths(tmp)
            self.assertTrue((p['units'] / mod.SERVICE_NAME).exists())
            self.assertTrue((p['units'] / mod.TIMER_NAME).exists())
            self.assertTrue(p['bin'].is_symlink())

            tz = ZoneInfo('Asia/Tokyo')
            noon = dt.datetime(2026, 11, 30, 12, 0, tzinfo=tz)
            evening = dt.datetime(2026, 11, 30, 18, 0, tzinfo=tz)
            # First run in daytime -> wants change
            r1 = mod.run_auto(home=tmp, now=noon, dry_run=True)
            self.assertTrue(r1['changed'])
            self.assertEqual(r1['mode'], 'light')
            # Simulate recorded day phase (e.g. user manually switched during day)
            mod.save_state({'last_phase': 'day', 'last_mode': 'dark'}, home=tmp)
            r2 = mod.run_auto(home=tmp, now=noon, dry_run=True)
            self.assertFalse(r2['changed'])
            # Once sunset arrives -> phase flips to night -> triggers switch
            r3 = mod.run_auto(home=tmp, now=evening, dry_run=True)
            self.assertTrue(r3['changed'])
            self.assertEqual(r3['mode'], 'dark')

            mod.uninstall_timer(home=tmp, enable_live=False)
            self.assertFalse((p['units'] / mod.TIMER_NAME).exists())
            self.assertFalse(p['config'].exists())

    def test_repo_icon_meets_relay_mark_requirements(self):
        import xml.etree.ElementTree as ET

        icon = ROOT.parent / 'assets/icon.svg'
        self.assertTrue(icon.exists(), 'assets/icon.svg must exist for Relay mark detection')
        raw = icon.read_bytes()
        self.assertGreater(len(raw), 0)
        self.assertLessEqual(len(raw), 24 * 1024, 'Relay MAX_MARK_BYTES cap is 24 KB')
        text = raw.decode('utf-8')
        self.assertIn('<svg', text)
        self.assertIn('http://www.w3.org/2000/svg', text)
        root = ET.fromstring(text)
        self.assertTrue(root.tag.endswith('svg'))
        self.assertEqual(root.attrib.get('viewBox'), '0 0 64 64')


class FastMenuAndInputBoostTests(unittest.TestCase):
    def test_fast_menu_extension_metadata_and_install_revert(self):
        import json

        meta = json.loads(
            (ROOT / 'extension/mintbook-fast-menu@garfbargle/metadata.json').read_text(encoding='utf-8')
        )
        self.assertEqual(meta['uuid'], 'mintbook-fast-menu@garfbargle')
        self.assertIn('6.6', meta['cinnamon-version'])
        self.assertIn('url', meta)

        ext_js = (ROOT / 'extension/mintbook-fast-menu@garfbargle/extension.js').read_text(encoding='utf-8')
        for fn in ('function init(', 'function enable(', 'function disable('):
            self.assertIn(fn, ext_js)

        mod = load_script('fast_menu_install_mod', ROOT / 'bin/fast-menu-install')
        added, changed = mod.add_extension_entry(['other@ext'])
        self.assertTrue(changed)
        self.assertEqual(added, ['other@ext', mod.UUID])
        added_again, changed_again = mod.add_extension_entry(added)
        self.assertFalse(changed_again)
        self.assertEqual(added_again, added)
        removed, r_changed = mod.remove_extension_entry(added)
        self.assertTrue(r_changed)
        self.assertEqual(removed, ['other@ext'])

        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(mod.install_extension(home=tmp, enable_live=False), 0)
            self.assertEqual(mod.check_extension(home=tmp, check_live=False), 0)
            p = mod.paths(tmp)
            self.assertTrue((p['ext_dir'] / 'extension.js').exists())
            self.assertEqual(mod.uninstall_extension(home=tmp, enable_live=False), 0)
            self.assertFalse(p['ext_dir'].exists())

    def test_input_boost_controller_hold_maxboost_rearm_and_shutdown(self):
        mod = load_script('input_boost_mod', ROOT / 'bin/input-boost')

        class FakeBackend:
            name = 'fake'

            def __init__(self):
                self.calls = []

            def boost(self):
                self.calls.append('boost')
                return True

            def restore(self):
                self.calls.append('restore')

        be = FakeBackend()
        ctrl = mod.BoostController(be, hold_s=2.0, max_boost_s=5.0, rearm_s=1.0)

        # Idle -> no timeout
        self.assertIsNone(ctrl.next_timeout(0.0))

        # Press at t=10.0 -> boosts immediately
        ctrl.on_input(10.0)
        self.assertTrue(ctrl.boosted)
        self.assertEqual(be.calls, ['boost'])
        self.assertAlmostEqual(ctrl.next_timeout(10.0), 2.0)

        # Another press at t=11.5 extends hold (still capped by start+5 = 15.0)
        ctrl.on_input(11.5)
        ctrl.on_tick(11.5)
        self.assertTrue(ctrl.boosted)
        self.assertAlmostEqual(ctrl.next_timeout(11.5), 2.0)

        # Continuous presses hit max_boost_s at t=15.0 -> restores & marks spent
        ctrl.on_input(13.5)
        ctrl.on_input(14.5)
        ctrl.on_tick(15.0)
        self.assertFalse(ctrl.boosted)
        self.assertTrue(ctrl.spent)
        self.assertEqual(be.calls, ['boost', 'restore'])

        # Input before rearm_s (0.5s after last=14.5 -> t=15.2) stays spent
        ctrl.on_input(15.2)
        self.assertFalse(ctrl.boosted)
        self.assertEqual(be.calls, ['boost', 'restore'])

        # Quiet gap >= rearm_s (1.1s after last=15.2 -> t=16.3) re-arms and boosts
        ctrl.on_input(16.3)
        self.assertTrue(ctrl.boosted)
        self.assertEqual(be.calls, ['boost', 'restore', 'boost'])

        # Clean shutdown restores active boost
        ctrl.shutdown()
        self.assertFalse(ctrl.boosted)
        self.assertEqual(be.calls, ['boost', 'restore', 'boost', 'restore'])

    def test_input_boost_sysfs_backend_and_profile_restore(self):
        mod = load_script('input_boost_mod', ROOT / 'bin/input-boost')
        self.assertEqual(mod.baseline_epp_for_profile('power-saver', ac_online=False), 'power')
        self.assertEqual(mod.baseline_epp_for_profile('balanced', ac_online=False), 'balance_power')
        self.assertEqual(mod.baseline_epp_for_profile('balanced', ac_online=True), 'balance_performance')
        self.assertEqual(mod.baseline_epp_for_profile('performance', ac_online=False), 'performance')

        with tempfile.TemporaryDirectory() as tmp:
            epps = [Path(tmp) / f'cpu{i}_epp' for i in range(2)]
            for p in epps:
                p.write_text('power\n', encoding='utf-8')
            active_profile = ['power-saver']
            ac_state = [False]
            be = mod.SysfsEppBackend(
                epp_paths=[str(p) for p in epps],
                profile_reader=lambda: active_profile[0],
                ac_reader=lambda: ac_state[0],
            )
            self.assertTrue(be.available())
            self.assertTrue(be.boost())
            self.assertEqual([p.read_text(encoding='utf-8').strip() for p in epps], ['performance', 'performance'])
            # Already at performance -> second boost is a no-op
            self.assertFalse(be.boost())
            # User switches to balanced on AC during boost -> restore applies new baseline
            active_profile[0] = 'balanced'
            ac_state[0] = True
            be.restore()
            self.assertEqual(
                [p.read_text(encoding='utf-8').strip() for p in epps],
                ['balance_performance', 'balance_performance'],
            )

    def test_input_boost_install_revert_and_hwp_tmpfiles(self):
        mod = load_script('input_boost_install_mod', ROOT / 'bin/input-boost-install')
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(mod.install_service(home=tmp, enable_live=False), 0)
            self.assertEqual(mod.check_service(home=tmp, check_live=False), 0)
            p = mod.paths(tmp)
            self.assertTrue(p['bin'].is_symlink())
            self.assertTrue(p['unit'].exists())
            self.assertEqual(mod.revert_service(home=tmp, enable_live=False), 0)
            self.assertFalse(p['bin'].exists())
            self.assertFalse(p['unit'].exists())

        hwp_conf = (ROOT / 'config/tmpfiles.d/macbook10-1-hwp.conf').read_text(encoding='utf-8')
        self.assertIn('hwp_dynamic_boost', hwp_conf)
        self.assertIn('energy_performance_preference', hwp_conf)

    def test_sleep_hook_guards_acpi_wakeups_lid_open_vs_closed(self):
        hook = ROOT / 'config/systemd/system-sleep/macbook10-1-sleep'
        sample_wakeup = '\n'.join([
            'Device\tS-state\t  Status   Sysfs node',
            'RP01\t  S3\t*enabled   pci:0000:00:1c.0',
            'RP09\t  S3\t*enabled   pci:0000:00:1d.0',
            'ARPT\t  S4\t*enabled   pci:0000:02:00.0',
            'RP10\t  S3\t*enabled   pci:0000:00:1d.1',
            'SPIT\t  S3\t*enabled   spi:spi-APP000D:00',
            'XHC1\t  S3\t*enabled   pci:0000:00:14.0',
            'LID0\t  S4\t*enabled   platform:PNP0C0D:00',
        ]) + '\n'
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            fake_d3cold = t / 'd3cold_allowed'
            fake_d3cold.write_text('0\n', encoding='utf-8')
            fake_modules = t / 'modules'
            fake_modules.write_text('', encoding='utf-8')
            fake_modprobe = t / 'modprobe'
            fake_modprobe.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
            fake_modprobe.chmod(0o755)
            fake_wakeup = t / 'acpi_wakeup'
            fake_lid = t / 'lid_state'
            toggle_log = t / 'wakeup.log'
            writer = t / 'wakeup_writer'
            writer.write_text(
                f'#!/usr/bin/env python3\n'
                f'import re, sys\n'
                f'dev, want = sys.argv[1], sys.argv[2]\n'
                f'with open("{toggle_log}", "a") as lf: lf.write(f"{{dev}} {{want}}\\n")\n'
                f'txt = open("{fake_wakeup}").read()\n'
                f'old = "enabled" if want == "disabled" else "disabled"\n'
                f'txt = re.sub(rf"^({{dev}}\\s+\\S+\\s+\\*){{old}}", rf"\\g<1>{{want}}", txt, flags=re.M)\n'
                f'open("{fake_wakeup}", "w").write(txt)\n',
                encoding='utf-8',
            )
            writer.chmod(0o755)

            env = dict(os.environ)
            env['MACBOOK10_1_NVME_D3COLD'] = str(fake_d3cold)
            env['MACBOOK10_1_PROC_MODULES'] = str(fake_modules)
            env['MACBOOK10_1_MODPROBE'] = str(fake_modprobe)
            env['MACBOOK10_1_SLEEP_STATE_DIR'] = tmp
            env['MACBOOK10_1_ACPI_WAKEUP'] = str(fake_wakeup)
            env['MACBOOK10_1_ACPI_WAKEUP_WRITER'] = str(writer)
            env['MACBOOK10_1_LID_STATE'] = str(fake_lid)

            # Case 1: lid OPEN -> disables spurious devs AND temporarily disables LID0
            fake_wakeup.write_text(sample_wakeup, encoding='utf-8')
            fake_lid.write_text('state:      open\n', encoding='utf-8')
            subprocess.run([str(hook), 'pre', 'suspend'], env=env, capture_output=True, text=True, check=True)
            pre_txt = fake_wakeup.read_text(encoding='utf-8')
            for dev in ('XHC1', 'ARPT', 'RP01', 'RP09', 'RP10', 'LID0'):
                self.assertRegex(pre_txt, rf'(?m)^{dev}\s+.*\*disabled')
            self.assertRegex(pre_txt, r'(?m)^SPIT\s+.*\*enabled')
            self.assertTrue((t / 'macbook10-1-sleep-lid0').exists())

            # Post resume -> re-enables LID0, keeps spurious devs disabled
            subprocess.run([str(hook), 'post', 'suspend'], env=env, capture_output=True, text=True, check=True)
            post_txt = fake_wakeup.read_text(encoding='utf-8')
            self.assertRegex(post_txt, r'(?m)^LID0\s+.*\*enabled')
            self.assertRegex(post_txt, r'(?m)^XHC1\s+.*\*disabled')
            self.assertFalse((t / 'macbook10-1-sleep-lid0').exists())

            # Case 2: lid CLOSED -> keeps LID0 enabled so opening the lid wakes
            fake_wakeup.write_text(sample_wakeup, encoding='utf-8')
            fake_lid.write_text('state:      closed\n', encoding='utf-8')
            subprocess.run([str(hook), 'pre', 'suspend'], env=env, capture_output=True, text=True, check=True)
            closed_txt = fake_wakeup.read_text(encoding='utf-8')
            self.assertRegex(closed_txt, r'(?m)^LID0\s+.*\*enabled')
            self.assertRegex(closed_txt, r'(?m)^XHC1\s+.*\*disabled')
            self.assertFalse((t / 'macbook10-1-sleep-lid0').exists())

            # Case 3: boot mode -> sets NVMe d3cold=0 and disables spurious wakeups without touching LID0/SPIT
            fake_d3cold.write_text('1\n', encoding='utf-8')
            fake_wakeup.write_text(sample_wakeup, encoding='utf-8')
            subprocess.run([str(hook), 'boot'], env=env, capture_output=True, text=True, check=True)
            self.assertEqual(fake_d3cold.read_text(encoding='utf-8').strip(), '0')
            boot_txt = fake_wakeup.read_text(encoding='utf-8')
            for dev in ('XHC1', 'ARPT', 'RP01', 'RP09', 'RP10'):
                self.assertRegex(boot_txt, rf'(?m)^{dev}\s+.*\*disabled')
            self.assertRegex(boot_txt, r'(?m)^SPIT\s+.*\*enabled')
            self.assertRegex(boot_txt, r'(?m)^LID0\s+.*\*enabled')

        svc_txt = (ROOT / 'config/systemd/macbook10-1-nvme-sleep.service').read_text(encoding='utf-8')
        self.assertIn('ExecStart=/usr/lib/systemd/system-sleep/macbook10-1-sleep boot', svc_txt)
        self.assertNotIn('$', svc_txt)
        self.assertNotIn('%', svc_txt)

    def test_screenshot_keys_disables_and_restores_gwl_super_num_hotkeys(self):
        import json

        mod = load_script('screenshot_keys_gwl_mod', ROOT / 'bin/screenshot-keys')
        with tempfile.TemporaryDirectory() as tmp:
            gwl_dir = Path(tmp) / mod.GWL_SPICE_REL
            gwl_dir.mkdir(parents=True)
            gwl_json = gwl_dir / '2.json'
            gwl_json.write_text(json.dumps({
                'super-num-hotkeys': {'type': 'checkbox', 'default': True, 'value': True},
                'show-apps-order-hotkey': {'type': 'keybinding', 'value': '<Super>grave'},
            }, indent=4), encoding='utf-8')

            self.assertEqual(mod.find_gwl_hotkey_conflicts(home=tmp), ['2.json'])
            mod.apply_shortcuts(home=tmp, enable_live=False)
            self.assertEqual(mod.find_gwl_hotkey_conflicts(home=tmp), [])
            updated = json.loads(gwl_json.read_text(encoding='utf-8'))
            self.assertFalse(updated['super-num-hotkeys']['value'])

            # Idempotent re-apply must keep the original saved value (True) for --revert
            mod.apply_shortcuts(home=tmp, enable_live=False)
            cfg = json.loads(mod.paths(tmp)['config'].read_text(encoding='utf-8'))
            self.assertEqual(cfg['prev_gwl_super_num_hotkeys'], {'2.json': True})

            # Revert restores super-num-hotkeys back to True
            mod.revert_shortcuts(home=tmp, enable_live=False)
            restored = json.loads(gwl_json.read_text(encoding='utf-8'))
            self.assertTrue(restored['super-num-hotkeys']['value'])

    def test_service_trim_covers_casper_and_user_mintreport_polling(self):
        txt = (ROOT / 'bin/service-trim').read_text(encoding='utf-8')
        self.assertIn('casper-md5check.service', txt)
        self.assertIn('com.linuxmint.report automonitor', txt)
        self.assertIn('--user', txt)


if __name__ == '__main__':
    unittest.main()
