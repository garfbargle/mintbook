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

    def test_audio_s3_snapshot_patch_and_installer(self):
        patch_path = ROOT / 'config/audio/cs4208-s3-snapshot-resume.patch'
        self.assertTrue(patch_path.exists())
        text = patch_path.read_text(encoding='utf-8')
        for token in (
            'a/patch_cirrus/cs420x.c',
            'a/patch_cirrus/patch_cirrus_a1534_pcm.h',
            'cs_4208_snapshot_take',
            'cs_4208_snapshot_restore',
            'AC_VERB_SET_CVT_CHAN_COUNT',
            'A1534_PIN1D_FIRMWARE',
        ):
            self.assertIn(token, text)
        installer = (ROOT / 'bin/audio-install').read_text(encoding='utf-8')
        self.assertIn('cs4208-s3-snapshot-resume.patch', installer)

    def test_hdmi_edid_hidden_cea_repair_and_configs(self):
        mod = load_script('hdmi_edid_fix', ROOT / 'bin/hdmi-edid-fix')

        # Build a realistic 128-byte block 0 with ext_flag=0 (like Anker CS52xx)
        b0 = bytearray(128)
        b0[:8] = b'\x00\xff\xff\xff\xff\xff\xff\x00'
        b0[8:12] = b'\x48\xf4\x11\x52'  # RGT 0x5211
        b0[126] = 0
        b0[127] = (-sum(b0[:127])) & 0xFF

        # Valid CEA-861 Rev 3 block 1 with Basic Audio + 2ch LPCM + HDMI VSDB
        b1 = bytearray(128)
        b1[0:18] = bytes([
            0x02, 0x03, 0x12, 0x41,
            0x23, 0x09, 0x07, 0x07,
            0x83, 0x01, 0x00, 0x00,
            0x65, 0x03, 0x0C, 0x00, 0x10, 0x00,
        ])
        b1[127] = (-sum(b1[:127])) & 0xFF

        repaired = mod.repair_edid_hidden_cea(bytes(b0 + b1))
        self.assertIsNotNone(repaired)
        self.assertEqual(len(repaired), 256)
        self.assertEqual(repaired[126], 1)
        self.assertEqual(sum(repaired[:128]) % 256, 0)
        self.assertEqual(sum(repaired[128:256]) % 256, 0)
        self.assertEqual(repaired[128:256], bytes(b1))

        # Already-valid ext_flag=1 must be left untouched (returns None)
        self.assertIsNone(mod.repair_edid_hidden_cea(repaired))

        # Non-audio monitor (zeroed or wrapped block 1) must be left untouched
        self.assertIsNone(mod.repair_edid_hidden_cea(bytes(b0) + bytes(128)))
        self.assertIsNone(mod.repair_edid_hidden_cea(bytes(b0) + bytes(b0)))

        # Systemd unit and udev rule reference the installed helper cleanly
        svc = (ROOT / 'config/systemd/macbook10-1-hdmi-edid.service').read_text(encoding='utf-8')
        udev = (ROOT / 'config/udev/90-macbook10-1-hdmi-edid.rules').read_text(encoding='utf-8')
        self.assertIn('/usr/local/sbin/macbook10-1-hdmi-edid-fix', svc)
        self.assertIn('macbook10-1-hdmi-edid.service', udev)
        self.assertIn('SUBSYSTEM=="drm"', udev)


class AcousticsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_script('acoustics_mod', ROOT / 'bin' / 'acoustics')

    def test_compile_and_verify_psychoacoustic_dsp_physics(self):
        import ctypes
        import math

        with tempfile.TemporaryDirectory() as tmp:
            so_path = self.mod.compile_plugin(Path(tmp) / 'libmintbook_acoustics.so')
            self.assertTrue(so_path.exists())

            lib = ctypes.CDLL(str(so_path))

            class Desc(ctypes.Structure):
                pass

            INST = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.POINTER(Desc), ctypes.c_ulong)
            CONN = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_float))
            ACT = ctypes.CFUNCTYPE(None, ctypes.c_void_p)
            RUN = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_ulong)
            CLN = ctypes.CFUNCTYPE(None, ctypes.c_void_p)

            Desc._fields_ = [
                ('UniqueID', ctypes.c_ulong), ('Label', ctypes.c_char_p), ('Properties', ctypes.c_int),
                ('Name', ctypes.c_char_p), ('Maker', ctypes.c_char_p), ('Copyright', ctypes.c_char_p),
                ('PortCount', ctypes.c_ulong), ('PortDescriptors', ctypes.c_void_p), ('PortNames', ctypes.c_void_p),
                ('PortRangeHints', ctypes.c_void_p), ('ImplementationData', ctypes.c_void_p),
                ('instantiate', INST), ('connect_port', CONN), ('activate', ACT), ('run', RUN),
                ('run_adding', ctypes.c_void_p), ('set_run_adding_gain', ctypes.c_void_p),
                ('deactivate', ctypes.c_void_p), ('cleanup', CLN),
            ]
            lib.ladspa_descriptor.argtypes = [ctypes.c_ulong]
            lib.ladspa_descriptor.restype = ctypes.POINTER(Desc)
            desc = lib.ladspa_descriptor(0)
            d = desc.contents
            self.assertEqual(d.Label, b'mintbook_acoustics')
            self.assertEqual(d.PortCount, 8)

            fs = 48000
            n = 24000
            h = d.instantiate(desc, fs)
            d.activate(h)
            in_l = (ctypes.c_float * n)()
            in_r = (ctypes.c_float * n)()
            out_l = (ctypes.c_float * n)()
            out_r = (ctypes.c_float * n)()
            p_prof = ctypes.c_float(0.0)
            p_bass = ctypes.c_float(1.0)
            p_width = ctypes.c_float(1.32)
            p_warm = ctypes.c_float(0.0)
            for idx, buf in enumerate((in_l, in_r, out_l, out_r)):
                d.connect_port(h, idx, buf)
            for idx, ctrl in enumerate((p_prof, p_bass, p_width, p_warm), 4):
                d.connect_port(h, idx, ctypes.byref(ctrl))

            def dft_amp(buf, freq, start=8000):
                w = 2.0 * math.pi * freq / fs
                sr = si = 0.0
                for i in range(start, n):
                    ang = w * (i - start)
                    sr += buf[i] * math.cos(ang)
                    si -= buf[i] * math.sin(ang)
                return 2.0 * math.hypot(sr, si) / (n - start)

            # 1. Subsonic 50 Hz excursion protection must attenuate >20 dB
            for i in range(n):
                v = 0.1 * math.sin(2 * math.pi * 50 * i / fs)
                in_l[i] = in_r[i] = v
            d.run(h, n)
            att_50_db = 20.0 * math.log10(max(dft_amp(out_l, 50), 1e-9) / 0.1)
            self.assertLess(att_50_db, -20.0)

            # 2. Missing-fundamental synthesizer: 80 Hz input produces strong 160 Hz 2nd harmonic
            d.activate(h)
            for i in range(n):
                v = 0.25 * math.sin(2 * math.pi * 80 * i / fs)
                in_l[i] = in_r[i] = v
            d.run(h, n)
            a80 = dft_amp(out_l, 80)
            a160 = dft_amp(out_l, 160)
            self.assertGreater(a160, a80)

            # 3. Brickwall limiter protects speakers under +6 dBFS overdrive
            d.activate(h)
            for i in range(n):
                v = 2.0 * math.sin(2 * math.pi * 440 * i / fs)
                in_l[i] = in_r[i] = v
            d.run(h, n)
            peak = max(max(abs(out_l[i]) for i in range(n)), max(abs(out_r[i]) for i in range(n)))
            self.assertLessEqual(peak, 0.95)

            # 4. Bypass mode is bit-exact after crossfade settles
            p_prof.value = 3.0
            d.run(h, n)
            for i in range(n):
                in_l[i] = 0.3 * math.sin(2 * math.pi * 333 * i / fs)
                in_r[i] = -0.2 * math.cos(2 * math.pi * 777 * i / fs)
            d.run(h, n)
            err = max(max(abs(out_l[i] - in_l[i]) for i in range(n)), max(abs(out_r[i] - in_r[i]) for i in range(n)))
            self.assertEqual(err, 0.0)
            d.cleanup(h)

    def test_auto_bypass_routing_policy_and_install_uninstall(self):
        raw = self.mod.RAW_SINK
        dsp = self.mod.DSP_SINK
        # Headphones plugged in -> switch from DSP back to RAW
        self.assertEqual(
            self.mod.desired_default_sink(dsp, [raw, dsp], 'analog-output-headphones', True),
            raw,
        )
        # Internal speakers active -> route RAW to DSP
        self.assertEqual(
            self.mod.desired_default_sink(raw, [raw, dsp], 'analog-output-speaker', True),
            dsp,
        )
        # Never hijack external Bluetooth or HDMI sinks
        self.assertIsNone(
            self.mod.desired_default_sink('bluez_output.AA_BB', [raw, dsp, 'bluez_output.AA_BB'], 'analog-output-speaker', True),
        )
        with tempfile.TemporaryDirectory() as tmp:
            self.mod.install(home=tmp, enable_live=False)
            p = self.mod.paths(tmp)
            self.assertTrue(p['so'].exists())
            self.assertTrue(p['pw_conf'].exists())
            self.assertTrue((p['units'] / self.mod.WATCH_SERVICE).exists())
            self.mod.set_profile('voice', home=tmp, enable_live=False)
            self.assertEqual(self.mod.load_config(tmp)['profile'], 'voice')
            self.mod.uninstall(home=tmp, enable_live=False)
            self.assertFalse(p['so'].exists())
            self.assertFalse(p['pw_conf'].exists())

    def test_cs4208_s3_wedged_detection_and_asymmetric_stereo_links(self):
        codec_wedged = (
            "Node 0x0a [Audio Output] wcaps 0x46631: 8-Channels Digital Stripe\n"
            "  Converter: stream=0, channel=0\n"
            "  Power states:  D0 D3 EPSS\n"
            "  Power: setting=D3, actual=D3\n"
            "Node 0x0b [Audio Output] wcaps 0x46631\n"
        )
        codec_ok = (
            "Node 0x0a [Audio Output] wcaps 0x46631: 8-Channels Digital Stripe\n"
            "  Converter: stream=1, channel=0\n"
            "  Power states:  D0 D3 EPSS\n"
            "  Power: setting=D0, actual=D0\n"
            "Node 0x0b [Audio Output] wcaps 0x46631\n"
        )
        self.assertEqual(
            self.mod.parse_cs4208_speaker_converter(codec_wedged),
            {'stream': 0, 'actual_power': 'D3'},
        )
        self.assertEqual(
            self.mod.parse_cs4208_speaker_converter(codec_ok),
            {'stream': 1, 'actual_power': 'D0'},
        )
        self.assertTrue(
            self.mod.is_cs4208_speaker_wedged('state: RUNNING\n', codec_wedged, 'analog-output-speaker')
        )
        self.assertFalse(
            self.mod.is_cs4208_speaker_wedged('state: RUNNING\n', codec_ok, 'analog-output-speaker')
        )
        self.assertFalse(
            self.mod.is_cs4208_speaker_wedged('state: RUNNING\n', codec_wedged, 'analog-output-headphones')
        )
        self.assertFalse(
            self.mod.is_cs4208_speaker_wedged('closed\n', codec_wedged, 'analog-output-speaker')
        )

        # Asymmetric PipeWire 1.0.5 stereo link bug: FL active, FR paused
        pw_asymmetric = [
            {'id': 83, 'type': 'PipeWire:Interface:Node', 'info': {'props': {'node.name': 'mintbook_acoustics_playback'}}},
            {'id': 36, 'type': 'PipeWire:Interface:Node', 'info': {'props': {'node.name': self.mod.RAW_SINK}}},
            {'id': 85, 'type': 'PipeWire:Interface:Port', 'info': {'props': {'port.name': 'output_FL'}}},
            {'id': 84, 'type': 'PipeWire:Interface:Port', 'info': {'props': {'port.name': 'output_FR'}}},
            {'id': 50, 'type': 'PipeWire:Interface:Port', 'info': {'props': {'port.name': 'playback_FL'}}},
            {'id': 52, 'type': 'PipeWire:Interface:Port', 'info': {'props': {'port.name': 'playback_FR'}}},
            {'id': 71, 'type': 'PipeWire:Interface:Link', 'info': {
                'output-node-id': 83, 'output-port-id': 85, 'input-node-id': 36, 'input-port-id': 50, 'state': 'active',
            }},
            {'id': 75, 'type': 'PipeWire:Interface:Link', 'info': {
                'output-node-id': 83, 'output-port-id': 84, 'input-node-id': 36, 'input-port-id': 52, 'state': 'paused',
            }},
        ]
        asym = self.mod.find_asymmetric_dsp_links(pw_asymmetric)
        self.assertEqual(len(asym), 1)
        self.assertEqual(asym[0]['out_port'], 'output_FR')

        # Healthy symmetric stereo links -> no alert
        pw_asymmetric[-1]['info']['state'] = 'active'
        self.assertEqual(self.mod.find_asymmetric_dsp_links(pw_asymmetric), [])

        # Stacked CS4208 active-stream S3 kernel patch is shipped and wired into audio-install
        patch_path = ROOT / 'config' / 'audio' / 'cs4208-s3-active-stream-resume.patch'
        self.assertTrue(patch_path.exists())
        audio_install_txt = (ROOT / 'bin' / 'audio-install').read_text(encoding='utf-8')
        self.assertIn('cs4208-s3-active-stream-resume.patch', audio_install_txt)


class SenseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_script('sense_mod', ROOT / 'bin' / 'sense')

    def test_perceptual_curve_ema_and_keyboard_hysteresis(self):
        # Weber-Fechner curve is strictly monotonic with lux
        p0 = self.mod.base_display_pct_for_lux(0)
        p70 = self.mod.base_display_pct_for_lux(70)
        p1000 = self.mod.base_display_pct_for_lux(1000)
        self.assertLess(p0, p70)
        self.assertLess(p70, p1000)

        # Asymmetric EMA rises faster than it falls
        start = self.mod.ema_log_lux(None, 50)
        up = self.mod.ema_log_lux(start, 500) - start
        down = start - self.mod.ema_log_lux(start, 5)
        self.assertGreater(up, down)

        # Keyboard backlight: off in daylight, on when dark & active, off when idle
        cfg = self.mod.default_config()
        raw_day, amb_day = self.mod.target_kbd_raw(70.0, 0.0, False, cfg)
        self.assertEqual(raw_day, 0)
        self.assertFalse(amb_day)

        raw_dark, amb_dark = self.mod.target_kbd_raw(12.0, 2.0, False, cfg)
        self.assertGreater(raw_dark, 20)
        self.assertTrue(amb_dark)

        raw_idle, _ = self.mod.target_kbd_raw(12.0, 30.0, True, cfg)
        self.assertEqual(raw_idle, 0)

        # Clean install & uninstall in temporary $HOME
        with tempfile.TemporaryDirectory() as tmp:
            self.mod.install(home=tmp, enable_live=False)
            p = self.mod.paths(tmp)
            self.assertTrue((p['units'] / self.mod.SERVICE_NAME).exists())
            self.assertTrue(p['bin'].is_symlink())
            self.mod.uninstall(home=tmp, enable_live=False)
            self.assertFalse((p['units'] / self.mod.SERVICE_NAME).exists())


class SpotlightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_script('spotlight_mod', ROOT / 'bin' / 'spotlight')

    def test_math_units_world_clock_and_ast_safety(self):
        self.assertEqual(self.mod.evaluate_instant('24 * 60 * 7')[0], '= 10,080')
        self.assertEqual(self.mod.evaluate_instant('2^10')[0], '= 1,024')
        self.assertEqual(self.mod.evaluate_instant('15% of 400')[0], '60')
        self.assertEqual(self.mod.evaluate_instant('72 f to c')[0], '22.22 °C')
        self.assertEqual(self.mod.evaluate_instant('100 c in f')[0], '212 °F')
        self.assertEqual(self.mod.evaluate_instant('16 gb to mib')[0], '15,258.7891 mib')
        # World clock
        import datetime as dt
        ref = dt.datetime(2026, 12, 7, 12, 0, tzinfo=dt.timezone.utc)
        res_t = self.mod.evaluate_instant('time tokyo', now_utc=ref)
        self.assertIsNotNone(res_t)
        self.assertIn('21:00', res_t[0])
        # Reject unsafe code injection
        self.assertIsNone(self.mod.evaluate_instant('__import__("os").system("id")'))

    def test_ranking_clipboard_trigger_compile_and_install(self):
        apps = [
            {'id': 'app:firefox.desktop', 'kind': 'app', 'title': 'Firefox', 'subtitle': 'Web Browser', 'keywords': 'browser web'},
            {'id': 'app:term.desktop', 'kind': 'app', 'title': 'Terminal', 'subtitle': 'Shell', 'keywords': 'bash console'},
        ]
        hw = self.mod.build_hardware_actions()
        res_audio = self.mod.rank_results('audio', apps, [], hw, [], [], {})
        self.assertTrue(any('Acoustics' in r['title'] for r in res_audio))

        res_cb = self.mod.rank_results('cb hello', apps, [], hw, [], ['hello mintbook', 'other clip'], {})
        self.assertEqual(len(res_cb), 1)
        self.assertEqual(res_cb[0]['copy_text'], 'hello mintbook')

        with tempfile.TemporaryDirectory() as tmp:
            self.mod.install(home=tmp, enable_live=False)
            p = self.mod.paths(tmp)
            self.assertTrue(p['trigger'].exists())
            self.assertTrue(os.access(p['trigger'], os.X_OK))
            self.assertTrue((p['units'] / self.mod.SERVICE_NAME).exists())
            self.mod.uninstall(home=tmp, enable_live=False)
            self.assertFalse(p['trigger'].exists())


if __name__ == '__main__':
    unittest.main()

