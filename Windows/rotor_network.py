"""Mensagens do N1MM+ e consulta da localização de estações no QRZ.com."""
from dataclasses import dataclass
import re
import socket
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from rotor_geo import locator_center, number

N1MM_PORT = 12040
QRZ_URL = 'https://xmldata.qrz.com/xml/current/'


@dataclass(frozen=True)
class N1mmCommand:
    heading: float | None  # None representa um comando de parada válido.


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
    if rotor_name and command.findtext('rotor', '').strip().casefold() != rotor_name.casefold():
        return None
    if stop is not None:
        return N1mmCommand(None)
    try:
        heading = number(command.findtext('goazi'), 0, 450, 'Azimute')
    except ValueError:
        return None
    return N1mmCommand(heading if heading <= 360 else heading % 360)


def n1mm_socket():
    listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        listener.bind(('127.0.0.1', N1MM_PORT))
        listener.setblocking(False)
    except OSError:
        listener.close()
        raise
    return listener


def inside_beam(heading, target, opening):
    return abs((target - heading + 180) % 360 - 180) <= opening / 2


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


class QrzClient:
    """Reutiliza a chave do QRZ entre consultas. Credenciais ficam em memória."""

    def __init__(self, username, password):
        self.username = username
        self._password = password
        self._key = ''

    @staticmethod
    def _request(**fields):
        request = Request(QRZ_URL, data=urlencode(fields).encode('ascii'),
                          headers={'Accept': 'application/xml'})
        try:
            with urlopen(request, timeout=6) as response:
                data = response.read(512 * 1024 + 1)
            if len(data) > 512 * 1024:
                raise ValueError('QRZ response exceeds size limit')
            root = ElementTree.fromstring(data)
        except HTTPError as exc:
            message = 'qrz_auth' if exc.code == 401 and 'username' in fields else 'qrz_unavailable'
            raise ValueError(message) from exc
        except (OSError, ElementTree.ParseError, LookupError, ValueError) as exc:
            raise ValueError('qrz_unavailable') from exc
        for node in root.iter():
            node.tag = node.tag.rsplit('}', 1)[-1]
        if root.tag != 'QRZDatabase':
            raise ValueError('qrz_unavailable')
        return root

    def _login(self):
        self._key = ''
        root = self._request(username=self.username, password=self._password, agent='RotorPU2PTU/1.4.1')
        self._key = root.findtext('Session/Key', '').strip()
        if not self._key:
            raise ValueError('qrz_auth')

    def find(self, call):
        call = normalize_callsign(call)
        if not self._key:
            self._login()
        root = self._request(s=self._key, callsign=call)
        error = root.findtext('Session/Error', '').lower()
        if 'session' in error or 'key' in error:
            self._login()
            root = self._request(s=self._key, callsign=call)
            error = root.findtext('Session/Error', '').lower()
        self._key = root.findtext('Session/Key', self._key).strip()
        record = root.find('Callsign')
        if record is None:
            if 'not found' in error:
                raise ValueError('qrz_not_found')
            if 'subscription' in error or 'subscription' in root.findtext('Session/Message', '').lower():
                raise ValueError('qrz_subscription')
            raise ValueError('qrz_unavailable')
        try:
            lat = number(record.findtext('lat'), -90, 90, 'Latitude')
            lon = number(record.findtext('lon'), -180, 180, 'Longitude')
        except ValueError:
            try:
                lat, lon = locator_center(record.findtext('grid'))
            except ValueError as exc:
                message = root.findtext('Session/Message', '').lower()
                raise ValueError('qrz_subscription' if 'subscription' in message else 'qrz_no_location') from exc
        return CallsignTarget(call, lat, lon)
