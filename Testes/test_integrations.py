"""Contratos dos perfis Yaesu, dos datagramas N1MM+ e da consulta QRZ.com."""
from io import BytesIO
import os
from pathlib import Path
import select
import ssl
import sys
import threading
import time
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'Windows'))
import rotor_pc as pc
from rotor_geo import locator_center
from rotor_gs232 import GsPosition, SerialSettings, parse_gs_position
from rotor_network import (QRZ_AGENT, QRZ_TEST_CALL, QRZ_TIMEOUT, CallsignTarget, QrzClient, inside_beam,
                           n1mm_command, parse_udp_port)


class IntegrationsTests(unittest.TestCase):
    def test_gs_position_variants_and_settings_defaults(self):
        self.assertEqual(parse_gs_position('+0135', 'GS-232A'), GsPosition(135))
        self.assertEqual(parse_gs_position('AZ=410', 'GS-232B').azimuth, 50)
        self.assertIsNone(parse_gs_position('AZ=135', 'GS-232A'))
        self.assertIsNone(parse_gs_position('AZ=451', 'GS-232B'))
        self.assertEqual(SerialSettings.load(None), SerialSettings())
        self.assertEqual(SerialSettings.load({'protocol':'GS-232B'}).baud, 9600)

    def test_n1mm_azimuth_and_stop_packets(self):
        point = b'<N1MMRotor><rotor>Main</rotor><goazi>5.0</goazi><freqband>144</freqband></N1MMRotor>\x00'
        stop = b'<N1MMRotor><stop><rotor>Main</rotor><freqband>144</freqband></stop></N1MMRotor>'
        self.assertEqual(n1mm_command(point, 'main').heading, 5)
        self.assertIsNone(n1mm_command(stop, 'main').heading)
        self.assertIsNone(n1mm_command(point, 'Other'))
        self.assertIsNone(n1mm_command(point.replace(b'5.0', b'nan')))
        self.assertIsNone(n1mm_command(b'<N1MMRotor><goazi>5'))

    def test_n1mm_udp_port_range_and_integer_validation(self):
        for value, port in (('1', 1), (12040, 12040), (' 12041 ', 12041), ('65535', 65535)):
            self.assertEqual(parse_udp_port(value), port)
        for value in ('', 0, -1, 65536, '12040.5', True, None):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'n1mm_invalid_port'):
                parse_udp_port(value)

    def test_inside_beam_when_target_crosses_north(self):
        self.assertTrue(inside_beam(350, 5, 30))
        self.assertFalse(inside_beam(350, 6, 30))
        self.assertTrue(inside_beam(15, 195, 360))

    def test_qrz_session_renewal_and_position_fields(self):
        client = QrzClient('station', 'mock password')
        responses = [
            b'<Session><Key>test1</Key></Session>',
            b'<Session><Error>Session Timeout</Error></Session>',
            b'<Session><Key>test2</Key></Session>',
            b'<Session><Key>test2</Key></Session><Callsign><lat>-23.5</lat><lon>-47.4</lon><grid>GG66dr12</grid></Callsign>',
            b'<Session><Key>test2</Key></Session><Callsign><grid>GG66dr12</grid></Callsign>',
            b'<Session><Error>Not found</Error><Key>test2</Key></Session>',
        ]
        with patch('rotor_network.urlopen', side_effect=[BytesIO(
                b'<QRZDatabase xmlns="http://xmldata.qrz.com">' + body + b'</QRZDatabase>')
                for body in responses]) as urlopen:
            self.assertEqual(client.find('pu2ptu'), CallsignTarget('PU2PTU', -23.5, -47.4))
            self.assertEqual(client.find('PU2PTU'), CallsignTarget('PU2PTU', *locator_center('GG66dr12')))
            with self.assertRaisesRegex(ValueError, 'qrz_not_found'):
                client.find('PU2PTU')
        requests = [call.args[0] for call in urlopen.call_args_list]
        self.assertTrue(all(req.get_method() == 'POST' for req in requests))
        self.assertTrue(all(req.get_header('User-agent') == QRZ_AGENT for req in requests))
        self.assertTrue(all(call.kwargs['timeout'] == QRZ_TIMEOUT for call in urlopen.call_args_list))
        self.assertEqual(parse_qs(requests[3].data.decode()), {'s':['test2'], 'callsign':['PU2PTU']})

    def test_qrz_reports_subscription_only_when_location_is_unavailable(self):
        client = QrzClient('test-user', 'test-password')
        responses = [
            b'<Session><Key>test</Key><SubExp>non-subscriber</SubExp></Session>',
            b'<Session><Key>test</Key></Session>',
            b'<Session><Key>test</Key></Session><Callsign><call>PY2CAF</call></Callsign>',
            b'<Session><Key>test</Key></Session><Callsign><grid>GG67aa42</grid></Callsign>',
            b'<Session><Key>test</Key><SubExp>31 Dec 2099</SubExp></Session><Callsign/>',
        ]
        with patch('rotor_network.urlopen', side_effect=[BytesIO(b'<QRZDatabase>' + body + b'</QRZDatabase>')
                                                       for body in responses]):
            for _ in range(2):
                with self.assertRaisesRegex(ValueError, 'qrz_subscription'):
                    client.find('PY2CAF')
            self.assertEqual(client.find('PY2CAF'), CallsignTarget('PY2CAF', *locator_center('GG67aa42')))
            with self.assertRaisesRegex(ValueError, 'qrz_no_location'):
                client.find('PY2CAF')

    def test_qrz_account_test_uses_a_new_session_and_windows_certificate_validation(self):
        client = QrzClient('test-user', 'test-password')
        client._key = 'active-session'
        native_context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        truststore = Mock()
        truststore.SSLContext.return_value = native_context
        responses = (
            b'<Session><Key>test-session</Key></Session>',
            b'<Session><Key>test-session</Key></Session><Callsign><grid>DM32af</grid></Callsign>',
        )
        with (patch.dict(sys.modules, {'truststore': truststore}),
              patch('rotor_network.sys.platform', 'win32'),
              patch('rotor_network.urlopen', side_effect=[BytesIO(b'<QRZDatabase>' + body + b'</QRZDatabase>')
                                                         for body in responses]) as urlopen):
            self.assertEqual(client.test_account(), CallsignTarget(QRZ_TEST_CALL, *locator_center('DM32af')))

        self.assertEqual(client._key, 'active-session')
        self.assertEqual(truststore.SSLContext.call_count, 2)
        self.assertTrue(all(call.args == (ssl.PROTOCOL_TLS_CLIENT,) for call in truststore.SSLContext.call_args_list))
        self.assertTrue(all(call.kwargs['context'] is native_context for call in urlopen.call_args_list))
        self.assertEqual(parse_qs(urlopen.call_args_list[0].args[0].data.decode())['username'], ['test-user'])
        self.assertEqual(parse_qs(urlopen.call_args_list[1].args[0].data.decode()),
                         {'s': ['test-session'], 'callsign': [QRZ_TEST_CALL]})

    def test_qrz_distinguishes_timeout_connection_and_invalid_responses(self):
        cases = (
            (TimeoutError(), 'qrz_timeout'),
            (URLError(TimeoutError()), 'qrz_timeout'),
            (URLError('offline'), 'qrz_connection'),
            (ssl.SSLCertVerificationError('expired'), 'qrz_certificate'),
            (URLError(ssl.SSLCertVerificationError('expired')), 'qrz_certificate'),
            (HTTPError('https://xmldata.qrz.com/xml/current/', 401, 'Unauthorized', {}, None), 'qrz_auth'),
            (HTTPError('https://xmldata.qrz.com/xml/current/', 403, 'Forbidden', {}, None), 'qrz_http_forbidden'),
            (BytesIO(b'<html>unexpected response</html>'), 'qrz_response'),
            (BytesIO(b'<QRZDatabase><Session/></QRZDatabase>'), 'qrz_response'),
        )
        for response, key in cases:
            with self.subTest(key=key), patch('rotor_network.urlopen', side_effect=[response]):
                with self.assertRaisesRegex(ValueError, key):
                    QrzClient('test-user', 'test-password').find('PY2CAF')


