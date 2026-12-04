"""Mensagens do N1MM+ e consulta da localização de estações no QRZ.com."""
from dataclasses import dataclass
from http.client import HTTPException
from ipaddress import IPv4Address
import re
import socket
import ssl
import struct
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from rotor_geo import canonical_locator, locator_center, number
from rotor_pointing import angular_difference

LOCALHOST = '127.0.0.1'
N1MM_PORT = 12040
N1MM_FEEDBACK_PORT = 13010
WSJTX_PORT = 2237
WSJTX_MAGIC = 0xADBCCBDA
WSJTX_TIMEOUT = 45
QRZ_URL = 'https://xmldata.qrz.com/xml/current/'
QRZ_AGENT = 'RotorPU2PTU/1.5.2'
QRZ_TIMEOUT = 15
QRZ_TEST_CALL = 'AA7BQ'  # Indicativo de exemplo da especificação XML do QRZ.com.


@dataclass(frozen=True)
class N1mmCommand:
    heading: float | None  # None representa um comando de parada válido.
    bidirectional: bool = False
    name: str = ''


def n1mm_command(packet, rotor_name=''):
    if len(packet) > 1024:
        return None
    try:
        root = ElementTree.fromstring(packet.rstrip(b'\x00'))
    except (ElementTree.ParseError, LookupError, ValueError):
        return None
    if root.tag != 'N1MMRotor':
        return None
    stop = root.find('stop')
    command = stop if stop is not None else root
    name = command.findtext('rotor', '').strip()
    if rotor_name and name.casefold() != rotor_name.casefold():
        return None
    if stop is not None:
        return N1mmCommand(None, name=name)
    try:
        heading = number(command.findtext('goazi'), 0, 450, 'Azimute')
    except ValueError:
        return None
    flag = command.findtext('bidirectional', '').strip().casefold() in ('1', '-1', 'true')
    return N1mmCommand(heading if heading <= 360 else heading % 360, flag, name)


def parse_udp_port(value):
    text = str(value).strip()
    if re.fullmatch(r'[0-9]{1,5}', text):
        port = int(text)
        if 1 <= port <= 65535:
            return port
    raise ValueError('n1mm_invalid_port')


def parse_ipv4(value):
    try:
        return str(IPv4Address(str(value).strip()))
    except ValueError as exc:
        raise ValueError('invalid_ipv4') from exc


def n1mm_socket(port=N1MM_PORT, host=LOCALHOST):
    listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        listener.bind((host, port))
        listener.setblocking(False)
    except OSError:
        listener.close()
        raise
    return listener


def n1mm_feedback(name, azimuth):
    if name and not any(c in name for c in '@\r\n'):
        return f'{name}@{azimuth:.1f}'.encode('utf-8')
    return None


def inside_beam(heading, target, opening):
    return angular_difference(heading, target) <= opening / 2


@dataclass(frozen=True)
class WsjtxMessage:
    kind: int
    instance: str
    call: str = ''
    grid: str = ''


class WsjtxReader:
    def __init__(self, data):
        self.data = data
        self.offset = 0

    def take(self, length):
        end = self.offset + length
        if end > len(self.data):
            raise ValueError
        result = self.data[self.offset:end]
        self.offset = end
        return result

    def text(self):
        size, = struct.unpack('>I', self.take(4))
        return '' if size == 0xFFFFFFFF else self.take(size).decode('utf-8')


def wsjtx_message(packet):
    if not 16 <= len(packet) <= 4096:
        return None
    reader = WsjtxReader(packet)
    magic, schema, kind = struct.unpack('>III', reader.take(12))
    if magic != WSJTX_MAGIC or schema not in (2, 3) or kind not in (0, 1, 6):
        return None
    try:
        instance = reader.text()
        if not instance or len(instance) > 128:
            return None
        if kind != 1:
            return WsjtxMessage(kind, instance)
        reader.take(8)  # Frequência.
        reader.text()  # Modo.
        call = reader.text()
        reader.text()  # Relatório.
        reader.text()  # Modo TX.
        if any(flag not in (0, 1) for flag in reader.take(3)):
            return None
        reader.take(8)  # Deslocamentos RX/TX.
        reader.text()  # Indicativo local.
        reader.text()  # Grid local.
        grid = reader.text()
    except ValueError:
        return None
    try:
        grid = canonical_locator(grid) if len(grid) >= 4 else ''
    except ValueError:
        grid = ''
    try:
        call = normalize_callsign(call)
    except ValueError:
        call = ''
    return WsjtxMessage(kind, instance, call, grid)


def normalize_callsign(value):
    call = value.strip().upper()
    if not 3 <= len(call) <= 24 or not re.fullmatch(r'[A-Z0-9]+(?:/[A-Z0-9]+)*', call):
        raise ValueError('qrz_invalid_call')
    return call


