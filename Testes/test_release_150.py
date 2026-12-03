"""Regressões de apontamento e interoperabilidade do Rotor PU2PTU 1.5."""
import os
from pathlib import Path
import select
import socket
import struct
import sys
import tempfile
import time
import traceback
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'Windows'))

from rotor_dxcc import DxccCatalog
from rotor_geo import Station, path_headings
from rotor_gs232 import GsPosition, default_baud
from rotor_map import SettingsStore, TileStore
from rotor_network import N1MM_FEEDBACK_PORT, WSJTX_MAGIC, n1mm_socket, wsjtx_message
from rotor_pc import ControllerLink, RotorApp, Status, serial
from rotor_pointing import PU2PTU_TRAVEL, antenna_azimuth, mechanical_target
from rotor_rotctld import RotctldServer
from rotor_serial_profiles import PROFILES, SPID_QUERY, SPID_STOP, SerialPositionReader


def wsjtx_status(call=b'PY2ABC', grid=b'GG67aa', schema=3):
    def text(value):
        return struct.pack('>I', len(value)) + value

    return (struct.pack('>III', WSJTX_MAGIC, schema, 1) + text(b'WSJT-X') + struct.pack('>Q', 144174000)
            + b''.join(map(text, (b'FT8', call, b'-10', b'FT8'))) + bytes(3) + struct.pack('>II', 1234, 1234)
            + b''.join(map(text, (b'PU2PTU', b'GG66dr', grid))) + b'\x00')


def free_port(transport):
    with socket.socket(socket.AF_INET, transport) as listener:
        listener.bind(('127.0.0.1', 0))
        return listener.getsockname()[1]


class PointingTests(unittest.TestCase):
    def test_offset_reverse_and_mechanical_boundaries(self):
        self.assertEqual(antenna_azimuth(350, 20), 10)
        self.assertEqual(antenna_azimuth(5, -15), 350)
        self.assertEqual(antenna_azimuth(0, 0), 0)
        self.assertEqual(mechanical_target(0, 0, PU2PTU_TRAVEL, 359), 360)
        self.assertEqual(mechanical_target(5, 10, PU2PTU_TRAVEL, 0), 355)
        self.assertEqual(mechanical_target(7, 10, PU2PTU_TRAVEL, 0), -3)
        self.assertEqual(mechanical_target(359, -10, (0, 360), 1), 9)
        self.assertEqual(mechanical_target(170, 0, (0, 360), 351, bidirectional=True), 350)
        self.assertEqual(mechanical_target(170, 0, (0, 360), 351), 170)
        self.assertEqual(mechanical_target(175, 0, (0, 360), 1, bidirectional=True), 175)
        self.assertIsNone(mechanical_target(359, 0, (10, 180), 30))
        self.assertEqual(mechanical_target(359.8, 0, (0, 360), 0, step=1), 0)

    def test_routes_cross_north_and_reject_ambiguous_points(self):
        short, long = path_headings(-23, -47, -10, -47)
        self.assertAlmostEqual(short[0], 0)
        self.assertAlmostEqual(long[0], 180)
        self.assertGreater(long[1], 38000)
        self.assertLess(short[1], 1500)
        with self.assertRaisesRegex(ValueError, 'antipodal_target'):
            path_headings(-23, -47, 23, 133)
        with self.assertRaisesRegex(ValueError, 'coincide'):
            path_headings(-23, -47, -23, -47)
        with self.assertRaises(ValueError):
            path_headings(95, -47, -23, -47)

    def test_dxcc_dataset_offline_search_ambiguity_and_signed_longitude(self):
        catalog = DxccCatalog()
        self.assertGreaterEqual(len(catalog.entries), 340)
        brazil, = catalog.search('PY2')
        self.assertEqual((brazil.code, brazil.point), (108, (-10, -53)))
        self.assertEqual(catalog.search('DXCC 108'), [brazil])
        self.assertEqual(catalog.search('Brazil'), [brazil])
        self.assertEqual([e.code for e in catalog.search('Fiji')], [176])
        self.assertEqual([e.code for e in catalog.search('Canada')], [1])
        self.assertEqual({e.code for e in catalog.search('3D2')}, {176, 460, 489})
        self.assertEqual([e.code for e in catalog.search('3D2/r')], [460])
        self.assertEqual(catalog.search('???'), [])
        with tempfile.TemporaryDirectory() as directory:
            invalid = Path(directory) / 'cty.csv'
            invalid.write_text('invalid override')
            self.assertEqual(DxccCatalog(invalid).search('PY2'), [brazil])


