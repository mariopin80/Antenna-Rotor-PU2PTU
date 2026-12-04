"""Teste Tk opcional. Ative ROTOR_TEST_UI=1 com display disponível.
Windows PowerShell: $env:ROTOR_TEST_UI='1'; py -3 -m unittest discover -s Testes -v
"""
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'Windows'))


@unittest.skipUnless(os.environ.get('ROTOR_TEST_UI')=='1','Teste visual opcional; ative ROTOR_TEST_UI=1')
class UserInterfaceTests(unittest.TestCase):
    def test_release_controls_with_demo_rotor_and_n1mm_socket(self):
        import socket
        import tkinter as tk
        from unittest.mock import Mock, patch
        from rotor_geo import Station
        from rotor_gs232 import SerialSettings
        from rotor_map import LONG_PATH_COLOR, SHORT_PATH_COLOR, TileStore
        from rotor_network import CallsignTarget, N1MM_PORT
        from rotor_pc import RotorApp

        with tempfile.TemporaryDirectory() as folder, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as listener:
            listener.bind(('127.0.0.1', 0))
            listener.setblocking(False)
            address = listener.getsockname()
            root = tk.Tk()
            errors = []
            root.report_callback_exception = lambda *exc: errors.append(exc)
            app = RotorApp(root, simulate=True, settings_dir=folder,
                           tile_store=TileStore(Path(folder) / 'tiles', online=False))

            def pump(seconds=.18):
                end = time.monotonic() + seconds
                while time.monotonic() < end:
                    root.update()
                    time.sleep(.005)

            def send(payload):
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
                    sender.sendto(b'<N1MMRotor>' + payload + b'</N1MMRotor>', address)
                pump()

            try:
                pump(.4)
                self.assertTrue(app.ready)
                app.apply_station(Station.from_values('PU2PTU', grid='GG66dr12'))
                with patch.object(app.station_panel, 'ports', return_value=['COM7']):
                    app.edit_station(section='connection')
                    pump()
                    self.assertEqual(tuple(app.station_panel.port_combo['values']), ('COM7',))
                    app.station_panel.protocol.set('GS-232B')
                    app.station_panel.port.set('COM7')
                    app.station_panel.baud.set('9600')
                    app.station_panel.n1mm_enabled.set(True)
                    app.station_panel.keep_in_beam.set(True)
                    with patch('rotor_pc.n1mm_socket', return_value=listener) as open_default:
                        self.assertTrue(app.station_panel.commit())
                    open_default.assert_called_once_with(N1MM_PORT, "127.0.0.1")
                self.assertEqual(app.settings_store.load()['serial_config'], SerialSettings('GS-232B', 'COM7', 9600))
                self.assertEqual(app.connect_button.cget('text'), app.t('disconnect'))
                self.assertEqual(app.connection_text.get(), app.t('simulation'))
                app.settings_button.invoke()
                pump()
                self.assertEqual(app.station_panel.section, 'connection')
                self.assertEqual(app.station_panel.port.get(), 'COM7')
                self.assertEqual(app.station_panel.protocol.get(), 'GS-232B')
                self.assertTrue(app.station_panel.protocol_combo.winfo_ismapped())
                for section in ('qrz', 'n1mm', 'station', 'connection'):
                    app.station_panel.section_buttons[section].invoke()
                    root.update_idletasks()
                    self.assertEqual(app.station_panel.section, section)
                    self.assertTrue(app.station_panel.sections[section].winfo_ismapped())
                    self.assertTrue(all(button.winfo_ismapped() for button in app.station_panel.section_buttons.values()))
                app.close_station()
                self.assertEqual(len(app.preset_buttons), 6)
                app.save_preset_button.invoke()
                app.preset_buttons[0].invoke()
                self.assertEqual(app.settings_store.load()['presets'][0], app.last_state.azimuth)

                app.link.position = 350
                pump()
                send(b'<goazi>5</goazi>')
                self.assertEqual(app.link.mode, 0)
                self.assertIn(app.t('n1mm_inside', angle=5), app.motion_text.get())
                send(b'<goazi>200</goazi>')
                self.assertEqual(app.link.mode, 3)
                send(b'<stop><rotor>Main</rotor></stop>')
                self.assertEqual(app.link.mode, 0)
                app.preset_buttons[0].invoke()
                self.assertEqual(app.link.mode, 3)
                app.stop()

                app.edit_station(section='n1mm')
                panel = app.station_panel
                panel.n1mm_port.set('12040.5')
                self.assertFalse(panel.commit())
                panel.n1mm_port.set(str(address[1]))
                self.assertFalse(panel.commit())
                self.assertIn(str(address[1]), panel.error_text.get())
                self.assertIs(app.n1mm, listener)
                self.assertEqual(app.settings_store.load()['n1mm_port'], N1MM_PORT)
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as alternative:
                    alternative.bind(('127.0.0.1', 0))
                    address = alternative.getsockname()
                panel.n1mm_port.set(str(address[1]))
                self.assertTrue(panel.commit())
                self.assertEqual(app.n1mm.getsockname(), address)
                self.assertEqual(listener.fileno(), -1)
                self.assertEqual(app.settings_store.load()['n1mm_port'], address[1])
                send(b'<goazi>200</goazi>')
                self.assertEqual(app.link.mode, 3)
                send(b'<stop><rotor>Main</rotor></stop>')
                self.assertEqual(app.link.mode, 0)

                app.grid_destination.set('GG67aa42')
                self.assertIsNotNone(app.calculate_grid())
                self.assertEqual(app.map_panel.target_source, 'grid')
                app.map_panel.radius_scale.set(230)
                pump()
                self.assertEqual(app.map_panel.beam_radius, 230)
                canvas = app.map_panel.canvas
                labels = [canvas.itemcget(item, 'text') for item in canvas.find_all() if canvas.type(item) == 'text']
                self.assertIn(app.t('short_path'), labels)
                self.assertIn(app.t('long_path'), labels)
                fills = [canvas.itemcget(item, 'fill') for item in canvas.find_withtag('annotation')
                         if canvas.type(item) == 'line']
                for color in (SHORT_PATH_COLOR, LONG_PATH_COLOR):
                    self.assertGreaterEqual(fills.count(color), 2)

                app.qrz = Mock()
                app.qrz.find.return_value = CallsignTarget('PY2ABC', -22.6, -46.8)
                app.lookup_mode_buttons['qrz'].invoke()
                root.update_idletasks()
                self.assertTrue(app.pointing_blocks['qrz'].winfo_ismapped())
                self.assertFalse(app.pointing_blocks['grid'].winfo_ismapped())
                self.assertEqual(app.map_panel.target_source, 'grid')
                app.callsign.set('py2abc')
                app.lookup_button.invoke()
                pump()
                self.assertEqual(app.map_panel.target_label, 'PY2ABC')
                self.assertIn('PY2ABC', app.grid_result.get())
                self.assertEqual(app.link.mode, 0)
                self.assertEqual(app.grid_move_button.cget('state'), 'normal')
                app.grid_move_button.invoke()
                self.assertEqual(app.link.mode, 3)
                app.connect_button.invoke()
                self.assertIsNone(app.link)
                self.assertEqual(app.connect_button.cget('text'), app.t('connect'))
                self.assertEqual(app.connection_text.get(), app.t('disconnected'))
                app.connect_button.invoke()
                pump()
                self.assertTrue(app.ready)
                self.assertFalse(errors)
            finally:
                app.close()

    def test_edit_presets_and_qrz_lookup_visibility(self):
        import tkinter as tk
        from rotor_geo import Station
        from rotor_map import TileStore
        from rotor_pc import RotorApp

        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            errors = []
            root.report_callback_exception = lambda *exc: errors.append(exc)
            app = RotorApp(root, settings_dir=folder, simulate=True,
                           tile_store=TileStore(Path(folder) / 'tiles', online=False))
            try:
                root.update()
                app.apply_station(Station.from_values('PU2PTU', grid='GG66dr12'))
                app.edit_station(section='presets')
                panel = app.station_panel
                panel.preset_angles[0].set('361')
                self.assertFalse(panel.commit())
                panel.preset_angles[0].set('32,5')
                panel.preset_names[0].set('ABCDEFGH')
                self.assertFalse(panel.commit())
                panel.preset_names[0].set('WWWWWWW')
                self.assertTrue(panel.commit())
                self.assertEqual(app.preset_buttons[0].cget('text'), 'WWWWWWW\n32.5°')
                self.assertEqual(app.preset_buttons[1].cget('text'), '2\n—')
                saved = app.settings_store.load()
                self.assertEqual((saved['presets'][0], saved['preset_names'][0]), (32.5, 'WWWWWWW'))

                app.grid_destination.set('GG67aa42')
                self.assertIsNotNone(app.calculate_grid())
                app.lookup_mode_buttons['qrz'].invoke()
                self.assertNotIn('sidebar', panel.sections)
                app.edit_station(section='qrz')
                panel.show_qrz_lookup.set(False)
                self.assertTrue(panel.commit())
                root.update_idletasks()
                self.assertFalse(app.pointing_blocks['qrz'].winfo_ismapped())
                self.assertFalse(app.lookup_mode_buttons['qrz'].winfo_ismapped())
                self.assertEqual(app.lookup_mode.get(), 'grid')
                self.assertTrue(app.pointing_blocks['grid'].winfo_ismapped())
                self.assertTrue(app.lookup_mode_buttons['dxcc'].winfo_ismapped())
                self.assertTrue(app.move_button.winfo_ismapped())
                self.assertTrue(all(button.winfo_ismapped() for button in app.preset_buttons))
                self.assertFalse(app.settings_store.load()['show_qrz_lookup'])
                self.assertIsNotNone(app.visible_target())

                app.select_map_target(-22, -47)
                root.update_idletasks()
                self.assertEqual(app.map_panel.target_source, 'map')
                self.assertTrue(app.target_preview.winfo_ismapped())

                app.edit_station(section='qrz')
                self.assertFalse(panel.show_qrz_lookup.get())
                panel.show_qrz_lookup.set(True)
                self.assertTrue(panel.commit())
                root.update_idletasks()
                self.assertTrue(app.lookup_mode_buttons['qrz'].winfo_ismapped())
                self.assertTrue(app.settings_store.load()['show_qrz_lookup'])
                self.assertFalse(errors)
            finally:
                app.close()

    def test_qrz_account_check_uses_unapplied_credentials_and_ignores_edited_fields(self):
        from io import BytesIO
        import ssl
        import tkinter as tk
        from unittest.mock import patch
        from urllib.error import URLError
        from rotor_map import TileStore
        from rotor_pc import RotorApp

        def responses(*parts):
            return [BytesIO(b'<QRZDatabase>' + part + b'</QRZDatabase>') for part in parts]

        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            app = RotorApp(root, settings_dir=folder, tile_store=TileStore(Path(folder) / 'tiles', online=False))

            def finish_request():
                deadline = time.monotonic() + 2
                while app.lookup_busy and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.005)
                self.assertFalse(app.lookup_busy)

            try:
                app.edit_station(section='qrz')
                panel = app.station_panel
                panel.qrz_test_button.invoke()
                self.assertEqual(panel.qrz_test_status, 'qrz_need_both')
                panel.qrz_user.set('test-user')
                panel.qrz_password.set('test-password')
                session = b'<Session><Key>test-key</Key></Session>'
                position = b'<Callsign><grid>DM32af</grid></Callsign>'
                limited = b'<Session><Key>test-key</Key><SubExp>non-subscriber</SubExp></Session>'
                cases = (
                    ('qrz_test_ok', responses(session, position)),
                    ('qrz_test_limited', responses(limited, b'<Callsign/>')),
                    ('qrz_no_location', responses(session, b'<Callsign/>')),
                    ('qrz_auth', responses(b'<Session><Error>Password incorrect</Error></Session>')),
                    ('qrz_certificate', [URLError(ssl.SSLCertVerificationError('expired'))]),
                )
                for expected, replies in cases:
                    with self.subTest(status=expected), patch('rotor_network.urlopen', side_effect=replies):
                        panel.qrz_test_button.invoke()
                        self.assertEqual(panel.qrz_test_status, 'qrz_testing')
                        self.assertEqual(str(panel.qrz_test_button.cget('state')), 'disabled')
                        finish_request()
                        self.assertEqual(panel.qrz_feedback.get(), app.t(expected))
                        self.assertIsNone(app.qrz)
                        self.assertIsNone(app.map_panel.target)

                with patch('rotor_network.urlopen', side_effect=responses(session, position)):
                    panel.qrz_test_button.invoke()
                    panel.qrz_password.set('updated-password')
                    finish_request()
                    self.assertEqual(panel.qrz_test_status, '')
                self.assertTrue(panel.commit())
                self.assertEqual(app.qrz.username, 'test-user')
                self.assertEqual(panel.qrz_password.get(), '')
            finally:
                app.close()

    def test_qrz_password_replaced_in_settings_after_rejected_login(self):
        from io import BytesIO
        import tkinter as tk
        from unittest.mock import patch
        from urllib.error import HTTPError
        from rotor_geo import Station
        from rotor_map import TileStore
        from rotor_pc import RotorApp

        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            root.tk.call('tk', 'scaling', 2.0)
            app = RotorApp(root, simulate=True, settings_dir=folder,
                           tile_store=TileStore(Path(folder) / 'tiles', online=False))
            root.geometry('980x720')

            def pump(seconds=.18):
                end = time.monotonic() + seconds
                while time.monotonic() < end:
                    root.update()
                    time.sleep(.005)

            def response(body):
                return BytesIO(b'<QRZDatabase>' + body + b'</QRZDatabase>')

            try:
                pump(.4)
                app.body.sash_place(0, 630, 0)
                app.apply_station(Station.from_values('PU2PTU', grid='GG66dr'))
                app.callsign.set('PY2ABC')
                app.lookup_button.invoke()
                panel = app.station_panel
                root.update_idletasks()
                self.assertTrue(app.settings_open)
                self.assertEqual(panel.section, 'qrz')
                self.assertTrue(all(b.winfo_ismapped() and b.winfo_width() >= b.winfo_reqwidth()
                                    for b in panel.section_buttons.values()))
                self.assertTrue(panel.qrz_password_entry.cget('show'))
                panel.qrz_user.set('test-user')
                self.assertFalse(panel.commit())
                panel.qrz_password.set('mock-incorrect')
                self.assertTrue(panel.commit())
                rejected_client = app.qrz
                rejected = HTTPError('https://xmldata.qrz.com/xml/current/', 401, 'Unauthorized', {}, None)
                with patch('rotor_network.urlopen', side_effect=[rejected,
                        response(b'<Session><Key>example</Key></Session>'),
                        response(b'<Callsign><grid>GG67aa42</grid></Callsign>')]):
                    app.lookup_button.invoke()
                    pump()
                    self.assertTrue(app.qrz_auth_failed)
                    self.assertEqual(app.lookup_text.get(), app.t('qrz_auth'))
                    app.lookup_button.invoke()
                    self.assertTrue(app.settings_open)
                    self.assertEqual(panel.section, 'qrz')
                    self.assertEqual(panel.qrz_user.get(), 'test-user')
                    self.assertEqual(panel.qrz_password.get(), '')
                    panel.qrz_password.set('mock-correct')
                    self.assertTrue(panel.commit())
                    self.assertEqual(panel.qrz_password.get(), '')
                    self.assertIsNot(app.qrz, rejected_client)
                    app.lookup_busy = True
                    app.lookup_results.put((app.lookup_id, rejected_client, None, 'qrz_auth'))
                    app.poll_lookup()
                    self.assertFalse(app.qrz_auth_failed)
                    app.lookup_button.invoke()
                    pump()
                self.assertEqual(app.map_panel.target_label, 'PY2ABC')
                self.assertEqual(app.link.mode, 0)
                self.assertNotIn('mock-correct', app.settings_store.path.read_text(encoding='utf-8'))
                app.edit_station(section='qrz')
                panel.clear_qrz()
                self.assertTrue(panel.commit())
                self.assertIsNone(app.qrz)
            finally:
                app.close()

    @unittest.skipUnless(sys.platform=='win32','Consulta WM_GETICON exige Windows')
    def test_windows_title_icons(self):
        import tkinter as tk
        from rotor_windows import configure_window
        root=tk.Tk()
        try:
            configure_window(root)
            end=time.monotonic()+.4
            while time.monotonic()<end:
                root.update();time.sleep(.01)
            self.assertTrue(hasattr(root,'_rotor_native_icons'))
            native=root._rotor_native_icons
            hwnd=native.user.GetAncestor(root.winfo_id(),2)
            for kind,expected in enumerate(native.handles):
                actual=native.user.SendMessageW(hwnd,0x7F,kind,0)  # WM_GETICON
                self.assertEqual(actual,expected)
        finally:
            root.destroy()

    def test_map_grid_and_motor_controls(self):
        import tkinter as tk
        from rotor_pc import JOG_GREEN, PANEL, RotorApp, Status
        from rotor_geo import Station, locator_center, bearing_distance, bearing_tip, screen_point
        from rotor_map import TileStore
        from PIL import ImageTk
        with tempfile.TemporaryDirectory() as folder:
            root=tk.Tk()
            errors=[]
            root.report_callback_exception=lambda *exc:errors.append(exc)
            tiles=TileStore(Path(folder)/'tiles',online=False)
            app=RotorApp(root,simulate=True,settings_dir=folder,tile_store=tiles)
            def pump(seconds):
                end=time.monotonic()+seconds
                while time.monotonic()<end:
                    root.update();time.sleep(.01)
            try:
                pump(.4)
                self.assertTrue(app.ready)
                self.assertEqual(app.angle.get(), '')
                self.assertEqual(app.move_button.cget('state'), 'disabled')
                app.apply_station(Station.from_values('PU2PTU',grid='GG66dr'))
                app.grid_destination.set('GG67aa')
                az=app.calculate_grid()
                expected,_=bearing_distance(*locator_center('GG66dr'),*locator_center('GG67aa'))
                self.assertAlmostEqual(az,expected)
                self.assertEqual(app.angle.get(), '')
                self.assertEqual(app.link.mode,0)
                app.grid_destination.set('GG66xa')
                self.assertIsNone(app.map_panel.target)
                self.assertEqual(app.grid_move_button.cget('state'), 'disabled')
                app.move_grid()
                self.assertEqual(app.link.mode, 0)
                app.angle.set('150')
                app.grid_destination.set('GG67aa')
                app.calculate_grid()
                self.assertEqual(app.angle.get(), '150')
                app.move_grid();self.assertEqual(app.link.mode,3)
                app.stop();self.assertEqual(app.link.mode,0)
                app.start_jog(-1,'mouse');self.assertEqual(app.link.mode,2)
                self.assertEqual(app.left_button.cget('bg'), JOG_GREEN)
                self.assertEqual(app.right_button.cget('bg'), PANEL)
                app.right_button.event_generate('<ButtonRelease-1>');root.update()
                self.assertEqual(app.link.mode,0)
                self.assertEqual(app.left_button.cget('bg'), PANEL)
                app.start_jog(1, 'mouse')
                self.assertEqual(app.right_button.cget('bg'), JOG_GREEN)
                app.stop()
                self.assertEqual(app.right_button.cget('bg'), PANEL)
                # As setas nos campos e no controle de opacidade não iniciam JOG.
                for widget in (app.grid_entry, app.entry, app.map_panel.opacity_scale):
                    widget.focus_force();root.update()
                    app.key_start(None,-1)
                    self.assertEqual(app.link.mode,0)
                app.map_panel.set_opening(48);app.map_panel.change_opacity('24')
                app.apply_status(Status(325,325,88.5,0,0,0,None,0,0))
                root.update_idletasks();app.map_panel.redraw()
                station, view = app.map_panel.station, app.map_panel.view
                x,y = bearing_tip(screen_point(station.lat, station.lon, view, view.zoom, *app.map_panel.size()),
                                  335, 60)
                x,y=round(x),round(y)
                before=app.map_panel.base.getpixel((x,y))
                after=ImageTk.getimage(app.map_panel.photo).getpixel((x,y))
                expected=tuple(round(a*.76+b*.24) for a,b in zip(before,(22,133,237)))
                self.assertLessEqual(max(abs(a-b) for a,b in zip(after,expected)),2)
                app.save_settings()
                saved=app.settings_store.load()
                self.assertEqual(saved['station'].grid,'GG66dr')
                self.assertEqual(saved['target_grid'],'GG67aa')
                app.grid_destination.set('')
                app.apply_station(Station.from_values('Outra estação','-23','-47'))
                self.assertIsNone(app.map_panel.target)
                app.disconnect('reason_3')
                self.assertIsNone(app.map_panel.azimuth)
                self.assertEqual(app.motion_text.get(), app.t('no_telemetry'))
                self.assertEqual(app.move_button.cget('state'), 'disabled')
                self.assertFalse(errors)
            finally:
                app.close()
                try:root.update()
                except tk.TclError:pass

    def test_inline_settings_languages_and_speed(self):
        import tkinter as tk
        from rotor_pc import RotorApp,Status
        from rotor_geo import Station
        from rotor_map import TileStore
        from rotor_i18n import LANGUAGES
        with tempfile.TemporaryDirectory() as folder:
            root=tk.Tk();errors=[]
            root.report_callback_exception=lambda *exc:errors.append(exc)
            app=RotorApp(root,simulate=True,settings_dir=folder,
                         tile_store=TileStore(Path(folder)/'tiles',online=False))
            def pump(seconds=.15):
                end=time.monotonic()+seconds
                while time.monotonic()<end:root.update();time.sleep(.005)
            try:
                pump(.3);self.assertTrue(app.ready)
                self.assertEqual(app.speed_level,6)
                app.angle.set('135')
                app.speed_combo.current(2);app.change_speed()
                self.assertEqual(app.move_button.cget('state'),'disabled')
                pump();self.assertEqual(app.speed_level,3)
                self.assertIsNone(app.pending_speed)
                app.start_jog(1,'mouse');self.assertEqual(app.link.mode,2)
                app.edit_station();self.assertEqual(app.link.mode,0)
                pump();self.assertTrue(app.settings_open)
                self.assertEqual(app.left_button.cget('state'),'disabled')
                self.assertFalse(any(isinstance(w,tk.Toplevel) for w in root.winfo_children()))
                self.assertEqual(app.station_panel.winfo_toplevel(),root)
                self.assertFalse(app.map_panel.winfo_ismapped())
                app.station_panel.name.set('Rascunho')
                app.calculate_grid()
                self.assertEqual(app.station_panel.name.get(), 'Rascunho')
                app.apply_station(Station.from_values('PU2PTU', '-23', '-47'))
                app.station_panel.mode.set('grid')
                app.station_panel.update_mode()
                self.assertFalse(app.station_panel.commit())
                app.station_panel.mode.set('coords')
                app.station_panel.update_mode()
                app.station_panel.pick_button.invoke()
                pump()
                self.assertTrue(app.settings_open)
                self.assertEqual(app.left_button.cget('state'), 'disabled')
                canvas = app.map_panel.canvas
                canvas.event_generate('<ButtonPress-1>', x=170, y=175)
                canvas.event_generate('<ButtonRelease-1>', x=170, y=175)
                pump()
                self.assertTrue(app.station_panel.winfo_ismapped())
                self.assertEqual(app.station_panel.name.get(), 'Rascunho')
                self.assertTrue(app.station_panel.lat.get() and app.station_panel.lon.get())
                self.assertEqual(app.map_panel.station.lat, -23)
                app.station_panel.opening_value.set('361')
                self.assertFalse(app.station_panel.commit())
                self.assertTrue(app.station_panel.error_text.get())
                app.station_panel.opening_value.set('45')
                for language in LANGUAGES:
                    app.set_language(language);pump(.05)
                    self.assertEqual(app.stop_button.cget('text'),app.t('stop'))
                    self.assertEqual(app.station_panel.opening_value.get(),'45')
                    self.assertFalse(errors)
                self.assertTrue(app.station_panel.commit());pump()
                self.assertFalse(app.settings_open)
                self.assertEqual(app.map_panel.opening,45)
                self.assertEqual(app.settings_store.load()['language'],'ru')
                self.assertEqual(app.link.mode,0)
                app.apply_status(Status(120,120,34,5,0,0,None,0,9))
                self.assertEqual(app.left_button.cget('state'),'disabled')
                self.assertEqual(str(app.speed_combo.cget('state')),'disabled')
                self.assertEqual(app.stop_button.cget('state'),'normal')
                root.update_idletasks()
                self.assertEqual(app.left_panel.winfo_width(),390)
                self.assertGreater(app.map_panel.winfo_width(),850)
                self.assertFalse(errors)
            finally:
                app.close()
                try:root.update()
                except tk.TclError:pass

    def test_drag_global_zoom_and_click_target(self):
        import tkinter as tk
        from rotor_geo import Station
        from rotor_map import TileStore
        from rotor_pc import RotorApp

        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            app = RotorApp(root, True, settings_dir=folder, tile_store=TileStore(Path(folder) / 'tiles', online=False))
            try:
                root.update()
                time.sleep(.15)
                root.update()
                station = Station.from_values('Estação', '-23', '-47')
                app.apply_station(station)
                view = app.map_panel.current_view()
                canvas = app.map_panel.canvas
                canvas.event_generate('<ButtonPress-1>', x=160, y=160)
                canvas.event_generate('<B1-Motion>', x=250, y=170)
                canvas.event_generate('<ButtonRelease-1>', x=250, y=170)
                root.update()
                self.assertNotEqual(app.map_panel.current_view(), view)
                self.assertIsNone(app.map_panel.target)
                canvas.focus_force()
                root.update()
                view = app.map_panel.current_view()
                canvas.event_generate('<KeyPress-Right>')
                root.update()
                self.assertNotEqual(app.map_panel.current_view(), view)
                self.assertEqual(app.link.mode, 0)
                app.map_panel.center_button.invoke()
                self.assertAlmostEqual(app.map_panel.current_view().lon, station.lon)
                app.map_panel.zoom_by(-30)
                width, height = app.map_panel.size()
                x, y = int(width * .82), int(height * .35)
                canvas.event_generate('<ButtonPress-1>', x=x, y=y)
                canvas.event_generate('<ButtonRelease-1>', x=x, y=y)
                root.update()
                self.assertGreater(app.map_panel.target[4], 3000)
                self.assertEqual(app.link.mode, 0)
                app.map_panel.fit_button.invoke()
                self.assertTrue(app.map_panel.route)
                app.save_settings()
                self.assertEqual(app.settings_store.load()['target_point'], app.map_panel.target[1:3])
            finally:
                app.close()

    def test_fixed_motion_controls_at_windows_dpi_scales(self):
        import tkinter as tk
        from tkinter import font, ttk
        from rotor_geo import Station
        from rotor_i18n import LANGUAGES
        from rotor_map import SettingsStore, TileStore
        from rotor_pc import RotorApp, Status

        for dpi in (96, 120, 144):
            with self.subTest(dpi=dpi), tempfile.TemporaryDirectory() as folder:
                root = tk.Tk()
                initial_scale = root.tk.call('tk', 'scaling')
                root.tk.call('tk', 'scaling', dpi / 72)
                store = SettingsStore(folder)
                settings = store.load()
                settings['sidebar_width'] = 999
                settings['preset_names'][0] = 'WWWWWWW'
                settings['presets'][0] = 359.9
                settings['station'] = Station.from_values('PU2PTU', grid='GG66dr')
                store.save(settings)
                app = RotorApp(root, settings_dir=folder,
                               tile_store=TileStore(Path(folder) / 'tiles', online=False))
                try:
                    root.geometry('1800x850')
                    app.apply_status(Status(125, 125, 35, 0, 0, 0, None, 0, 0))
                    root.update()
                    self.assertEqual(app.left_panel.winfo_width(), app.sidebar_max_width)
                    _, sash_y = app.body.sash_coord(0)
                    app.body.sash_place(0, 1300, sash_y)
                    root.update()
                    self.assertEqual(app.left_panel.winfo_width(), app.sidebar_max_width)
                    app.body.sash_place(0, 0, sash_y)
                    root.update()
                    self.assertEqual(app.left_panel.winfo_width(), app.sidebar_min_width)
                    app.save_sidebar_width()
                    self.assertEqual(app.sidebar_width, app.sidebar_min_width)

                    widths = [button.winfo_width() for button in app.preset_buttons]
                    self.assertLessEqual(max(widths) - min(widths), 1)
                    self.assertEqual(len({button.winfo_height() for button in app.preset_buttons}), 1)
                    self.assertLessEqual(app.preset_font.measure('WWWWWWW'), widths[0] - 8)

                    app.edit_station(section='presets')
                    root.update()
                    panel = app.station_panel
                    self.assertEqual(panel.winfo_width(), app.settings_max_width)
                    fields = [widget for widget in panel.sections['presets'].winfo_children()
                              if isinstance(widget, ttk.Entry)]
                    self.assertEqual([int(field.cget('width')) for field in fields[:2]], [5, 7])
                    fixed_font = font.nametofont('TkFixedFont', root=root)
                    self.assertGreater(fields[0].winfo_width(), fixed_font.measure('301.6'))
                    self.assertGreater(fields[1].winfo_width(), fixed_font.measure('WWWWWWW'))
                    field_widths = [field.winfo_width() for field in fields]
                    root.geometry('980x720')
                    root.update()
                    self.assertEqual(panel.winfo_width(), app.right_host.winfo_width())
                    self.assertEqual([field.winfo_width() for field in fields], field_widths)
                    app.close_station()
                    app.body.sash_place(0, app.sidebar_max_width, sash_y)
                    app.left_canvas.yview_moveto(0)
                    app.select_map_target(-22, -47)
                    for language in LANGUAGES:
                        app.set_language(language)
                        root.update()
                        canvas = app.left_canvas
                        for control in (app.entry, app.move_button, *app.preset_buttons):
                            self.assertTrue(control.winfo_ismapped())
                            self.assertLessEqual(control.winfo_rooty() + control.winfo_height(),
                                                 canvas.winfo_rooty() + canvas.winfo_height())
                        header = app.toolbar
                        controls = (app.park_button, app.speed_panel, app.connect_button, app.settings_button)
                        for previous, current in zip(controls, controls[1:]):
                            self.assertLessEqual(previous.winfo_rootx() + previous.winfo_width(), current.winfo_rootx())
                        for button in controls:
                            self.assertTrue(button.winfo_ismapped())
                            self.assertGreaterEqual(button.winfo_width(), button.winfo_reqwidth())
                            self.assertLessEqual(button.winfo_rootx() + button.winfo_width(),
                                                 header.winfo_rootx() + header.winfo_width())
                        map_canvas = app.map_panel.canvas
                        self.assertTrue(app.target_preview.winfo_ismapped())
                        self.assertLess(map_canvas.winfo_rooty() + map_canvas.winfo_height(),
                                        app.path_button.winfo_rooty())
                        self.assertLessEqual(app.path_button.winfo_rooty() + app.path_button.winfo_height(),
                                             root.winfo_rooty() + root.winfo_height())
                    app.left_canvas.yview_moveto(1)
                    root.update_idletasks()
                    display = app.motion_label.master
                    azimuth = next(widget for widget in display.winfo_children()
                                   if str(widget.cget('textvariable')) == str(app.azimuth_text))
                    self.assertEqual(font.Font(root=root, font=azimuth.cget('font')).cget('size'), 42)
                    self.assertGreaterEqual(azimuth.winfo_width(), azimuth.winfo_reqwidth())
                    for button in (app.left_button, app.stop_button, app.right_button, app.grid_move_button):
                        self.assertTrue(button.winfo_ismapped())
                        self.assertLess(button.winfo_rooty() + button.winfo_height(),
                                        app.left_canvas.winfo_rooty())
                finally:
                    root.tk.call('tk', 'scaling', initial_scale)
                    app.close()

    def test_mouse_wheel_scrolls_only_the_panel_under_the_pointer(self):
        import tkinter as tk
        from rotor_geo import Station
        from rotor_map import TileStore
        from rotor_pc import RotorApp

        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            initial_scale = root.tk.call('tk', 'scaling')
            root.tk.call('tk', 'scaling', 144 / 72)
            app = RotorApp(root, settings_dir=folder,
                           tile_store=TileStore(Path(folder) / 'tiles', online=False))

            def wheel(widget, over, delta):
                widget.event_generate('<MouseWheel>', delta=delta,
                                      rootx=over.winfo_rootx() + over.winfo_width() // 2,
                                      rooty=over.winfo_rooty() + over.winfo_height() // 2)
                root.update_idletasks()

            try:
                root.geometry('980x720')
                app.apply_station(Station.from_values('PU2PTU', grid='GG66dr'))
                app.grid_destination.set('GG67aa')
                app.calculate_grid()
                root.update()
                left, panel = app.left_canvas, app.station_panel
                self.assertLess(left.yview()[1], 1)
                fixed_stop_y = app.stop_button.winfo_rooty()
                zoom = app.map_panel.current_view().zoom
                wheel(app.entry, app.entry, -120)
                sidebar_scroll = left.yview()
                self.assertGreater(sidebar_scroll[0], 0)
                self.assertEqual(app.stop_button.winfo_rooty(), fixed_stop_y)
                self.assertEqual(app.map_panel.current_view().zoom, zoom)

                # Wheel events sent to a focused field still use the pointer position.
                wheel(app.entry, app.map_panel.canvas, 120)
                self.assertEqual(left.yview(), sidebar_scroll)
                self.assertGreater(app.map_panel.current_view().zoom, zoom)
                wheel(app.stop_button, app.stop_button, 120)
                self.assertEqual(left.yview()[0], 0)

                self.assertFalse(app.log.winfo_ismapped())
                for angle in range(20):
                    app.log_message('move_requested', angle=angle)
                app.log_toggle.invoke()
                root.update()
                self.assertTrue(app.log.winfo_ismapped())
                initial_log_position = app.log.yview()
                self.assertGreater(initial_log_position[0], 0)
                self.assertIn(app.t('move_requested', angle=0), app.log.get('1.0', 'end'))
                wheel(app.log, app.log, 120)
                self.assertLess(app.log.yview()[0], initial_log_position[0])
                self.assertEqual(left.yview()[0], 0)
                app.log_toggle.invoke()
                root.update()
                self.assertFalse(app.log.winfo_ismapped())

                app.edit_station(section='station')
                panel.name.set('Rascunho')
                root.update()
                self.assertLess(panel.form.yview()[1], 1)
                wheel(app.entry, panel.name_entry, -120)
                station_scroll = panel.form.yview()
                self.assertGreater(station_scroll[0], 0)
                self.assertEqual(left.yview()[0], 0)
                self.assertEqual(panel.name.get(), 'Rascunho')
                wheel(panel.name_entry, app.stop_button, -120)
                self.assertGreater(left.yview()[0], 0)
                self.assertEqual(panel.form.yview(), station_scroll)

                panel.select_section('connection')
                root.update()
                protocol, baud = panel.protocol.get(), panel.baud.get()
                wheel(panel.protocol_combo, panel.protocol_combo, -120)
                self.assertEqual((panel.protocol.get(), panel.baud.get()), (protocol, baud))

                if root.tk.call('tk', 'windowingsystem') == 'x11':
                    app.close_station()
                    left.yview_moveto(0)
                    root.update()
                    app.entry.event_generate('<Button-5>', x=10, y=10,
                                             rootx=app.entry.winfo_rootx() + 10,
                                             rooty=app.entry.winfo_rooty() + 10)
                    self.assertGreater(left.yview()[0], 0)
            finally:
                root.tk.call('tk', 'scaling', initial_scale)
                app.close()


if __name__=='__main__':unittest.main()