@unittest.skipUnless(os.name == 'posix' and pc.serial is not None, 'Requer PTY Linux e pySerial')
class GsTransportTests(unittest.TestCase):
    def test_both_yaesu_protocols_on_a_serial_port(self):
        import pty

        for protocol, response in (('GS-232A', b'+0135\r\n'), ('GS-232B', b'AZ=135\r\n')):
            with self.subTest(protocol=protocol):
                master, slave = pty.openpty()
                finished = threading.Event()
                commands = []
                link = pc.ControllerLink(os.ttyname(slave), 9600, protocol)

                def controller():
                    frame = b''
                    while not finished.is_set():
                        if not select.select([master], [], [], .02)[0]:
                            continue
                        frame += os.read(master, 128)
                        while b'\r' in frame:
                            command, frame = frame.split(b'\r', 1)
                            commands.append(command)
                            if command == b'C':
                                os.write(master, response[:3])
                                os.write(master, response[3:])

                thread = threading.Thread(target=controller, daemon=True)
                thread.start()
                try:
                    deadline = time.monotonic() + 2
                    while time.monotonic() < deadline:
                        kind, data = link.events.get(timeout=1)
                        if kind == 'status':
                            break
                        self.assertNotEqual(kind, 'error', data)
                    self.assertEqual(data, GsPosition(135))
                    self.assertTrue(link.verified)
                    link.send('MOVE,205.6')
                    self.wait_for(lambda: b'M206' in commands)
                    link.send('JOG,L')
                    self.wait_for(lambda: b'L' in commands)
                    self.wait_for(lambda: b'S' in commands[commands.index(b'L')+1:])
                    link.send('JOG,R')
                    self.wait_for(lambda: b'R' in commands)
                    link.send('STOP')
                    self.wait_for(lambda: b'S' in commands[commands.index(b'R')+1:])
                finally:
                    link.close()
                    link.thread.join(timeout=1)
                    finished.set()
                    thread.join(timeout=1)
                    os.close(master)
                    os.close(slave)

    def wait_for(self, check):
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline:
            if check():
                return
            time.sleep(.01)
        self.fail('Comando esperado não recebido')
