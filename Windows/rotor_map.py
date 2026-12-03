"""Mapa Tk com mosaicos OSM, cache e sobreposição RGBA de apontamento.
Toda rede/IO de mosaicos roda em duas threads; somente o Tk atualiza a tela.
"""
from collections import OrderedDict
from dataclasses import asdict
from io import BytesIO
import json
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import queue
import threading
import time
import tkinter as tk
from tkinter import font as tkfont, ttk
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import webbrowser
from rotor_i18n import Translator, LANGUAGES

from PIL import Image, ImageDraw, ImageTk
from rotor_geo import (MAX_LAT, MAX_LOCATOR_LENGTH, MAX_ZOOM, TILE_SIZE, MapView, Station, bearing_distance, path_headings,
                       bearing_tip, canonical_locator, cone_polygon, fit_view, fit_zoom,
                       geodesic_path, locator_center, long_geodesic_path, number, parse_angle, world_latlon, world_pixel)
from rotor_gs232 import BAUD_RATES, PROTOCOLS, SerialSettings, default_baud
from rotor_network import LOCALHOST, N1MM_PORT, WSJTX_PORT, parse_ipv4, parse_udp_port
from rotor_rotctld import ROTCTLD_PORT
from rotor_pointing import PU2PTU_TRAVEL, mechanical_target
from rotor_serial_profiles import PROFILES

BG = '#111820'
PANEL = '#1c2834'
FG = '#e5edf5'
MUTED = '#9dafc0'
TILE_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'
USER_AGENT = 'RotorPU2PTU/1.5 (Desktop antenna pointing map)'
CACHE_SECONDS = 7*24*60*60
SIDEBAR_WIDTH = 390
DEFAULT_CONE_RADIUS = 120
MIN_CONE_RADIUS, MAX_CONE_RADIUS = 30, 500
PRESET_COUNT = 6
PRESET_NAME_LIMIT = 7
POINTING_MODES = {'angle': 'pointing_angle', 'presets': 'presets_tab', 'grid': 'pointing_grid',
                  'qrz': 'qrz_tab', 'map': 'pointing_map', 'dxcc': 'dxcc_tab'}
NETWORK_PORTS = {'n1mm': N1MM_PORT, 'wsjtx': WSJTX_PORT, 'rotctld': ROTCTLD_PORT}
SHORT_PATH_COLOR, LONG_PATH_COLOR = '#1674d1', '#d32f3f'


def data_directory():
    parent = Path(os.environ['APPDATA']) if os.environ.get('APPDATA') else Path.home()/'.config'
    return parent/'RotorPU2PTU'


class SettingsStore:
    def __init__(self, folder=None):
        self.folder = Path(folder) if folder is not None else data_directory()
        self.path = self.folder/'mapa.json'

    def load(self):
        default = {'station': None, 'radius': 200.0, 'opening': 60.0, 'opacity': .22,
                   'view': None, 'sidebar_width': SIDEBAR_WIDTH, 'target_grid': '',
                   'target_point': None, 'target_label': '', 'language': 'pt',
                   'cone_radius': DEFAULT_CONE_RADIUS, 'serial_config': SerialSettings(),
                   'n1mm_name': '', 'n1mm_feedback': '', 'keep_in_beam': False,
                   'bidirectional': False, 'azimuth_offset': 0.0, 'park_azimuth': None,
                   'rotctld_elevation': 0.0, 'rotctld_tolerance': 2.0, 'target_source': '',
                   'presets': [None] * PRESET_COUNT, 'preset_names': [''] * PRESET_COUNT,
                   'pointing_modes': dict.fromkeys(POINTING_MODES, True)}
        for name, port in NETWORK_PORTS.items():
            default.update({f'{name}_enabled': False, f'{name}_port': port, f'{name}_host': LOCALHOST})
        try:
            d = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return default
        if not isinstance(d, dict):
            return default
        if d.get('language') in LANGUAGES:
            default['language'] = d['language']
        default['serial_config'] = SerialSettings.load(d.get('serial_config'))
        for key in ('keep_in_beam', 'bidirectional'):
            default[key] = d.get(key) is True
        for name in NETWORK_PORTS:
            default[f'{name}_enabled'] = d.get(f'{name}_enabled') is True
            for suffix, parse in (('port', parse_udp_port), ('host', parse_ipv4)):
                key = f'{name}_{suffix}'
                try:
                    default[key] = parse(d.get(key, default[key]))
                except ValueError:
                    # Uma interface inválida volta ao loopback com a recepção desativada.
                    if suffix == 'host':
                        default[f'{name}_enabled'] = False
        try:
            default['n1mm_feedback'] = parse_ipv4(d.get('n1mm_feedback', ''))
        except ValueError:
            pass
        if d.get('target_source') in ('map', 'grid', 'qrz', 'dxcc'):
            default['target_source'] = d['target_source']
        for key, size in (('n1mm_name', 64), ('target_label', 160)):
            if isinstance(d.get(key), str):
                default[key] = d[key].strip()[:size]
        if isinstance(d.get('presets'), list):
            for index, angle in enumerate(d['presets'][:PRESET_COUNT]):
                try:
                    default['presets'][index] = number(angle, 0, 360, 'Azimute')
                except ValueError:
                    pass
        if isinstance(d.get('preset_names'), list):
            for index, name in enumerate(d['preset_names'][:PRESET_COUNT]):
                if isinstance(name, str):
                    default['preset_names'][index] = ' '.join(name.strip().splitlines())[:PRESET_NAME_LIMIT]
        modes = d.get('pointing_modes')
        if isinstance(modes, dict):
            for mode in POINTING_MODES:
                if isinstance(modes.get(mode), bool):
                    default['pointing_modes'][mode] = modes[mode]
        try:
            v = d.get('station')
            if isinstance(v, dict):
                default['station'] = Station.from_values(v.get('name',''),v.get('lat'),v.get('lon'),v.get('grid',''))
        except (TypeError, ValueError):
            pass
        for key, low, high in [('radius',1,3000), ('opening',1,360), ('opacity',.05,.6),
                               ('cone_radius',MIN_CONE_RADIUS,MAX_CONE_RADIUS),
                               ('sidebar_width',1,4000), ('azimuth_offset',-180,180),
                               ('park_azimuth',0,360), ('rotctld_elevation',0,90),
                               ('rotctld_tolerance',.1,15)]:
            try: default[key] = number(d.get(key,default[key]),low,high,key)
            except ValueError: pass
        try:
            if d.get('target_grid'): default['target_grid'] = canonical_locator(d['target_grid'])
        except ValueError:
            pass
        view = d.get('view')
        if isinstance(view, dict):
            try:
                default['view'] = MapView(number(view.get('lat'), -90, 90, 'Latitude'),
                                          number(view.get('lon'), -180, 180, 'Longitude'),
                                          number(view.get('zoom'), 0, MAX_ZOOM, 'Zoom'))
            except ValueError:
                pass
        point = d.get('target_point')
        if isinstance(point, list) and len(point) == 2 and not default['target_grid']:
            try:
                default['target_point'] = (number(point[0], -90, 90, 'Latitude'),
                                           number(point[1], -180, 180, 'Longitude'))
            except ValueError:
                pass
        return default

    def save(self, d):
        values = dict(d)
        values['station'] = asdict(values['station']) if values.get('station') else None
        values['view'] = asdict(values['view']) if values.get('view') else None
        if 'serial_config' in values:
            values['serial_config'] = asdict(values['serial_config'])
        self.folder.mkdir(parents=True, exist_ok=True)
        temp = None
        try:
            with NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.folder, delete=False) as stream:
                temp = Path(stream.name)
                json.dump(values, stream, ensure_ascii=False, indent=2)
            temp.replace(self.path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)



