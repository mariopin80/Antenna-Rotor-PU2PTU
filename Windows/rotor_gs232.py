"""Perfis seriais e leitura de azimute das variantes Yaesu GS-232."""
from dataclasses import dataclass
import re

PROTOCOLS = ('PU2PTU', 'GS-232A', 'GS-232B', 'DCU-1', 'DCU-1 (AI1)',
             'EasyComm II', 'SPID Rot1Prog')
BAUD_RATES = (300, 600, 1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200)


def default_baud(protocol):
    return {'PU2PTU': 115200, 'DCU-1': 4800, 'DCU-1 (AI1)': 4800,
            'SPID Rot1Prog': 1200}.get(protocol, 9600)


@dataclass(frozen=True)
class SerialSettings:
    protocol: str = 'PU2PTU'
    port: str = ''
    baud: int = 115200

    @classmethod
    def load(cls, value):
        if not isinstance(value, dict):
            return cls()
        protocol = value.get('protocol')
        if protocol not in PROTOCOLS:
            protocol = 'PU2PTU'
        port, baud = value.get('port'), value.get('baud')
        return cls(protocol, port.strip()[:120] if isinstance(port, str) else '',
                   int(baud) if baud in BAUD_RATES else default_baud(protocol))


@dataclass(frozen=True)
class GsPosition:
    position: float

    @property
    def azimuth(self):
        return self.position % 360 if not 0 <= self.position <= 360 else self.position


def parse_gs_position(line, protocol):
    pattern = r'\+0([0-9]{3})' if protocol == 'GS-232A' else r'AZ\s*=\s*([0-9]{3})'
    match = re.fullmatch(pattern, line.strip())
    if match is None:
        return None
    angle = int(match[1])
    return GsPosition(angle) if angle <= 450 else None
