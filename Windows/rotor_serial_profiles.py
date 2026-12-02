"""Comandos e interpretação das controladoras seriais de terceiros."""
from dataclasses import dataclass
import math
import re
from collections.abc import Callable

from rotor_gs232 import GsPosition, parse_gs_position

SPID_QUERY = b'W' + bytes(10) + b'\x1f '
SPID_STOP = b'W' + bytes(10) + b'\x0f '


def gs_move(angle):
    return f'M{math.floor(angle + .5):03d}\r'.encode('ascii')


def dcu_move(angle):
    return f'AP1{math.floor(angle + .5) % 360:03d};AM1;'.encode('ascii')


def easycomm_move(angle):
    return f'AZ{angle:.1f}\n'.encode('ascii')


def spid_move(angle):
    return f'W{math.floor(angle + .5) + 360:03d}0'.encode('ascii') + bytes(6) + b'/ '


@dataclass(frozen=True)
class SerialProfile:
    query: bytes | None
    stop: bytes
    jog: tuple[bytes, bytes] | None
    travel: tuple[int, int]
    step: float
    encode: Callable[[float], bytes]
    poll_interval: float = .25
    move_spacing: float = 0

    def move(self, angle):
        if not self.travel[0] <= angle <= self.travel[1]:
            raise ValueError('unreachable_angle')
        return self.encode(angle)


GS232 = SerialProfile(b'C\r', b'S\r', (b'L\r', b'R\r'), (0, 360), 1, gs_move)
PROFILES = {
    'GS-232A': GS232,
    'GS-232B': GS232,
    'DCU-1': SerialProfile(None, b'AS1;', None, (0, 360), 1, dcu_move),
    'DCU-1 (AI1)': SerialProfile(b'AI1;', b';', None, (0, 360), 1, dcu_move),
    'EasyComm II': SerialProfile(b'AZ\n', b'SA\n', (b'ML\n', b'MR\n'), (0, 360), .1, easycomm_move),
    'SPID Rot1Prog': SerialProfile(SPID_QUERY, SPID_STOP, None, (-180, 540), 1, spid_move, .4, .3),
}


class SerialPositionReader:
    def __init__(self, protocol):
        self.protocol = protocol
        self.pending = bytearray()

    def feed(self, data):
        self.pending.extend(data)
        if self.protocol == 'SPID Rot1Prog':
            while self.pending:
                start = self.pending.find(b'W')
                if start < 0:
                    self.pending.clear()
                    break
                del self.pending[:start]
                if len(self.pending) < 5:
                    break
                frame = self.pending[:5]
                if frame[-1] == 32 and all(digit <= 9 for digit in frame[1:4]):
                    del self.pending[:5]
                    position = frame[1] * 100 + frame[2] * 10 + frame[3] - 360
                    if -180 <= position <= 540:
                        yield GsPosition(position)
                else:
                    del self.pending[0]
            return
        if self.protocol == 'DCU-1 (AI1)':
            while (start := self.pending.find(b';')) >= 0:
                del self.pending[:start]
                if len(self.pending) < 4:
                    return
                if self.pending[1:4].isdigit():
                    position = int(self.pending[1:4])
                    del self.pending[:4]
                    if position <= 359:
                        yield GsPosition(position)
                else:
                    del self.pending[0]
            self.pending.clear()
            return
        while (end := re.search(rb'[\r\n]', self.pending)) is not None:
            frame = bytes(self.pending[:end.start()])
            del self.pending[:end.end()]
            if self.protocol.startswith('GS-232'):
                position = parse_gs_position(frame.decode('ascii', 'replace'), self.protocol)
            else:
                match = re.fullmatch(rb'AZ\s*=?\s*([0-9]{1,3}(?:\.[0-9]{1,3})?)'
                                     rb'(?:\s+EL[ =]*-?[0-9]+(?:\.[0-9]+)?)?', frame.strip())
                angle = float(match[1]) if match else None
                position = GsPosition(angle) if angle is not None and angle <= 360 else None
            if position is not None:
                yield position
        if len(self.pending) > 80:
            # Aguarda o delimitador para não aceitar o sufixo de uma linha corrompida.
            self.pending[:] = b'!' * 81