class TileStore:
    """Somente tiles da vista atual, cache >=7 dias, UA estável, 2 workers daemon.

    Nenhuma pré-carga de cidades/regiões e nenhuma função de download offline.
    Redesenhar o cone não dispara novas requisições para tiles já carregados.
    """
    def __init__(self, folder=None, online=True, url_template=TILE_URL):
        self.folder = Path(folder) if folder is not None else data_directory()/'map_tiles'
        self.online = online
        self.url_template = url_template
        self.lock = threading.Lock()
        self.view = set()
        self.pending = set()
        self.memory = OrderedDict()
        self.failed = {}
        self.work = queue.Queue(maxsize=128)
        self.results = queue.Queue()
        self.quit = threading.Event()
        self.version = 0
        self.threads = []
        for _ in range(2):
            thread = threading.Thread(target=self._worker,daemon=True)
            self.threads.append(thread)
            thread.start()

    def set_view(self, keys):
        with self.lock: self.view = set(keys)

    def view_status(self):
        with self.lock:
            missing = self.view.difference(self.memory)
            loading = bool(missing.intersection(self.pending))
        if not missing:
            return ''
        if loading:
            return 'loading_map'
        return 'map_partial' if len(missing) < len(self.view) else 'map_base_unavailable'

    def path(self, key):
        z,x,y = key
        return self.folder/str(z)/str(x)/(str(y)+'.png')

    def get(self, key):
        if key in self.memory:
            self.memory.move_to_end(key)
            return self.memory[key]
        with self.lock:
            if key in self.view and key not in self.pending and time.monotonic()-self.failed.get(key,-1000) >= 30:
                self.pending.add(key)
                try:self.work.put_nowait(key)
                except queue.Full:self.pending.discard(key)
        return None

    def poll(self):
        for _ in range(64):
            try:key,img,error = self.results.get_nowait()
            except queue.Empty:break
            with self.lock:
                self.pending.discard(key)
                visible = key in self.view
            if img is not None:
                self.memory[key] = img
                self.memory.move_to_end(key)
                while len(self.memory) > 192:self.memory.popitem(last=False)
            if error:
                self.failed[key] = time.monotonic()
            else:
                self.failed.pop(key, None)
            if visible:
                self.version += 1

    def _worker(self):
        while not self.quit.is_set():
            try:key = self.work.get(timeout=.25)
            except queue.Empty:continue
            with self.lock:visible = key in self.view
            if not visible:
                self.results.put((key,None,''));continue
            try:
                image,error = self._load(key)
            except Exception:
                image,error = None,'map_unavailable'
            if not self.quit.is_set():self.results.put((key,image,error))

    @staticmethod
    def decode(data):
        with Image.open(BytesIO(data)) as img:
            if img.size != (256,256):raise ValueError('Tile inválido')
            return img.convert('RGB')

    def _load(self, key):
        p = self.path(key)
        stale = None
        meta = {}
        try:
            stale = self.decode(p.read_bytes())
            try:meta = json.loads(p.with_suffix('.json').read_text())
            except (OSError,ValueError):pass
            if time.time()-p.stat().st_mtime < CACHE_SECONDS:
                return stale,''
        except (OSError,ValueError):
            pass
        if not self.online:
            return stale, 'map_offline' if stale is None else ''
        headers = {'User-Agent':USER_AGENT,'Accept':'image/png'}
        if meta.get('etag'):headers['If-None-Match'] = meta['etag']
        if meta.get('modified'):headers['If-Modified-Since'] = meta['modified']
        z,x,y = key
        req = Request(self.url_template.format(z=z,x=x,y=y),headers=headers)
        try:
            with urlopen(req,timeout=6) as response:
                data = response.read(2*1024*1024)
                img = self.decode(data)
                info = {'etag':response.headers.get('ETag',''),
                        'modified':response.headers.get('Last-Modified','')}
            try:
                p.parent.mkdir(parents=True,exist_ok=True)
                tmp = p.with_suffix('.tmp');tmp.write_bytes(data);tmp.replace(p)
                p.with_suffix('.json').write_text(json.dumps(info))
            except OSError:
                pass # Um cache sem permissão não impede a vista atual.
            return img,''
        except HTTPError as exc:
            if exc.code == 304 and stale is not None:
                try:p.touch()
                except OSError:pass
                return stale,''
            return stale,'map_unavailable'
        except (OSError,ValueError):
            return stale,'map_offline'

    def close(self):
        self.quit.set()
        with self.lock:self.view.clear()


