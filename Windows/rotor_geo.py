"""Geometria independente da interface. Azimutes verdadeiros, WGS84."""
from dataclasses import dataclass
import math
import re
from geographiclib.geodesic import Geodesic

TILE_SIZE = 256
MAX_LAT = 85.0
MAX_ZOOM = 18.0
MAX_LOCATOR_LENGTH = 8
GREAT_CIRCLE = Geodesic(Geodesic.WGS84.a, 0)


def number(value, minimum, maximum, label):
    try:
        result = float(str(value).strip().replace(',', '.'))
    except (TypeError, ValueError):
        raise ValueError(f'{label}: informe um número de {minimum:g} a {maximum:g}.')
    if not math.isfinite(result) or not minimum <= result <= maximum:
        raise ValueError(f'{label}: informe um número de {minimum:g} a {maximum:g}.')
    return result


def parse_angle(text: str) -> float:
    """Aceita vírgula decimal e limita o ângulo ao curso de 0° a 360°."""
    value = float(text.strip().replace(',', '.'))
    if not math.isfinite(value) or not 0 <= value <= 360:
        raise ValueError('Informe um ângulo de 0° a 360°.')
    return value


def locator_center(text):
    """Centro da célula Maidenhead, da precisão de campo à estendida."""
    grid = str(text).strip().upper()
    if not re.fullmatch(r'[A-R]{2}(?:[0-9]{2}(?:[A-X]{2}(?:[0-9]{2})?)?)?', grid):
        raise ValueError('Grid inválido. Use 2, 4, 6 ou 8 caracteres, como GG66dr12.')
    lon = -180 + (ord(grid[0])-65)*20
    lat = -90 + (ord(grid[1])-65)*10
    dx, dy = 20.0, 10.0
    if len(grid) >= 4:
        lon += int(grid[2])*2
        lat += int(grid[3])
        dx, dy = 2.0, 1.0
    if len(grid) >= 6:
        lon += (ord(grid[4])-65)/12
        lat += (ord(grid[5])-65)/24
        dx, dy = 1/12, 1/24
    if len(grid) == MAX_LOCATOR_LENGTH:
        dx, dy = dx / 10, dy / 10
        lon += int(grid[6]) * dx
        lat += int(grid[7]) * dy
    return lat+dy/2, lon+dx/2


def canonical_locator(text):
    grid = str(text).strip().upper()
    locator_center(grid)
    return grid[:4] + grid[4:].lower()


@dataclass(frozen=True)
class Station:
    name: str
    lat: float
    lon: float
    grid: str = ''

    @classmethod
    def from_values(cls, name, lat=None, lon=None, grid=''):
        name = str(name).strip()[:40] or 'Estação'
        if grid:
            grid = canonical_locator(grid)
            lat, lon = locator_center(grid)
        lat = number(lat, -MAX_LAT, MAX_LAT, 'Latitude do mapa')
        lon = number(lon, -180, 180, 'Longitude')
        return cls(name, lat, lon, grid)


def bearing_distance(lat1, lon1, lat2, lon2):
    g = Geodesic.WGS84.Inverse(lat1, lon1, lat2, lon2)
    if not math.isfinite(g['s12']) or g['s12'] < 1:
        raise ValueError('Destino coincide com a estação; escolha outro grid.')
    return g['azi1'] % 360, g['s12']/1000


def path_headings(lat1, lon1, lat2, lon2):
    """Mantém o SP elipsoidal e calcula o LP do mesmo grande círculo exibido no mapa."""
    short = bearing_distance(lat1, lon1, lat2, lon2)
    circle = GREAT_CIRCLE.Inverse(lat1, lon1, lat2, lon2)
    arc = circle['a12']
    if 180 - arc < 1e-8:
        raise ValueError('antipodal_target')
    long = ((circle['azi1'] + 180) % 360, math.radians(360 - arc) * GREAT_CIRCLE.a / 1000)
    return short, long


def destination(lat, lon, bearing, km):
    g = Geodesic.WGS84.Direct(lat, lon, bearing, km*1000)
    return g['lat2'], g['lon2']


def world_pixel(lat, lon, zoom):
    lat = max(-85.05112878, min(85.05112878, lat))
    scale = TILE_SIZE * 2**zoom
    sine = math.sin(math.radians(lat))
    return ((lon+180)/360*scale,
            (0.5-math.log((1+sine)/(1-sine))/(4*math.pi))*scale)