class ExternalProtocolTests(unittest.TestCase):
    def test_wsjtx_status_only_resolves_selected_dx(self):
        for schema in (2, 3):
            message = wsjtx_message(wsjtx_status(schema=schema))
            self.assertEqual((message.kind, message.call, message.grid), (1, 'PY2ABC', 'GG67aa'))
        self.assertEqual(wsjtx_message(wsjtx_status(grid=b'ZZ00')).grid, '')
        self.assertEqual(wsjtx_message(wsjtx_status(grid=b'GG')).grid, '')
        self.assertEqual(wsjtx_message(wsjtx_status(call=b'bad call')).call, '')
        self.assertIsNone(wsjtx_message(wsjtx_status()[:-5]))
        self.assertIsNone(wsjtx_message(wsjtx_status(schema=99)))
        decode = bytearray(wsjtx_status())
        decode[11] = 2
        self.assertIsNone(wsjtx_message(decode))

    def test_rotctld_accepts_fragmented_coalesced_and_extended_frames(self):
        server = RotctldServer('127.0.0.1', 0)
        closed = []
        commands = []

        def handle(client, command, args):
            commands.append((command, args))
            if command == 'get_pos':
                return 0, (('Azimuth', '35.000000'), ('Elevation', '10.000000'))
            return 0, ()

        try:
            with socket.create_connection(server.listener.getsockname(), timeout=1) as client:
                server.poll(handle, closed.append)
                client.sendall(b'P 36')
                server.poll(handle, closed.append)
                self.assertEqual(commands, [])
                client.sendall(b'0 5\r\np\n+\\get_pos\n|S\nP nan 5\n?\n')
                server.poll(handle, closed.append)
                expected = (
                    b'RPRT 0\n35.000000\n10.000000\nget_pos:\nAzimuth: 35.000000\n'
                    b'Elevation: 10.000000\nRPRT 0\nstop:|RPRT 0\nRPRT -1\nRPRT -4\n'
                )
                self.assertEqual(client.makefile('rb').read(len(expected)), expected)
                self.assertEqual(commands[0], ('set_pos', ('360', '5')))
                client.sendall(b'p\nq\nP 10 0\n')
                server.poll(handle, closed.append)
                self.assertEqual(client.makefile('rb').read(), b'35.000000\n10.000000\n')
                self.assertEqual(commands[-1], ('get_pos', ()))
                self.assertEqual(len(closed), 1)
        finally:
            server.close(closed.append)

    def test_new_serial_profile_encodings_and_frame_validation(self):
        self.assertEqual(default_baud('DCU-1'), 4800)
        self.assertEqual(default_baud('EasyComm II'), 9600)
        self.assertEqual(default_baud('SPID Rot1Prog'), 1200)
        self.assertEqual(PROFILES['DCU-1'].move(25), b'AP1025;AM1;')
        self.assertEqual(PROFILES['DCU-1'].stop, b'AS1;')
        self.assertIsNone(PROFILES['DCU-1'].query)
        self.assertEqual(PROFILES['EasyComm II'].move(12.3), b'AZ12.3\n')
        self.assertEqual(PROFILES['SPID Rot1Prog'].move(-20), b'W3400' + bytes(6) + b'/ ')
        response = b'W\x03\x04\x00 '
        for protocol, samples, angle in (
            ('DCU-1 (AI1)', (b';xxx;2', b'15'), 215),
            ('EasyComm II', (b'AZ=980\nAZ=12', b'.3 EL4.5\r\n'), 12.3),
            ('SPID Rot1Prog', (b'Wbad ' + response[:3], response[3:]), -20),
        ):
            with self.subTest(protocol=protocol):
                reader = SerialPositionReader(protocol)
                self.assertEqual(list(reader.feed(samples[0])), [])
                self.assertEqual(list(reader.feed(samples[1])), [GsPosition(angle)])
        for protocol in ('DCU-1', 'EasyComm II', 'SPID Rot1Prog'):
            with self.assertRaisesRegex(ValueError, 'unreachable_angle'):
                PROFILES[protocol].move(999)

    @unittest.skipUnless(os.name == 'posix' and serial is not None, 'Requer PTY Linux e pySerial')
    def test_write_only_dcu_reports_connection_without_inventing_a_position(self):
        import pty

        master, slave = pty.openpty()
        link = ControllerLink(os.ttyname(slave), 4800, 'DCU-1')
        try:
            self.assertEqual(link.events.get(timeout=1), ('opened', None))
            self.assertTrue(link.verified)
            self.assertTrue(link.send('MOVE,135'))
            wire = bytearray()
            deadline = time.monotonic() + .6
            expected = b'AP1135;AM1;'
            while len(wire) < len(expected) and time.monotonic() < deadline:
                if select.select([master], [], [], .03)[0]:
                    wire.extend(os.read(master, 128))
            self.assertEqual(wire, expected)
            link.send('STOP')
            self.assertTrue(select.select([master], [], [], .6)[0])
            self.assertEqual(os.read(master, 32), b'AS1;')
            self.assertTrue(link.events.empty())
        finally:
            link.close()
            link.thread.join(timeout=1)
            os.close(slave)
            os.close(master)

    @unittest.skipUnless(os.name == 'posix' and serial is not None, 'Requer PTY Linux e pySerial')
    def test_serial_protocol_simulators_and_telemetry_timeout(self):
        import pty

        cases = (
            ('DCU-1 (AI1)', b'AI1;', b';135', b'AP1205;AM1;', b';'),
            ('EasyComm II', b'AZ\n', b'AZ135.0\n', b'AZ205.0\n', b'SA\n'),
            ('SPID Rot1Prog', SPID_QUERY, b'W\x04\x09\x05 ', b'W5650' + bytes(6) + b'/ ', SPID_STOP),
        )
        for protocol, query, reply, move, stop in cases:
            with self.subTest(protocol=protocol):
                master, slave = pty.openpty()
                link = ControllerLink(os.ttyname(slave), default_baud(protocol), protocol)
                wire = b''

                def await_wire(pattern, timeout=2):
                    nonlocal wire
                    deadline = time.monotonic() + timeout
                    while pattern not in wire and time.monotonic() < deadline:
                        if select.select([master], [], [], .03)[0]:
                            wire += os.read(master, 128)
                    self.assertIn(pattern, wire)
                    wire = wire.split(pattern, 1)[1]

                try:
                    link.events.get(timeout=1)
                    await_wire(query)
                    os.write(master, reply[:2])
                    os.write(master, reply[2:])
                    self.assertEqual(link.events.get(timeout=1), ('status', GsPosition(135)))
                    await_wire(stop)
                    self.assertTrue(link.send('MOVE,205'))
                    await_wire(move)
                    link.send('STOP')
                    await_wire(stop)
                    self.assertEqual(link.events.get(timeout=2), ('error', 'telemetry_missing'))
                finally:
                    link.close()
                    link.thread.join(timeout=1)
                    os.close(slave)
                    os.close(master)