class StationPanel(tk.Frame):
    """Configurações dentro da janela principal."""

    def __init__(self, parent, font, translator, apply, cancel, pick, ports, test_qrz):
        super().__init__(parent, bg=BG, padx=16, pady=12)
        self.t = translator
        self.apply_callback = apply
        self.ports = ports
        self.localized = []
        self.name = tk.StringVar()
        self.mode = tk.StringVar(value='coords')
        self.lat, self.lon = tk.StringVar(), tk.StringVar()
        self.grid_value, self.opening_value = tk.StringVar(), tk.StringVar()
        self.protocol, self.port, self.baud = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.n1mm_enabled, self.keep_in_beam = tk.BooleanVar(), tk.BooleanVar()
        self.n1mm_name, self.n1mm_feedback = tk.StringVar(), tk.StringVar()
        self.n1mm_port = tk.StringVar()
        self.azimuth_offset, self.park_azimuth = tk.StringVar(), tk.StringVar()
        self.bidirectional = tk.BooleanVar()
        self.network_options = {
            name: (self.n1mm_enabled if name == 'n1mm' else tk.BooleanVar(),
                   self.n1mm_port if name == 'n1mm' else tk.StringVar(), tk.StringVar())
            for name in NETWORK_PORTS
        }
        self.rotctld_elevation, self.rotctld_tolerance = tk.StringVar(), tk.StringVar()
        self.preset_angles = [tk.StringVar() for _ in range(PRESET_COUNT)]
        self.preset_names = [tk.StringVar() for _ in range(PRESET_COUNT)]
        self.pointing_modes = {mode: tk.BooleanVar() for mode in POINTING_MODES}
        self.qrz_user, self.qrz_password, self.qrz_feedback = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.original_qrz_user = ''
        self.qrz_status = 'qrz_not_configured'
        self.qrz_test_status = ''
        self.qrz_revision = 0
        self.original_station = None
        self.error_text = tk.StringVar()
        self.last_error = None

        title = tk.Label(self, text=self.t('station_title'), bg=BG, fg=FG,
                         font=(font, 16), anchor='w')
        title.pack(fill='x', pady=(0, 8))
        self.localized.append((title, 'station_title'))
        navigation = tk.Frame(self, bg=BG)
        navigation.pack(fill='x', pady=(0, 6))
        navigation.columnconfigure((0, 1), weight=1, uniform='settings_sections')
        fields = tk.Frame(self, bg=BG)
        fields.columnconfigure(0, weight=1)
        fields.rowconfigure(0, weight=1)
        self.form = tk.Canvas(fields, bg=BG, width=1, height=1, highlightthickness=0)
        self.form.grid(row=0, column=0, sticky='nsew')
        scrollbar = ttk.Scrollbar(fields, orient='vertical', command=self.form.yview)
        self.form.configure(yscrollcommand=scrollbar.set)
        content = tk.Frame(self.form, bg=BG)
        form_window = self.form.create_window(0, 0, window=content, anchor='nw')
        content.columnconfigure(0, weight=1)
        self.sections = {}
        self.section_buttons = {}
        self.section = 'station'
        for index, (section, key) in enumerate((('station', 'station_tab'), ('connection', 'connection_tab'),
                                                ('qrz', 'qrz_tab'), ('n1mm', 'n1mm_tab'),
                                                ('wsjtx', 'wsjtx_tab'), ('rotctld', 'rotctld_tab'),
                                                ('presets', 'presets_tab'), ('sidebar', 'sidebar_tab'))):
            widget = tk.Button(navigation, text=self.t(key), command=lambda name=section: self.select_section(name),
                               bg=PANEL, fg=FG, activebackground='#344c61', activeforeground=FG,
                               bd=0, padx=8, pady=6, font=(font, 10))
            widget.grid(row=index // 2, column=index % 2, sticky='ew', padx=(0, 5), pady=(0, 4))
            self.localized.append((widget, key))
            self.section_buttons[section] = widget
            page = tk.Frame(content, bg=BG, pady=4)
            page.grid(row=0, column=0, sticky='ew')
            self.sections[section] = page

        box = self.sections['station']
        connection = self.sections['connection']
        qrz = self.sections['qrz']
        presets = self.sections['presets']
        sidebar = self.sections['sidebar']
        box.columnconfigure((0, 1), weight=1, uniform='coordinates')
        wrapped = []

        def label(key, row, *, color=MUTED, size=11, column=0, span=2):
            widget = tk.Label(box, text=self.t(key), bg=BG, fg=color,
                              font=(font, size), anchor='w', justify='left')
            widget.grid(row=row, column=column, columnspan=span, sticky='ew', pady=(6, 3))
            self.localized.append((widget, key))
            wrapped.append((widget, span))
            return widget

        def entry(var, row, column=0, span=2):
            widget = tk.Entry(box, textvariable=var, bg=PANEL, fg=FG, insertbackground=FG,
                              relief='flat', font=(font, 12), width=10)
            widget.grid(row=row, column=column, columnspan=span, sticky='ew', ipady=5)
            widget.bind('<Return>', lambda event: self.commit())
            return widget

        label('station_name', 1)
        self.name_entry = entry(self.name, 2)
        for row, mode, key in ((3, 'coords', 'coords_mode'), (4, 'grid', 'grid_mode')):
            widget = tk.Radiobutton(box, text=self.t(key), variable=self.mode, value=mode,
                                    command=self.update_mode, bg=BG, fg=FG, selectcolor=PANEL,
                                    activebackground=BG, activeforeground=FG, font=(font, 11),
                                    anchor='w', justify='left')
            widget.grid(row=row, column=0, columnspan=2, sticky='ew', pady=(4, 0))
            self.localized.append((widget, key))
            wrapped.append((widget, 2))
        lat_label = label('latitude', 5, column=0, span=1)
        lon_label = label('longitude', 5, column=1, span=1)
        self.lat_entry = entry(self.lat, 6, column=0, span=1)
        self.lat_entry.grid_configure(padx=(0, 8))
        self.lon_entry = entry(self.lon, 6, column=1, span=1)
        self.pick_button = tk.Button(box, text=self.t('select_on_map'), command=pick,
                                     bg=PANEL, fg=FG, activebackground='#344c61',
                                     activeforeground=FG, bd=0, padx=9, pady=6,
                                     font=(font, 10))
        self.pick_button.grid(row=7, column=0, columnspan=2, sticky='w', pady=(6, 0))
        self.localized.append((self.pick_button, 'select_on_map'))
        grid_label = label('station_grid', 8)
        self.grid_entry = entry(self.grid_value, 9)
        self.grid_entry.configure(validate='key',
                                  validatecommand=(self.register(lambda v: len(v) <= MAX_LOCATOR_LENGTH), '%P'))
        self.coordinate_widgets = (lat_label, lon_label, self.lat_entry,
                                   self.lon_entry, self.pick_button, label('latitude_hint', 10, size=10))
        self.grid_widgets = (grid_label, self.grid_entry)
        label('beam_label', 11, color=FG)
        self.opening_entry = entry(self.opening_value, 12, column=0, span=1)
        label('beam_hint', 13, size=10)
        label('antenna_offset', 14)
        entry(self.azimuth_offset, 15, column=0, span=1)
        label('park_azimuth', 16)
        entry(self.park_azimuth, 17, column=0, span=1)
        bilateral = tk.Checkbutton(box, text=self.t('bidirectional'), variable=self.bidirectional,
                                   bg=BG, fg=FG, selectcolor=PANEL, activebackground=BG,
                                   activeforeground=FG, font=(font, 10), anchor='w', justify='left')
        bilateral.grid(row=18, column=0, columnspan=2, sticky='ew', pady=(6, 0))
        self.localized.append((bilateral, 'bidirectional'))
        wrapped.append((bilateral, 2))

        def field_label(page, key):
            widget = tk.Label(page, text=self.t(key), bg=BG, fg=MUTED,
                              anchor='w', justify='left', font=(font, 10))
            widget.pack(fill='x', pady=(5, 2))
            widget.bind('<Configure>', lambda event: event.widget.configure(wraplength=max(80, event.width - 8)))
            self.localized.append((widget, key))

        field_label(connection, 'protocol')
        self.protocol_combo = ttk.Combobox(connection, textvariable=self.protocol,
                                           values=PROTOCOLS, state='readonly', width=19)
        self.protocol_combo.pack(anchor='w')
        self.protocol_combo.bind('<<ComboboxSelected>>',
                                 lambda event: self.baud.set(str(default_baud(self.protocol.get()))))
        field_label(connection, 'port_label')
        port_row = tk.Frame(connection, bg=BG)
        port_row.pack(fill='x')
        self.port_combo = ttk.Combobox(port_row, textvariable=self.port, state='readonly', width=9)
        self.port_combo.pack(side='left', padx=(0, 6))
        refresh = ttk.Button(port_row, text=self.t('refresh'), command=self.refresh_ports)
        refresh.pack(side='left')
        self.localized.append((refresh, 'refresh'))
        field_label(connection, 'baud_rate')
        self.baud_combo = ttk.Combobox(connection, textvariable=self.baud,
                                       values=BAUD_RATES, state='readonly', width=12)
        self.baud_combo.pack(anchor='w')

        field_label(qrz, 'qrz_user')
        self.qrz_user_entry = ttk.Entry(qrz, textvariable=self.qrz_user, width=22)
        self.qrz_user_entry.pack(anchor='w')
        field_label(qrz, 'qrz_password')
        self.qrz_password_entry = ttk.Entry(qrz, textvariable=self.qrz_password, width=22,
                                            show='•', exportselection=False)
        self.qrz_password_entry.pack(anchor='w')
        self.qrz_password_entry.bind('<Return>', lambda event: self.commit())
        qrz_actions = tk.Frame(qrz, bg=BG)
        qrz_actions.pack(anchor='w', pady=(8, 2))
        self.qrz_test_button = ttk.Button(qrz_actions, text=self.t('qrz_test'), command=test_qrz)
        self.qrz_test_button.pack(side='left', padx=(0, 6))
        self.localized.append((self.qrz_test_button, 'qrz_test'))
        clear_qrz = ttk.Button(qrz_actions, text=self.t('qrz_clear'), command=self.clear_qrz)
        clear_qrz.pack(side='left')
        self.localized.append((clear_qrz, 'qrz_clear'))
        self.qrz_status_label = tk.Label(qrz, textvariable=self.qrz_feedback, bg=BG, fg=MUTED,
                                         font=(font, 10), anchor='w', justify='left')
        self.qrz_status_label.pack(fill='x', pady=(5, 0))
        self.qrz_user.trace_add('write', self.qrz_fields_edited)
        self.qrz_password.trace_add('write', self.qrz_fields_edited)

        def checkbutton(page, key, variable):
            widget = tk.Checkbutton(page, text=self.t(key), variable=variable,
                                    bg=BG, fg=FG, selectcolor=PANEL, activebackground=BG,
                                    activeforeground=FG, font=(font, 10), anchor='w', justify='left')
            widget.pack(fill='x', pady=(6, 0))
            self.localized.append((widget, key))
            widget.bind('<Configure>', lambda event: event.widget.configure(wraplength=max(100, event.width - 28)))
            return widget

        def field_entry(page, key, variable, width=18):
            field_label(page, key)
            widget = ttk.Entry(page, textvariable=variable, width=width)
            widget.pack(anchor='w')
            widget.bind('<Return>', lambda event: self.commit())
            return widget

        self.network_port_entries = {}
        for name, (enabled, port, host) in self.network_options.items():
            page = self.sections[name]
            checkbutton(page, f'{name}_enable', enabled)
            field_entry(page, 'network_host', host)
            port_key = 'network_tcp_port' if name == 'rotctld' else 'n1mm_port'
            self.network_port_entries[name] = field_entry(page, port_key, port, 8)
            field_label(page, 'network_host_hint')
            if name == 'n1mm':
                checkbutton(page, 'n1mm_beam', self.keep_in_beam)
                field_entry(page, 'n1mm_name', self.n1mm_name)
                field_entry(page, 'feedback_host', self.n1mm_feedback)
            elif name == 'rotctld':
                field_entry(page, 'fixed_elevation', self.rotctld_elevation, 8)
                field_entry(page, 'tracking_tolerance', self.rotctld_tolerance, 8)

        for column, key in enumerate(('preset_angle', 'preset_name'), start=1):
            widget = tk.Label(presets, text=self.t(key), bg=BG, fg=MUTED, font=(font, 10),
                              anchor='w', justify='left')
            widget.grid(row=0, column=column, sticky='w', padx=(0, 6))
            self.localized.append((widget, key))
        limit_name = (self.register(lambda value: len(value) <= PRESET_NAME_LIMIT), '%P')
        for row, (angle, name) in enumerate(zip(self.preset_angles, self.preset_names), start=1):
            tk.Label(presets, text=str(row), bg=BG, fg=FG, font=(font, 10)).grid(row=row, column=0, padx=(0, 8))
            angle_entry = ttk.Entry(presets, textvariable=angle, width=5, font='TkFixedFont')
            name_entry = ttk.Entry(presets, textvariable=name, width=7, font='TkFixedFont',
                                   validate='key', validatecommand=limit_name)
            for column, widget in enumerate((angle_entry, name_entry), start=1):
                widget.grid(row=row, column=column, sticky='w', padx=(0, 6), pady=3)
                widget.bind('<Return>', lambda event: self.commit())
            if row == 1:
                self.first_preset_entry = angle_entry

        field_label(sidebar, 'pointing_modes')
        for mode, key in POINTING_MODES.items():
            widget = checkbutton(sidebar, key, self.pointing_modes[mode])
            if mode == 'angle':
                self.first_mode_checkbox = widget

        footer = tk.Frame(self, bg=BG)
        footer.pack(side='bottom', fill='x')
        error = tk.Label(footer, textvariable=self.error_text, bg=BG, fg='#ff757d',
                         font=(font, 10), anchor='w', justify='left')
        error.pack(fill='x', pady=(5, 0))
        self.error_label = error
        buttons = tk.Frame(footer, bg=BG)
        buttons.pack(anchor='w', pady=(8, 0))
        for key, callback, color in (('cancel', cancel, PANEL), ('apply_station', self.commit, '#23617a')):
            widget = tk.Button(buttons, text=self.t(key), command=callback, bg=color,
                               fg=FG, activebackground='#344c61', activeforeground=FG,
                               bd=0, padx=9, pady=7, font=(font, 10))
            widget.pack(side='left', padx=(0, 6))
            self.localized.append((widget, key))
        fields.pack(fill='both', expand=True)

        def resize_navigation(event):
            wrap = max(60, event.width // 2 - 26)
            for widget in self.section_buttons.values():
                widget.configure(wraplength=wrap)

        def scroll_bounds(event):
            if event.widget is self.form:
                self.form.itemconfigure(form_window, width=event.width)
            width, height = self.form.winfo_width(), self.form.winfo_height()
            total = content.winfo_reqheight()
            self.form.configure(scrollregion=(0, 0, width, total))
            if total > height:
                scrollbar.grid(row=0, column=1, sticky='ns')
            else:
                scrollbar.grid_remove()

        def resize(event):
            for widget, span in wrapped:
                widget.configure(wraplength=max(80, event.width * span // 2 - 16))
            self.qrz_status_label.configure(wraplength=max(80, event.width - 16))
            scroll_bounds(event)

        navigation.bind('<Configure>', resize_navigation)
        footer.bind('<Configure>', lambda event: self.error_label.configure(wraplength=max(80, event.width - 16)))
        content.bind('<Configure>', resize)
        self.form.bind('<Configure>', scroll_bounds)
        self.select_section(self.section)
        self.set_qrz_status(self.qrz_status)
        self.update_mode()

    def select_section(self, section):
        self.section = section
        for name, page in self.sections.items():
            (page.grid if name == section else page.grid_remove)()
            self.section_buttons[name].configure(bg='#23617a' if name == section else PANEL)
        self.form.yview_moveto(0)

    def focus_section(self):
        control = {'station': self.name_entry, 'connection': self.port_combo,
                   'qrz': self.qrz_password_entry if self.qrz_user.get() else self.qrz_user_entry,
                   'presets': self.first_preset_entry, 'sidebar': self.first_mode_checkbox,
                   **self.network_port_entries}[self.section]
        control.focus_set()

    def load(self, station, opening, settings, *, section=None, qrz_user='', qrz_status='qrz_not_configured'):
        self.original_station = station
        self.name.set(station.name if station else 'PU2PTU')
        self.mode.set('grid' if station and station.grid else 'coords')
        self.lat.set(f'{station.lat:.6f}' if station else '')
        self.lon.set(f'{station.lon:.6f}' if station else '')
        self.grid_value.set(station.grid if station else '')
        self.opening_value.set(f'{opening:g}')
        config = settings['serial_config']
        self.protocol.set(config.protocol)
        self.port.set(config.port)
        self.baud.set(str(config.baud))
        for name, (enabled, port, host) in self.network_options.items():
            enabled.set(settings[f'{name}_enabled'])
            port.set(str(settings[f'{name}_port']))
            host.set(settings[f'{name}_host'])
        self.keep_in_beam.set(settings['keep_in_beam'])
        self.n1mm_name.set(settings['n1mm_name'])
        self.n1mm_feedback.set(settings['n1mm_feedback'])
        self.azimuth_offset.set(str(settings['azimuth_offset']))
        park = settings['park_azimuth']
        self.park_azimuth.set('' if park is None else str(park))
        self.bidirectional.set(settings['bidirectional'])
        self.rotctld_elevation.set(str(settings['rotctld_elevation']))
        self.rotctld_tolerance.set(str(settings['rotctld_tolerance']))
        for field, angle in zip(self.preset_angles, settings['presets']):
            field.set('' if angle is None else str(angle))
        for field, name in zip(self.preset_names, settings['preset_names']):
            field.set(name)
        for mode, variable in self.pointing_modes.items():
            variable.set(settings['pointing_modes'][mode])
        self.original_qrz_user = qrz_user
        self.qrz_user.set(qrz_user)
        self.qrz_password.set('')
        self.set_qrz_status(qrz_status)
        self.refresh_ports()
        self.select_section(section or self.section)
        self.update_mode()

    def set_qrz_status(self, key):
        self.qrz_status = key
        self.render_qrz_feedback()

    def set_qrz_test_status(self, key):
        self.qrz_test_status = key
        self.render_qrz_feedback()

    def qrz_fields_edited(self, *_):
        self.qrz_revision += 1
        self.set_qrz_test_status('')

    def render_qrz_feedback(self):
        key = self.qrz_test_status or self.qrz_status
        self.qrz_feedback.set(self.t(key))
        color = {'qrz_auth': '#ff757d', 'qrz_test_ok': '#70dfae'}.get(key, MUTED)
        self.qrz_status_label.configure(fg=color)

    def clear_qrz(self):
        self.qrz_user.set('')
        self.qrz_password.set('')
        self.set_qrz_status('qrz_clear_pending' if self.original_qrz_user else 'qrz_not_configured')
        self.qrz_user_entry.focus_set()

    def refresh_ports(self):
        ports = self.ports()
        current = self.port.get()
        self.port_combo['values'] = ([current] if current and current not in ports else []) + ports

    def refresh_language(self):
        for widget, key in self.localized:
            widget.configure(text=self.t(key))
        self.render_qrz_feedback()
        self.render_error()

    def update_mode(self):
        coords = self.mode.get() == 'coords'
        for widget in self.coordinate_widgets:
            (widget.grid if coords else widget.grid_remove)()
        for widget in self.grid_widgets:
            (widget.grid_remove if coords else widget.grid)()
        self.last_error = None
        self.render_error()

    def render_error(self):
        if self.last_error:
            message, values = self.last_error
            self.error_text.set(self.t.error(message, **values))
        else:
            self.error_text.set('')

    def show_error(self, section, message, **values):
        self.select_section(section)
        self.focus_section()
        self.last_error = str(message), values
        self.render_error()
        return False

    def set_coordinates(self, lat, lon):
        self.lat.set(f'{lat:.6f}')
        self.lon.set(f'{lon:.6f}')
        self.mode.set('coords')
        self.update_mode()

    def qrz_credentials(self):
        username, password = self.qrz_user.get().strip(), self.qrz_password.get()
        if not (username or password):
            return ('', '') if self.original_qrz_user else None
        if not username or (not password and username != self.original_qrz_user):
            raise ValueError('qrz_need_both')
        return (username, password) if password else None

    def commit(self):
        try:
            if self.mode.get() == 'grid':
                station = Station.from_values(self.name.get(), grid=canonical_locator(self.grid_value.get()))
            elif self.original_station is None and not (self.lat.get().strip() or self.lon.get().strip()):
                station = None
            else:
                station = Station.from_values(self.name.get(), self.lat.get(), self.lon.get())
            opening = number(self.opening_value.get(), 1, 360, 'Abertura do feixe')
        except ValueError as exc:
            return self.show_error('station', exc)
        try:
            credentials = self.qrz_credentials()
        except ValueError as exc:
            return self.show_error('qrz', exc)
        network = {}
        for name, (enabled, port, host) in self.network_options.items():
            try:
                network.update({f'{name}_enabled': enabled.get(), f'{name}_port': parse_udp_port(port.get()),
                                f'{name}_host': parse_ipv4(host.get())})
            except ValueError as exc:
                return self.show_error(name, exc)
        try:
            feedback = self.n1mm_feedback.get().strip()
            network['n1mm_feedback'] = parse_ipv4(feedback) if feedback else ''
        except ValueError as exc:
            return self.show_error('n1mm', exc)
        try:
            elevation = number(self.rotctld_elevation.get(), 0, 90, '')
            tolerance = number(self.rotctld_tolerance.get(), .1, 15, '')
        except ValueError:
            return self.show_error('rotctld', 'invalid_tracking_params')
        angles, names = [], []
        for slot, (angle, name) in enumerate(zip(self.preset_angles, self.preset_names), start=1):
            value = angle.get().strip()
            try:
                angles.append(parse_angle(value) if value else None)
            except ValueError:
                return self.show_error('presets', 'preset_invalid_angle', slot=slot)
            name = ' '.join(name.get().strip().splitlines())
            if len(name) > PRESET_NAME_LIMIT:
                return self.show_error('presets', 'preset_invalid_name', slot=slot)
            names.append(name)
        config = SerialSettings(self.protocol.get(), self.port.get(), int(self.baud.get()))
        try:
            offset = number(self.azimuth_offset.get(), -180, 180, '')
        except ValueError:
            return self.show_error('station', 'invalid_offset')
        try:
            park = self.park_azimuth.get().strip()
            park = parse_angle(park) if park else None
        except ValueError:
            return self.show_error('station', 'invalid_park')
        profile = PROFILES.get(config.protocol)
        if park is not None:
            travel = profile.travel if profile else PU2PTU_TRAVEL
            step = profile.step if profile else .001
            if mechanical_target(park, offset, travel, step=step) is None:
                return self.show_error('station', 'unreachable_angle')
        error = self.apply_callback(station, opening, {
            **network, 'serial_config': config, 'n1mm_name': self.n1mm_name.get().strip()[:64],
            'keep_in_beam': self.keep_in_beam.get(), 'presets': angles, 'preset_names': names,
            'azimuth_offset': offset, 'park_azimuth': park, 'bidirectional': self.bidirectional.get(),
            'rotctld_elevation': elevation, 'rotctld_tolerance': tolerance,
            'pointing_modes': {mode: variable.get() for mode, variable in self.pointing_modes.items()},
        }, credentials)
        if error:
            return self.show_error(error, 'listener_unavailable', port=network[f'{error}_port'])
        return True


class MapPanel(tk.Frame):
    def __init__(self, parent, font, settings, on_change, on_edit_station, on_select_target,
                 *, on_connect, connection_text, tile_store=None, translator=None):
        super().__init__(parent, bg=BG, padx=12, pady=12)
        self.font, self.t = font, translator or Translator()
        self.on_change = on_change
        self.on_edit_station, self.on_select_target = on_edit_station, on_select_target
        self.station = settings['station']
        self.initial_radius = settings['radius']
        self.opening, self.opacity = settings['opening'], settings['opacity']
        self.bidirectional = settings['bidirectional']
        self.beam_radius = settings['cone_radius']
        self.view = settings['view']
        self.target = self.azimuth = None
        self.route = self.long_route = ()
        self.target_label = self.target_source = ''
        self.paths = ()
        self.path_index = 0
        self.picker = None
        self.saved_view = None
        self.drag_origin = None
        self.dragged = False
        self.tiles = tile_store if tile_store is not None else TileStore()
        self.photo = self.base = self.base_key = self.last_draw = None
        self.map_status = ''
        self.last_retry = time.monotonic()
        self.closed = False
        self.dirty = True
        self.station_text = tk.StringVar()
        self.state_text = tk.StringVar()
        self.target_text = tk.StringVar()
        self.opacity_var = tk.DoubleVar(value=self.opacity * 100)
        self.opacity_text = tk.StringVar()
        self.radius_var = tk.DoubleVar(value=self.beam_radius)
        self.radius_text = tk.StringVar()

        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)

        def button(parent, text, callback):
            return tk.Button(parent, text=text, command=callback, bg=PANEL, fg=FG,
                             activebackground='#344c61', activeforeground=FG,
                             disabledforeground='#72808c', font=(font, 10), bd=0,
                             padx=8, pady=6, cursor='hand2')

        self.header = head = tk.Frame(self, bg=BG)
        head.grid(row=0, column=0, sticky='ew')
        head.columnconfigure(0, weight=1)
        self.title_font = tkfont.Font(root=self, family=font, size=15, weight='bold')
        self.title_label = tk.Label(head, bg=BG, fg=FG, font=self.title_font, anchor='w', justify='left')
        self.title_label.grid(row=0, column=0, sticky='ew')
        self.header_buttons = tk.Frame(head, bg=BG)
        self.header_buttons.grid(row=0, column=1, sticky='e')
        self.connect_button = button(self.header_buttons, self.t('connect'), on_connect)
        self.connect_button.grid(row=0, column=0, padx=(0, 6))
        self.station_button = button(self.header_buttons, '', self.station_action)
        self.station_button.grid(row=0, column=1)
        self.connection_label = tk.Label(head, textvariable=connection_text, bg=BG, fg=MUTED,
                                         font=(font, 9), anchor='e', justify='right')
        self.connection_label.grid(row=2, column=0, columnspan=2, sticky='ew')
        head.bind('<Configure>', self._layout_header)
        self.header_buttons.bind('<Configure>', self._layout_header)
        station_label = tk.Label(self, textvariable=self.station_text, bg=BG, fg=MUTED,
                                 font=(font, 10), anchor='w', justify='left')
        station_label.grid(row=1, column=0, sticky='ew', pady=(4, 7))
        controls = tk.Frame(self, bg=BG)
        controls.grid(row=2, column=0, sticky='ew', pady=(0, 7))
        controls.columnconfigure((0, 1), weight=1, uniform='map-navigation')
        self.center_button = button(controls, '', self.center_station)
        self.center_button.grid(row=0, column=0, sticky='ew', padx=(0, 4))
        self.fit_button = button(controls, '', self.fit_target)
        self.fit_button.grid(row=0, column=1, sticky='ew', padx=(0, 4))
        zoom_out = button(controls, '−', lambda: self.zoom_by(-1))
        zoom_out.grid(row=0, column=2, padx=(2, 4))
        zoom_in = button(controls, '+', lambda: self.zoom_by(1))
        zoom_in.grid(row=0, column=3)

        self.canvas = tk.Canvas(self, bg='#edf1ef', width=520, height=400, bd=0,
                                highlightthickness=1, highlightbackground=BG,
                                highlightcolor='#5ed4ee', takefocus=True, cursor='hand2')
        self.canvas.grid(row=3, column=0, sticky='nsew')
        self.image_id = self.canvas.create_image(0, 0, anchor='nw')
        self.canvas.bind('<Configure>', lambda event: self.invalidate(True))
        self.canvas.bind('<ButtonPress-1>', self.press)
        self.canvas.bind('<B1-Motion>', self.drag)
        self.canvas.bind('<ButtonRelease-1>', self.release)
        for key, dx, dy in (('Left', -64, 0), ('Right', 64, 0), ('Up', 0, -64), ('Down', 0, 64)):
            self.canvas.bind(f'<KeyPress-{key}>', lambda event, x=dx, y=dy: self.pan(x, y))

        footer = tk.Frame(self, bg=BG)
        footer.grid(row=4, column=0, sticky='ew', pady=(5, 0))
        footer.columnconfigure((0, 1), weight=1, uniform='cone-controls')
        tk.Label(footer, textvariable=self.opacity_text, bg=BG, fg=MUTED,
                 font=(font, 9)).grid(row=0, column=0, sticky='w')
        self.opacity_scale = tk.Scale(footer, from_=5, to=60, orient='horizontal',
                                      variable=self.opacity_var, command=self.change_opacity,
                                      showvalue=False, length=92, bg=BG, fg=FG,
                                      highlightthickness=0, troughcolor=PANEL, bd=0)
        self.opacity_scale.grid(row=1, column=0, sticky='ew', padx=(0, 6))
        tk.Label(footer, textvariable=self.radius_text, bg=BG, fg=MUTED,
                 font=(font, 9)).grid(row=0, column=1, sticky='w', padx=(6, 0))
        self.radius_scale = tk.Scale(footer, from_=MIN_CONE_RADIUS, to=MAX_CONE_RADIUS,
                                     orient='horizontal', variable=self.radius_var, command=self.change_radius,
                                     showvalue=False, length=92, bg=BG, fg=FG,
                                     highlightthickness=0, troughcolor=PANEL, bd=0)
        self.radius_scale.grid(row=1, column=1, sticky='ew', padx=(6, 0))
        attribution = tk.Label(footer, text='© OpenStreetMap contributors', bg=BG,
                               fg='#8ccde9', font=(font, 9), cursor='hand2', wraplength=180)
        attribution.grid(row=2, column=0, columnspan=2, sticky='e')
        attribution.bind('<Button-1>', lambda event: webbrowser.open('https://www.openstreetmap.org/copyright'))
        labels = (self.connection_label, station_label)
        for row, variable, color in ((5, self.state_text, MUTED), (6, self.target_text, '#ffd375')):
            label = tk.Label(self, textvariable=variable, bg=BG, fg=color, font=(font, 9),
                             anchor='w', justify='left')
            label.grid(row=row, column=0, sticky='ew', pady=(2, 0))
            labels += (label,)

        def resize(event):
            width = max(200, event.width - 24)
            for widget in (self.center_button, self.fit_button):
                widget.configure(wraplength=max(72, (width - 100) // 2 - 14))
            for widget in labels:
                widget.configure(wraplength=width)

        self.bind('<Configure>', resize)
        self.refresh_language()
        self.timer = self.after(100, self.poll)

    def refresh_language(self):
        self.title_label.configure(text=self.t('station_pick_title' if self.picker else 'map_title'))
        self.station_button.configure(text=self.t('back_config' if self.picker else 'station_settings'))
        for widget in (self.connect_button, self.connection_label):
            (widget.grid_remove if self.picker else widget.grid)()
        self.center_button.configure(text=self.t('center_station'))
        self.fit_button.configure(text=self.t('fit_target'))
        self.opacity_text.set(self.t('opacity', value=self.opacity * 100))
        self.radius_text.set(self.t('cone_radius', value=self.beam_radius))
        self.refresh_station_label()
        self.invalidate()
        self.after_idle(self._layout_header)

    def _layout_header(self, event=None):
        width = self.header.winfo_width()
        side_width = width - self.header_buttons.winfo_reqwidth() - 8
        words = self.title_label.cget('text').split()
        min_width = max(map(self.title_font.measure, words), default=0) + 4
        if side_width >= min_width:
            self.title_label.grid_configure(columnspan=1, padx=(0, 8))
            self.header_buttons.grid_configure(row=0)
            self.title_label.configure(wraplength=side_width - 4)
        else:
            self.title_label.grid_configure(columnspan=2, padx=0)
            self.header_buttons.grid_configure(row=1)
            self.title_label.configure(wraplength=max(1, width - 4))

    def refresh_station_label(self):
        station = self.station
        if self.picker:
            text = self.t('station_pick_hint')
        elif station:
            text = f'{station.name} · {station.lat:.5f}, {station.lon:.5f}'
            if station.grid:
                text += f' · {station.grid}'
        else:
            text = self.t('station_prompt')
        self.station_text.set(text)
        self.center_button.configure(state='normal' if station else 'disabled')
        self.fit_button.configure(state='normal' if self.target and not self.picker else 'disabled')

    def values(self):
        return {'station': self.station, 'radius': self.initial_radius, 'opening': self.opening,
                'opacity': self.opacity, 'cone_radius': self.beam_radius,
                'view': self.saved_view if self.picker else self.view}

    def set_opening(self, opening):
        self.opening = number(opening, 1, 360, 'Abertura do feixe')
        self.invalidate()
        self.on_change()

    def set_station(self, station):
        previous = self.station
        self.station = station
        self.set_target()
        if station and (previous is None or (previous.lat, previous.lon) != (station.lat, station.lon)):
            width, height = self.size()
            zoom = (self.view.zoom if previous and self.view else
                    fit_zoom(station, self.initial_radius, width, height))
            self.view = MapView(station.lat, station.lon, zoom)
        self.refresh_station_label()
        self.invalidate(True)
        self.on_change()

    def station_action(self):
        if self.picker:
            self.picker[1]()
        else:
            self.on_edit_station()

    def start_picker(self, select, cancel, point):
        self.saved_view = self.view
        self.picker = select, cancel
        if point:
            self.view = MapView(*point, self.current_view().zoom)
        self.canvas.configure(cursor='crosshair')
        self.refresh_language()
        self.invalidate(True)
        self.canvas.focus_set()

    def finish_picker(self):
        self.view = self.saved_view
        self.saved_view = self.picker = None
        self.canvas.configure(cursor='hand2')
        self.refresh_language()
        self.invalidate(True)

    def size(self):
        return max(200, self.canvas.winfo_width()), max(200, self.canvas.winfo_height())

    def current_view(self):
        width, height = self.size()
        if self.view is None:
            if self.station:
                zoom = fit_zoom(self.station, self.initial_radius, width, height)
                self.view = MapView(self.station.lat, self.station.lon, zoom)
            else:
                self.view = MapView(0, 0, 0)
        self.view = self.view.bounded(width, height)
        return self.view

    def set_view(self, view):
        view = view.bounded(*self.size())
        if view != self.view:
            self.view = view
            self.invalidate(True)
            if not self.picker:
                self.on_change()

    def center_station(self):
        if self.station:
            self.set_view(MapView(self.station.lat, self.station.lon, self.current_view().zoom))

    def fit_target(self):
        if self.route:
            self.set_view(fit_view(self.route, *self.size()))

    def zoom_by(self, change, anchor=None):
        current = self.current_view()
        width, height = self.size()
        zoomed = MapView(current.lat, current.lon, current.zoom + change).bounded(width, height)
        if anchor and zoomed.zoom != current.zoom:
            factor = 2**(zoomed.zoom - current.zoom) - 1
            zoomed = MapView(current.lat, current.lon, zoomed.zoom)
            zoomed = zoomed.shifted(factor * (anchor[0] - width / 2),
                                    factor * (anchor[1] - height / 2))
        self.set_view(zoomed)
        return 'break'

    def pan(self, dx, dy):
        self.set_view(self.current_view().shifted(dx, dy))
        return 'break'

    def press(self, event):
        self.canvas.focus_set()
        self.drag_origin = event.x, event.y
        self.dragged = False

    def drag(self, event):
        if self.drag_origin is None:
            return
        dx, dy = event.x - self.drag_origin[0], event.y - self.drag_origin[1]
        if not self.dragged and math.hypot(dx, dy) < 4:
            return
        self.dragged = True
        self.drag_origin = event.x, event.y
        self.canvas.configure(cursor='fleur')
        self.pan(-dx, -dy)

    def release(self, event):
        origin, self.drag_origin = self.drag_origin, None
        self.canvas.configure(cursor='crosshair' if self.picker else 'hand2')
        if origin is None or self.dragged or math.hypot(event.x - origin[0], event.y - origin[1]) >= 4:
            return
        width, height = self.size()
        if not (0 <= event.x < width and 0 <= event.y < height):
            return
        view = self.current_view()
        left, top = self.view_origin(view, width, height)
        y = top + event.y
        if 0 <= y <= TILE_SIZE * 2**view.zoom:
            lat, lon = world_latlon(left + event.x, y, view.zoom)
            if self.picker:
                self.picker[0](max(-MAX_LAT, min(MAX_LAT, lat)), lon)
            elif self.station:
                self.on_select_target(lat, lon)

    def change_opacity(self, value):
        self.opacity = max(.05, min(.6, float(value) / 100))
        self.opacity_text.set(self.t('opacity', value=self.opacity * 100))
        self.invalidate()
        self.on_change()

    def change_radius(self, value):
        self.beam_radius = number(value, MIN_CONE_RADIUS, MAX_CONE_RADIUS, 'Raio do cone')
        self.radius_text.set(self.t('cone_radius', value=self.beam_radius))
        self.invalidate()
        self.on_change()

    def set_heading(self, value):
        value = None if value is None else value % 360
        if value != self.azimuth:
            self.azimuth = value
            self.invalidate()

    def set_target(self, grid=None, *, point=None, label='', source=''):
        self.target, self.route, self.long_route = None, (), ()
        self.target_label = self.target_source = ''
        self.paths = ()
        self.path_index = 0
        try:
            if self.station and (grid or point is not None):
                lat, lon = locator_center(grid) if grid else point
                lat = number(lat, -90, 90, 'Latitude')
                lon = number(lon, -180, 180, 'Longitude')
                coordinates = (self.station.lat, self.station.lon, lat, lon)
                self.paths = path_headings(*coordinates)
                self.route = geodesic_path(*coordinates)
                self.long_route = long_geodesic_path(*coordinates)
                self.target = (canonical_locator(grid) if grid else '', lat, lon, *self.paths[0])
                self.target_label = label
                self.target_source = source or ('grid' if grid else 'qrz' if label else 'map')
        finally:
            self.refresh_station_label()
            self.invalidate()
        return self.target

    def select_path(self, index):
        if self.target:
            self.path_index = index
            self.target = (*self.target[:3], *self.paths[index])
            self.invalidate()

    def invalidate(self, base=False):
        self.dirty = True
        if base:
            self.base_key = None

    def poll(self):
        if self.closed:
            return
        self.tiles.poll()
        if self.map_status and time.monotonic() - self.last_retry > 30:
            self.last_retry = time.monotonic()
            self.invalidate(True)
        if self.tiles.version != self.last_draw:
            self.dirty = True
        if self.dirty and self.winfo_ismapped():
            self.redraw()
            self.dirty = False
            self.last_draw = self.tiles.version
        self.timer = self.after(100, self.poll)

    @staticmethod
    def view_origin(view, width, height):
        x, y = world_pixel(view.lat, view.lon, view.zoom)
        return x - width / 2, y - height / 2

    def basemap(self, view, width, height):
        key = (view, width, height, self.tiles.version)
        if key == self.base_key:
            return self.base
        level = math.floor(view.zoom)
        factor = 2**(view.zoom - level)
        span = 2**level
        left, top = self.view_origin(view, width, height)
        left, top = left / factor, top / factor
        x0, x1 = math.floor(left / TILE_SIZE), math.ceil((left + width / factor) / TILE_SIZE)
        y0, y1 = math.floor(top / TILE_SIZE), math.ceil((top + height / factor) / TILE_SIZE)
        keys = {(level, x % span, y) for x in range(x0, x1)
                for y in range(max(y0, 0), min(y1, span))}
        self.tiles.set_view(keys)
        mosaic = Image.new('RGB', ((x1 - x0) * TILE_SIZE, (y1 - y0) * TILE_SIZE), '#edf1ef')
        sketch = ImageDraw.Draw(mosaic)
        for x in range(x0, x1):
            for y in range(max(y0, 0), min(y1, span)):
                tile = self.tiles.get((level, x % span, y))
                dx, dy = (x - x0) * TILE_SIZE, (y - y0) * TILE_SIZE
                if tile is not None:
                    mosaic.paste(tile, (dx, dy))
                else:
                    sketch.rectangle((dx, dy, dx + TILE_SIZE - 1, dy + TILE_SIZE - 1), outline='#d6dfdc')
        self.base = mosaic.transform((width, height), Image.Transform.AFFINE,
                                     (1 / factor, 0, left - x0 * TILE_SIZE,
                                      0, 1 / factor, top - y0 * TILE_SIZE),
                                     resample=Image.Resampling.BILINEAR)
        self.base_key = key
        return self.base

    @staticmethod
    def copies(left, right, span, width):
        return range(math.ceil(-right / span), math.floor((width - left) / span) + 1)

    def draw_route(self, project, span, width, route, color, selected):
        path = [project(lat, lon) for lat, lon in route]
        xs = [x for x, _ in path]
        for copy in self.copies(min(xs), max(xs), span, width):
            points = [(x + copy * span, y) for x, y in path]
            self.canvas.create_line(points, fill=color, width=4 if selected else 2,
                                    dash=() if selected else (6, 5), tags='annotation')

    def draw_route_legend(self, width, height):
        x, y = width - 8, height - 8
        font = (self.font, 9)
        texts = (self.t('short_path'), self.t('long_path'))
        colors = (SHORT_PATH_COLOR, LONG_PATH_COLOR)
        labels = [self.canvas.create_text(x - 7, y - 11 - (1 - index) * 18, text=text,
                                          font=(self.font, 9, 'bold') if index == self.path_index else font,
                                          fill='#203c40', anchor='e', tags='annotation')
                  for index, text in enumerate(texts)]
        left = min(self.canvas.bbox(label)[0] for label in labels) - 32
        box = self.canvas.create_rectangle(left, y - 42, x, y, fill='white',
                                           outline='', tags='annotation')
        self.canvas.tag_lower(box, labels[0])
        for index, color in enumerate(colors):
            row = y - 11 - (1 - index) * 18
            self.canvas.create_line(left + 6, row, left + 25, row, fill=color,
                                    width=4 if index == self.path_index else 2,
                                    dash=() if index == self.path_index else (6, 5), tags='annotation')

    def draw_marker(self, x, y, text, color):
        self.canvas.create_oval(x - 5, y - 5, x + 5, y + 5, fill=color,
                                outline='white', width=2, tags='annotation')
        self.canvas.create_text(x + 9, y + 11, text=text, anchor='w', fill='#13383e',
                                font=(self.font, 10, 'bold'), tags='annotation')

    def draw_scale(self, view, left, top, height, span):
        y = max(0, min(span, top + height - 30))
        here = world_latlon(left + 16, y, view.zoom)
        there = world_latlon(left + 116, y, view.zoom)
        _, km100 = bearing_distance(*here, *there)
        exponent = 10**math.floor(math.log10(km100))
        nice = max(v * exponent for v in (1, 2, 5) if v * exponent <= km100)
        length = 100 * nice / km100
        scale = f'{nice:g} km' if nice >= 1 else f'{nice * 1000:g} m'
        self.canvas.create_rectangle(8, height - 39, 130, height - 7, fill='white',
                                     outline='', tags='annotation')
        self.canvas.create_line(16, height - 15, 16 + length, height - 15,
                                fill='#203c40', width=3, tags='annotation')
        self.canvas.create_text(16, height - 28, text=scale, anchor='w', fill='#203c40',
                                font=(self.font, 9), tags='annotation')

    def redraw(self):
        width, height = self.size()
        view = self.current_view()
        span = TILE_SIZE * 2**view.zoom
        left, top = self.view_origin(view, width, height)

        def project(lat, lon):
            x, y = world_pixel(lat, lon, view.zoom)
            return x - left, y - top

        self.canvas.delete('annotation')
        image = self.basemap(view, width, height)
        station = self.station
        if station:
            x, y = project(station.lat, station.lon)
            margin = self.beam_radius
            centers = [(x + copy * span, y) for copy in
                       self.copies(x - margin, x + margin, span, width)]
            if self.azimuth is not None and not self.picker:
                overlay = Image.new('RGBA', image.size)
                draw = ImageDraw.Draw(overlay)
                headings = (self.azimuth, self.azimuth + 180) if self.bidirectional else (self.azimuth,)
                for center in centers:
                    for heading in headings:
                        points = cone_polygon(center, heading, self.opening, self.beam_radius)
                        draw.polygon(points, fill=(22, 133, 237, round(255 * self.opacity)))
                        draw.line(points + [center], fill=(12, 104, 205, 200), width=2)
                        tip = bearing_tip(center, heading, self.beam_radius)
                        draw.line([center, tip], fill=(0, 106, 220, 240), width=2)
                image = Image.alpha_composite(image.convert('RGBA'), overlay).convert('RGB')
            for center in centers:
                if 0 <= center[0] <= width and 0 <= center[1] <= height:
                    self.draw_marker(*center, station.name, '#07596f')
        if self.target and not self.picker:
            routes = ((self.route, SHORT_PATH_COLOR), (self.long_route, LONG_PATH_COLOR))
            for index in (1 - self.path_index, self.path_index):
                self.draw_route(project, span, width, *routes[index], index == self.path_index)
            grid, lat, lon, bearing, km = self.target
            name = self.target_label or grid or self.t('map_point')
            x, y = project(lat, lon)
            for copy in self.copies(x, x, span, width):
                if 0 <= y <= height:
                    self.draw_marker(x + copy * span, y, name, '#e78c28')
            self.target_text.set(self.t('map_target', grid=name, bearing=bearing, distance=km))
        else:
            self.target_text.set('')
        heading = self.t('map_heading', angle=self.azimuth) if self.azimuth is not None else self.t('cone_hidden')
        self.state_text.set(self.t('map_state', heading=heading, opening=self.opening)
                            if station and not self.picker else '')
        self.canvas.create_text(25, 22, text='N ↑', fill='#153b43',
                                font=(self.font, 13, 'bold'), tags='annotation')
        self.draw_scale(view, left, top, height, span)
        if self.target and not self.picker:
            self.draw_route_legend(width, height)
        self.map_status = self.tiles.view_status()
        if self.map_status:
            text = self.canvas.create_text(width / 2, 9, text=self.t(self.map_status),
                                           anchor='n', width=max(100, width - 110),
                                           font=(self.font, 10, 'bold'), fill='#203c40',
                                           tags='annotation')
            x0, y0, x1, y1 = self.canvas.bbox(text)
            box = self.canvas.create_rectangle(x0 - 7, y0 - 3, x1 + 7, y1 + 3,
                                               fill='white', outline='', tags='annotation')
            self.canvas.tag_lower(box, text)
        self.photo = ImageTk.PhotoImage(image, master=self.canvas)
        self.canvas.itemconfigure(self.image_id, image=self.photo)
        self.canvas.tag_lower(self.image_id)

    def close(self):
        self.closed = True
        if self.timer:
            self.after_cancel(self.timer)
        self.tiles.close()