@dataclass(frozen=True)
class CallsignTarget:
    call: str
    lat: float
    lon: float


def _subscription_limited(root, previous=False):
    expiry = root.findtext('Session/SubExp', '').strip().casefold()
    non_subscriber = expiry in ('non-subscriber', 'non subscriber') if expiry else previous
    error = root.findtext('Session/Error', '').casefold()
    notice = root.findtext('Session/Message', '').casefold()
    return non_subscriber or 'subscription' in error or any(phrase in error + ' ' + notice for phrase in (
        'subscription is required', 'subscription required', 'no active subscription',
        'subscription expired', 'subscription has expired', 'not a subscriber', 'non-subscriber',
        'access limited', 'access is limited', 'limited access',
    ))


def _qrz_ssl_context():
    if sys.platform != 'win32':
        return None
    try:
        from truststore import SSLContext
    except ImportError as exc:
        raise ValueError('qrz_tls_setup') from exc
    return SSLContext(ssl.PROTOCOL_TLS_CLIENT)


class QrzClient:
    """Reutiliza a chave do QRZ entre consultas. Credenciais ficam em memória."""

    def __init__(self, username, password):
        self.username = username
        self._password = password
        self._key = ''
        self._limited_access = False

    @staticmethod
    def _request(**fields):
        request = Request(QRZ_URL, data=urlencode(fields).encode('ascii'),
                          headers={'Accept': 'application/xml', 'User-Agent': QRZ_AGENT})
        try:
            with urlopen(request, timeout=QRZ_TIMEOUT, context=_qrz_ssl_context()) as response:
                data = response.read(512 * 1024 + 1)
        except HTTPError as exc:
            if exc.code == 401:
                raise ValueError('qrz_auth') from exc
            if exc.code == 403:
                raise ValueError('qrz_http_forbidden') from exc
            raise ValueError('qrz_unavailable') from exc
        except URLError as exc:
            if isinstance(exc.reason, ssl.SSLCertVerificationError):
                raise ValueError('qrz_certificate') from exc
            message = 'qrz_timeout' if isinstance(exc.reason, TimeoutError) else 'qrz_connection'
            raise ValueError(message) from exc
        except ssl.SSLCertVerificationError as exc:
            raise ValueError('qrz_certificate') from exc
        except TimeoutError as exc:
            raise ValueError('qrz_timeout') from exc
        except (OSError, HTTPException) as exc:
            raise ValueError('qrz_connection') from exc
        if len(data) > 512 * 1024:
            raise ValueError('qrz_response')
        try:
            root = ElementTree.fromstring(data)
        except (ElementTree.ParseError, LookupError, ValueError) as exc:
            raise ValueError('qrz_response') from exc
        for node in root.iter():
            node.tag = node.tag.rsplit('}', 1)[-1]
        if root.tag != 'QRZDatabase':
            raise ValueError('qrz_response')
        return root

    def test_account(self):
        """Verifica login e acesso à localização em uma sessão independente."""
        client = QrzClient(self.username, self._password)
        try:
            return client.find(QRZ_TEST_CALL)
        except ValueError as exc:
            if client._key and str(exc) == 'qrz_subscription':
                raise ValueError('qrz_test_limited') from exc
            raise

    def _login(self):
        self._key = ''
        root = self._request(username=self.username, password=self._password, agent=QRZ_AGENT)
        self._key = root.findtext('Session/Key', '').strip()
        self._limited_access = _subscription_limited(root)
        if not self._key:
            error = root.findtext('Session/Error', '').casefold()
            if self._limited_access:
                raise ValueError('qrz_subscription')
            if any(word in error for word in ('password', 'username', 'login', 'credentials')):
                raise ValueError('qrz_auth')
            raise ValueError('qrz_response')

    def find(self, call):
        call = normalize_callsign(call)
        if not self._key:
            self._login()
        root = self._request(s=self._key, callsign=call)
        error = root.findtext('Session/Error', '').casefold()
        if 'session' in error or 'key' in error:
            self._login()
            root = self._request(s=self._key, callsign=call)
            error = root.findtext('Session/Error', '').casefold()
        self._key = root.findtext('Session/Key', self._key).strip()
        self._limited_access = _subscription_limited(root, self._limited_access)
        record = root.find('Callsign')
        if record is None:
            if 'not found' in error:
                raise ValueError('qrz_not_found')
            raise ValueError('qrz_subscription' if self._limited_access else 'qrz_response')
        try:
            lat = number(record.findtext('lat'), -90, 90, 'Latitude')
            lon = number(record.findtext('lon'), -180, 180, 'Longitude')
        except ValueError:
            try:
                lat, lon = locator_center(record.findtext('grid'))
            except ValueError as exc:
                raise ValueError('qrz_subscription' if self._limited_access else 'qrz_no_location') from exc
        return CallsignTarget(call, lat, lon)