@unittest.skipUnless(os.environ.get('ROTOR_TEST_UI') == '1', 'Requer display com Tk')
class ReleaseInterfaceTests(unittest.TestCase):
    def test_preview_park_and_network_ownership(self):
        import tkinter as tk

        tcp_port = free_port(socket.SOCK_STREAM)
        wsjtx_port = free_port(socket.SOCK_DGRAM)
        n1mm_port = free_port(socket.SOCK_DGRAM)
        with tempfile.TemporaryDirectory() as folder:
            store = SettingsStore(folder)
            settings = store.load()
            settings.update(station=Station.from_values('PU2PTU', -23, -47), park_azimuth=8, azimuth_offset=10,
                            bidirectional=True, rotctld_enabled=True, rotctld_port=tcp_port, rotctld_elevation=12,
                            wsjtx_enabled=True, wsjtx_port=wsjtx_port, n1mm_enabled=True, n1mm_port=n1mm_port,
                            n1mm_feedback='127.0.0.1', n1mm_name='Main')
            store.save(settings)
            root = tk.Tk()
            errors = []
            root.report_callback_exception = lambda *exc: errors.append(exc)
            app = RotorApp(root, simulate=True, settings_dir=folder,
                           tile_store=TileStore(Path(folder) / 'tiles', online=False))

            def pump(seconds=.16):
                end = time.monotonic() + seconds
                while time.monotonic() < end:
                    root.update()
                    time.sleep(.005)

            def request(client, command):
                client.sendall(command)
                pump(.12)
                return client.recv(1024)

            try:
                pump(.35)
                self.assertTrue(app.ready)
                app.link.position = 358
                pump()
                self.assertEqual(app.current_azimuth(), 8)
                app.select_map_target(-10, -47)
                self.assertEqual(app.map_panel.path_index, 0)
                app.path_button.invoke()
                self.assertEqual(app.map_panel.path_index, 1)
                self.assertEqual(app.link.mode, 0)
                app.move_grid()
                self.assertAlmostEqual(app.link.target, 170)
                app.stop()
                app.park_button.invoke()
                self.assertEqual(app.link.target, 358)
                app.stop()
                app.lookup_mode_buttons['dxcc'].invoke()
                app.dxcc_query.set('3D2')
                app.dxcc_button.invoke()
                self.assertEqual(app.dxcc_error, 'dxcc_ambiguous')
                app.dxcc_query.set('PY2')
                app.dxcc_button.invoke()
                self.assertEqual(app.map_panel.target_source, 'dxcc')
                self.assertIn(app.t('dxcc_approximate'), app.grid_result.get())
                self.assertEqual(app.link.mode, 0)

                app.edit_station(section='n1mm')
                app.station_panel.network_options['n1mm'][2].set('0.0.0.0')
                self.assertTrue(app.station_panel.commit())
                self.assertEqual(app.n1mm.getsockname(), ('0.0.0.0', n1mm_port))
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as lan_peer:
                    lan_peer.bind(('127.0.0.2', 0))
                    lan_peer.sendto(b'<N1MMRotor><rotor>Main</rotor><goazi>bad</goazi></N1MMRotor>',
                                    ('127.0.0.1', n1mm_port))
                    pump()
                    self.assertIsNone(app.n1mm_last)
                    lan_peer.sendto(b'<N1MMRotor><rotor>Main</rotor><goazi>170</goazi></N1MMRotor>',
                                    ('127.0.0.1', n1mm_port))
                    pump()
                    self.assertEqual(app.n1mm_last[0], '127.0.0.2')
                    self.assertEqual(app.link.mode, 3)
                    lan_peer.sendto(b'<N1MMRotor><stop><rotor>Main</rotor></stop></N1MMRotor>',
                                    ('127.0.0.1', n1mm_port))
                    pump()
                    self.assertEqual(app.link.mode, 0)
                app.link.position = 358
                pump()

                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
                    sender.sendto(wsjtx_status(), ('127.0.0.1', wsjtx_port))
                    pump()
                    self.assertEqual(app.link.mode, 0)
                    self.assertEqual(app.wsjtx_selection.grid, 'GG67aa')
                    app.wsjtx_preview_button.invoke()
                    self.assertEqual(app.map_panel.target_source, 'wsjtx')
                    self.assertEqual(app.link.mode, 0)
                    sender.sendto(wsjtx_status(call=b'', grid=b''), ('127.0.0.1', wsjtx_port))
                    pump()
                    self.assertIsNone(app.visible_target())

                with socket.create_connection(('127.0.0.1', tcp_port), timeout=1) as owner, \
                     socket.create_connection(('127.0.0.1', tcp_port), timeout=1) as second, \
                     n1mm_socket(N1MM_FEEDBACK_PORT) as feedback, \
                     socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
                    capabilities = request(owner, b'\\dump_caps\n')
                    self.assertIn(b'Rot type: Azimuth\n', capabilities)
                    self.assertIn(b'Can park: Y\n', capabilities)
                    self.assertEqual(request(owner, b'p\n'), b'8.000000\n12.000000\n')
                    self.assertEqual(request(owner, b'P 90 40\n'), b'RPRT 0\n')
                    self.assertTrue(app.tracking_label.winfo_ismapped())
                    self.assertIn('127.0.0.1', app.tracking_text.get())
                    self.assertEqual(request(second, b'P 190 0\n'), b'RPRT -9\n')
                    self.assertAlmostEqual(app.link.target, 260)
                    with patch.object(app.link, 'send', wraps=app.link.send) as send:
                        self.assertEqual(request(owner, b'P 90.5 50\nP 90.8 55\n'),
                                         b'RPRT 0\nRPRT 0\n')
                        pump(.55)
                        self.assertFalse(any(call.args[0].startswith('MOVE,') for call in send.call_args_list))
                    self.assertTrue(feedback.recvfrom(128)[0].startswith(b'Main@'))
                    sender.sendto(b'<N1MMRotor><rotor>Main</rotor><goazi>155</goazi></N1MMRotor>',
                                  ('127.0.0.1', n1mm_port))
                    pump()
                    self.assertIsNotNone(app.tracking_owner)
                    app.stop()
                    self.assertEqual(app.link.mode, 0)
                    self.assertEqual(request(owner, b'P 110 30\n'), b'RPRT -9\n')
                    app.rearm_tracking()
                    self.assertEqual(request(second, b'K\n'), b'RPRT 0\n')
                    second.sendall(b'q\n')
                    pump()
                    self.assertIsNone(app.tracking_owner)
                    self.assertEqual(app.link.mode, 0)
                    self.assertEqual(request(owner, b'P 100 15\n'), b'RPRT 0\n')
                    app.poll_tracking(time.monotonic() + 10)
                    self.assertIsNone(app.tracking_owner)
                    self.assertEqual(app.link.mode, 0)
                    self.assertEqual(request(owner, b'P 100 15\n'), b'RPRT 0\n')
                    app.apply_status(Status(358, 358, 96, 4, 0, 0, None, 0, 4))
                    self.assertIsNone(app.tracking_owner)
                    self.assertTrue(app.tracking_paused)
                    self.assertIn(app.t('mode_4'), app.motion_text.get())
                self.assertFalse(errors, "\n".join("".join(traceback.format_exception(*exc)) for exc in errors))
            finally:
                app.close()