def world_latlon(x, y, zoom):
    scale = TILE_SIZE * 2**zoom
    return math.degrees(math.atan(math.sinh(math.pi*(1-2*y/scale)))), (x/scale*360-180+180)%360-180


@dataclass(frozen=True)
class MapView:
    lat: float
    lon: float
    zoom: float

    def bounded(self, width, height):
        minimum = max(0.0, math.log2(min(width, height) / TILE_SIZE))
        zoom = min(MAX_ZOOM, max(minimum, self.zoom))
        span = TILE_SIZE * 2**zoom
        x, y = world_pixel(self.lat, self.lon, zoom)
        margin = min(height / 2, span / 2)
        if zoom == self.zoom and margin <= y <= span - margin and -180 <= self.lon < 180:
            return self
        lat, lon = world_latlon(x, max(margin, min(span - margin, y)), zoom)
        return MapView(lat, lon, zoom)

    def shifted(self, dx, dy):
        x, y = world_pixel(self.lat, self.lon, self.zoom)
        span = TILE_SIZE * 2**self.zoom
        lat, lon = world_latlon(x + dx, max(0, min(span, y + dy)), self.zoom)
        return MapView(lat, lon, self.zoom)


def screen_point(lat, lon, station, zoom, width, height):
    x, y = world_pixel(lat, lon, zoom)
    cx, cy = world_pixel(station.lat, station.lon, zoom)
    span = TILE_SIZE*2**zoom
    dx = (x-cx+span/2)%span-span/2
    return width/2+dx, height/2+y-cy


def fit_zoom(station, radius_km, width, height):
    """Zoom fracionário: círculo geodésico de referência cabe na janela."""
    cx, cy = world_pixel(station.lat, station.lon, 0)
    xx, yy = .0001, .0001
    for az in range(0, 360, 15):
        lat, lon = destination(station.lat, station.lon, az, radius_km)
        x, y = world_pixel(lat, lon, 0)
        xx = max(xx, abs((x-cx+128)%256-128))
        yy = max(yy, abs(y-cy))
    factor = min(max(width-70, 20)/(2*xx), max(height-70, 20)/(2*yy))
    return max(0.0, min(MAX_ZOOM, math.log2(factor)))


def geodesic_path(lat1, lon1, lat2, lon2):
    """Amostra a rota completa com longitudes contínuas ao cruzar o antimeridiano."""
    line = Geodesic.WGS84.InverseLine(lat1, lon1, lat2, lon2)
    count = max(16, math.ceil(line.s13 / 100_000))
    mask = Geodesic.LATITUDE | Geodesic.LONGITUDE | Geodesic.LONG_UNROLL
    points = [line.Position(line.s13 * i / count, mask) for i in range(count + 1)]
    return [(point['lat2'], point['lon2']) for point in points]


def long_geodesic_path(lat1, lon1, lat2, lon2):
    """Arco maior do grande círculo entre a estação e o destino."""
    short = GREAT_CIRCLE.Inverse(lat1, lon1, lat2, lon2)
    line = GREAT_CIRCLE.Line(lat1, lon1, short['azi1'] + 180)
    arc = 360 - short['a12']
    count = math.ceil(arc)
    mask = Geodesic.LATITUDE | Geodesic.LONGITUDE | Geodesic.LONG_UNROLL
    points = [line.ArcPosition(arc * i / count, mask) for i in range(count + 1)]
    return [(point['lat2'], point['lon2']) for point in points]


def fit_view(points, width, height):
    pixels = [world_pixel(lat, lon, 0) for lat, lon in points]
    xs, ys = zip(*pixels)
    left, right = min(xs), max(xs)
    top, bottom = min(ys), max(ys)
    lat, lon = world_latlon((left + right) / 2, (top + bottom) / 2, 0)
    factor = min(max(20, width - 72) / max(1e-6, right - left),
                 max(20, height - 72) / max(1e-6, bottom - top))
    return MapView(lat, lon, math.log2(factor)).bounded(width, height)


def bearing_tip(center, azimuth, length):
    angle = math.radians(azimuth)
    return center[0] + length * math.sin(angle), center[1] - length * math.cos(angle)


def cone_polygon(center, azimuth, opening, length):
    """Setor de orientação de comprimento visual fixo e abertura total a −3 dB."""
    count = max(12, int(math.ceil(opening/2)))
    angles = (azimuth - opening / 2 + opening * i / count for i in range(count + 1))
    return [center, *(bearing_tip(center, angle, length) for angle in angles)]
