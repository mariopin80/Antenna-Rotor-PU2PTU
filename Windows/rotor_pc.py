"""Rotor PU2PTU 1.5.2. Python 3.11+ / Tk / pySerial 3.5.
Controle de movimento no Arduino; Windows envia comandos e acompanha estado.
Execute --simular para experimentar sem hardware. Nao substitui ensaio real.
"""
from __future__ import annotations

import argparse
from collections import deque
from dataclasses import dataclass
import math
import queue
import threading
import time
import tkinter as tk
from tkinter import font as tkfont, ttk

try:
    import serial
    from serial.tools import list_ports
except ImportError:
    serial = None
    list_ports = None

from rotor_windows import configure_process, configure_window
from rotor_geo import MAX_LAT, MAX_LOCATOR_LENGTH, canonical_locator, locator_center, number, parse_angle
from rotor_dxcc import DxccCatalog
from rotor_pointing import PU2PTU_TRAVEL, antenna_azimuth, mechanical_target
from rotor_serial_profiles import PROFILES, SerialPositionReader
from rotor_rotctld import (INVALID, NOT_READY, REJECTED, UNIMPLEMENTED, RotctldServer)
from rotor_map import NETWORK_PORTS, PRESET_COUNT, SettingsStore, MapPanel, StationPanel
from rotor_network import (N1MM_FEEDBACK_PORT, WSJTX_TIMEOUT, QrzClient, inside_beam,
                           n1mm_command, n1mm_feedback, n1mm_socket, normalize_callsign, wsjtx_message)
from rotor_i18n import Translator, LANGUAGES, TEXT, flag_image
from PIL import ImageTk

PWM_LEVELS = (70, 90, 110, 140, 175, 220)

VERSION = "1.5.2"
FIRMWARE_VERSION = "1.2"
SIDEBAR_MIN_WIDTH, SIDEBAR_MAX_WIDTH = 260, 390
SETTINGS_MAX_WIDTH, MAP_MIN_WIDTH = 760, 340
LOOKUP_MODES = {'grid': 'pointing_grid', 'qrz': 'pointing_callsign', 'dxcc': 'DXCC'}
INITIAL_SPEED_DEADLINE = 2.5
INITIAL_SPEED_RETRY = .5
MODES = range(6)
REASONS = range(10)
TRACKING_COMMAND_INTERVAL = .55
TRACKING_TRAFFIC_TIMEOUT = 6
TRACKING_TARGET_TIMEOUT = 60
DIRECTIONS = ("N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S",
              "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW")
BG = "#111820"
PANEL = "#1c2834"
FG = "#e5edf5"
MUTED = "#9dafc0"
CYAN = "#5ed4ee"
GREEN = "#70dfae"
RED = "#ff757d"
JOG_GREEN = "#28634d"


@dataclass(frozen=True)
class Status:
    azimuth: float
    position: float
    bar: float
    mode: int
    direction: int
    pwm: int
    target: float | None
    limit: int
    reason: int

    @classmethod
    def parse(cls, line: str) -> Status:
        p = line.split(",")
        if len(p) != 10 or p[0] != "STAT":
            raise ValueError("Telemetria incompleta")
        az, pos, bar = map(float, p[1:4])
        mode, direction, pwm = map(int, p[4:7])
        target = None if p[7] == "NA" else float(p[7])
        limit, reason = map(int, p[8:10])
        values = (az, pos, bar) + (() if target is None else (target,))
        if not all(math.isfinite(v) for v in values):
            raise ValueError("Telemetria não finita")
        if not (0 <= az <= 360 and -20 <= pos <= 400 and 0 <= bar <= 100
                and mode in MODES and direction in (-1, 0, 1)
                and 0 <= pwm <= 255 and limit in (-1, 0, 1) and reason in REASONS):
            raise ValueError("Telemetria fora dos limites")
        if target is not None and not -5 <= target <= 365:
            raise ValueError("Alvo mecânico inválido")
        if (mode == 3) != (target is not None):
            raise ValueError("Alvo incompatível com o modo")
        return cls(az, pos, bar, mode, direction, pwm, target, limit, reason)


class SerialLink:
    """Somente esta thread usa a porta. Heartbeat depende do loop da janela.

    Não mantém JOG nem PING automaticamente: travamento da janela deixa
    expirar os prazos no Arduino. STOP limpa comandos pendentes.
    """
    def __init__(self, port: str, baud: int = 115200):
        self.port, self.baud = port, baud
        self.events = queue.Queue(maxsize=128)
        self.pending: deque[tuple[float, str]] = deque()
        self.lock = threading.Lock()
        self.quit = threading.Event()
        self.verified = False
        self.thread = threading.Thread(target=self._worker, daemon=True)
        self.thread.start()

    def _event(self, kind: str, payload=None):
        try:
            self.events.put_nowait((kind, payload))
        except queue.Full:
            self.quit.set()  # UI travada: para ao encerrar e deixa expirar o link.

    def send(self, command: str):
        if "\n" in command or "\r" in command or len(command) > 35:
            raise ValueError("Comando inválido")
        with self.lock:
            if command == "STOP":
                self.pending.clear()
                self.pending.append((time.monotonic(), command))
            elif self.verified and not self.quit.is_set():
                # Evita acumular renovações redundantes em uma conexão lenta.
                if command.startswith('MOVE,'):
                    self.pending = deque((t, c) for t, c in self.pending if not c.startswith('MOVE,'))
                elif command == 'PING' or command.startswith('JOG,'):
                    self.pending = deque((t, c) for t, c in self.pending if c != command)
                if len(self.pending) >= 16:
                    self.pending.clear()
                    self.pending.append((time.monotonic(), "STOP"))
                    self.quit.set()
                    return False
                self.pending.append((time.monotonic(), command))
            else:
                return False
        return True

    def next_command(self):
        with self.lock:
            return self.pending.popleft() if self.pending else None

    def discard_motion(self):
        with self.lock:
            self.pending = deque((t, command) for t, command in self.pending
                                 if not command.startswith(('MOVE,', 'JOG,')))

    def close(self):
        self.send("STOP")
        self.quit.set()

    def _worker(self):
        connection = None
        try:
            if serial is None:
                raise RuntimeError("serial_missing")
            connection = serial.Serial(self.port, self.baud, timeout=0.03,
                                       write_timeout=0.15)
            self._event("opened")
            start = time.monotonic()
            hello_at = 0.0
            rx = bytearray()
            overflow = False
            last_status = start
            speed_received = False
            speed_deadline = next_speed_query = 0.0

            def write(command):
                payload = (command + "\n").encode("ascii")
                if connection.write(payload) != len(payload):
                    raise RuntimeError("serial_partial")

            while not self.quit.is_set():
                now = time.monotonic()
                if not self.verified:
                    if now - start > 6:
                        raise RuntimeError("firmware_timeout")
                    if now - hello_at >= 0.5:
                        write("STOP")
                        write("HELLO")
                        hello_at = now
                else:
                    if now - last_status > 1.0:
                        raise RuntimeError("telemetry_missing")
                    if not speed_received:
                        if now >= speed_deadline:
                            raise RuntimeError("speed_timeout")
                        if now >= next_speed_query:
                            write("SPEED?")
                            next_speed_query = now + INITIAL_SPEED_RETRY
                while item := self.next_command():
                    sent_at, command = item
                    if command == "STOP" or time.monotonic() - sent_at < .30:
                        write(command)
                data = connection.read(min(max(connection.in_waiting, 1), 256))
                for byte in data:
                    if byte == 10:
                        if not overflow and rx:
                            line = rx.decode("ascii", errors="strict").strip()
                            if line.startswith("BOOT,") and self.verified:
                                raise RuntimeError("board_reset")
                            elif line.startswith("ROTOR,"):
                                if line != f"ROTOR,2,{FIRMWARE_VERSION}":
                                    raise RuntimeError("firmware_incompatible")
                                if not self.verified:
                                    self.verified = True
                                    last_status = time.monotonic()
                                    speed_deadline = last_status + INITIAL_SPEED_DEADLINE
                                    next_speed_query = last_status + INITIAL_SPEED_RETRY
                                    write("STOP")
                                    self._event("identified", FIRMWARE_VERSION)
                            elif self.verified and line.startswith("STAT,"):
                                try:
                                    state = Status.parse(line)
                                except ValueError:
                                    pass  # Uma linha corrompida não renova a validade.
                                else:
                                    last_status = time.monotonic()
                                    self._event("status", state)
                            elif self.verified and line.startswith("SPEED,"):
                                if len(line) == 7 and line[6] in "123456":
                                    speed_received = True
                                    self._event("speed", int(line[6]))
                            elif self.verified and (line.startswith("ERR,") or
                                                    line.startswith("OK,")):
                                self._event("reply", line)
                        rx.clear()
                        overflow = False
                    elif byte != 13 and not overflow:
                        if len(rx) < 180:
                            rx.append(byte)
                        else:
                            overflow = True
                            rx.clear()
        except (OSError, ValueError, RuntimeError) as exc:
            self._event("error", str(exc))
        finally:
            self.verified = False
            if connection is not None:
                try:
                    connection.write(b"STOP\n")
                except (OSError, ValueError):
                    pass
                try:
                    connection.close()
                except OSError:
                    pass
            self._event("closed")


class ControllerLink(SerialLink):
    """Mantém telemetria e temporizadores para perfis de terceiros."""

    def __init__(self, port, baud, protocol):
        self.protocol = protocol
        self.profile = PROFILES[protocol]
        super().__init__(port, baud)

    def _worker(self):
        connection = None
        profile = self.profile
        try:
            if serial is None:
                raise RuntimeError('serial_missing')
            connection = serial.Serial(self.port, self.baud, timeout=.03, write_timeout=.25)
            self.verified = profile.query is None
            self._event('opened')
            reader = SerialPositionReader(self.protocol)

            def write(data):
                if connection.write(data) != len(data):
                    raise RuntimeError('serial_partial')

            last_reply = time.monotonic()
            next_poll = last_control = 0.0
            motion = None
            while not self.quit.is_set():
                now = time.monotonic()
                if profile.query and now - last_reply > (1.0 if self.verified else 3.0):
                    raise RuntimeError('telemetry_missing' if self.verified else 'gs_no_position')
                while item := self.next_command():
                    sent_at, command = item
                    if not self.verified or (command != 'STOP' and now - sent_at >= .30):
                        continue
                    if command == 'STOP':
                        write(profile.stop)
                        motion = None
                    elif command.startswith('MOVE,'):
                        write(profile.move(float(command[5:])))
                        motion, last_control = 'auto', sent_at
                        next_poll = max(next_poll, now + profile.move_spacing)
                    elif profile.jog and command in ('JOG,L', 'JOG,R'):
                        if motion != command:
                            write(profile.jog[command == 'JOG,R'])
                        motion, last_control = command, sent_at
                    elif command == 'PING' and motion == 'auto':
                        last_control = sent_at
                if motion and now - last_control > (.85 if motion == 'auto' else .55):
                    write(profile.stop)
                    motion = None
                if profile.query and now >= next_poll:
                    write(profile.query)
                    next_poll = now + profile.poll_interval
                data = connection.read(min(max(connection.in_waiting, 1), 256))
                for state in reader.feed(data):
                    if not self.verified:
                        write(profile.stop)
                        self.verified = True
                    last_reply = time.monotonic()
                    self._event('status', state)
        except (OSError, ValueError, RuntimeError) as exc:
            self._event('error', str(exc))
        finally:
            if connection is not None:
                if self.verified:
                    try:
                        connection.write(profile.stop)
                    except (OSError, ValueError):
                        pass
                try:
                    connection.close()
                except OSError:
                    pass
            self.verified = False
            self._event('closed')


class DemoLink:
    """Prévia de interface independente; a validação do firmware usa o .ino real."""
    def __init__(self):
        self.events = queue.Queue()
        self.verified = True
        self.position = 125.0
        self.target = None
        self.direction = 0
        self.mode = 0
        self.reason = 0
        self.pwm = 0.0
        self.command_start = time.monotonic()
        self.last_tick = time.monotonic()
        self.last_ping = self.last_tick
        self.last_jog = self.last_tick
        self.closed = False
        self.speed_level = 6
        self.events.put(("identified", FIRMWARE_VERSION))
        self.events.put(("speed", self.speed_level))

    def send(self, command):
        now = time.monotonic()
        if command == "STOP":
            self.mode = self.direction = 0
            self.pwm = 0
            self.target = None
            self.reason = 0
        elif command == "PING":
            self.last_ping = now
        elif command == "SPEED?":
            self.events.put(("speed", self.speed_level))
        elif command.startswith("SPEED,"):
            if self.mode == 5:
                self.events.put(("reply", "ERR,CONFIG"))
            elif len(command) == 7 and command[6] in "123456":
                self.speed_level = int(command[6])
                self.pwm = min(self.pwm, PWM_LEVELS[self.speed_level-1])
                self.events.put(("speed", self.speed_level))
            else:
                self.events.put(("reply", "ERR,SPEED"))
        elif self.mode == 5:
            self.events.put(("reply", "ERR,CONFIG"))
        elif command.startswith("JOG,"):
            direction = -1 if command.endswith("L") else 1
            if self.mode != 2 or self.direction != direction:
                self.command_start = now
                self.pwm = 70
            self.direction = direction
            self.mode = 2
            self.reason = 0
            self.target = None
            self.last_jog = self.last_ping = now
        elif command.startswith("MOVE,"):
            az = parse_angle(command[5:]) % 360
            self.target = mechanical_target(az, 0, PU2PTU_TRAVEL, self.position)
            self.direction = 1 if self.target >= self.position else -1
            self.mode = 3
            self.reason = 0
            self.pwm = 70
            self.command_start = self.last_ping = now
            self.events.put(("reply", "OK,MOVE"))

    def tick(self):
        now = time.monotonic()
        dt = min(now - self.last_tick, .15)
        self.last_tick = now
        limit = -1 if self.position >= 368.18 else (1 if self.position <= -8.18 else 0)
        if self.mode in (2, 3):
            if now - self.last_ping > 1 or (self.mode == 2 and now - self.last_jog > .55):
                self.send("STOP")
                self.reason = 3
            elif (limit == -1 and self.direction == 1) or (limit == 1 and self.direction == -1):
                self.send("STOP")
                self.reason = 2
            elif self.mode == 3 and (abs(self.target - self.position) <= 1 or
                                     (self.target - self.position)*self.direction <= 0):
                self.send("STOP")
                self.reason = 1
            else:
                if self.mode == 2:
                    steps = (70, 90, 110, 140, 175, 220)
                    self.pwm = steps[min(self.speed_level-1, int((now-self.command_start)/.5))]
                else:
                    wanted = 70 + (PWM_LEVELS[self.speed_level-1]-70)*max(0, min(1, (abs(self.target-self.position)-1)/30))
                    change = 50*dt
                    self.pwm += max(-change, min(change, wanted-self.pwm))
                self.pwm = min(self.pwm, PWM_LEVELS[self.speed_level-1])
                self.position += self.direction*(self.pwm/220)*8*dt
        az = self.position % 360
        bar = max(0, min(100, (self.position+8.18)/376.36*100))
        self.events.put(("status", Status(az, self.position, bar, self.mode,
                          self.direction, int(self.pwm), self.target, limit, self.reason)))

    def close(self):
        self.send("STOP")
        self.closed = True
        self.verified = False


class RotorApp:
    def __init__(self, root: tk.Tk, simulate: bool = False, *, settings_dir=None, tile_store=None):
        self.root, self.simulate = root, simulate
        families = {str(f).casefold() for f in root.tk.call('font', 'families')}
        self.font_family = next((f for f in ('Segoe UI','DejaVu Sans','Liberation Sans','Helvetica')
                                 if f.casefold() in families), 'TkDefaultFont')
        self.settings_store = SettingsStore(settings_dir)
        self.map_settings = self.settings_store.load()
        self.t = Translator(self.map_settings['language'])
        self.save_timer = None
        self.save_error = self.closing = False
        self.link = None
        self.closing_link = None
        self.ready = False
        self.jog = 0
        self.jog_source = None
        self.last_state = None
        self.last_rx = self.last_ping = self.last_jog = 0.0
        self.last_logged = self.last_error = None
        self.speed_level = self.pending_speed = None
        self.connection_state = 'disconnected'
        self.connection_error = None
        self.settings_open = False
        self.n1mm = self.wsjtx = self.rotctld = None
        self.listener_addresses = {}
        self.n1mm_last = None
        self.n1mm_feedback_at = 0.0
        self.wsjtx_last = None
        self.wsjtx_selection = None
        self.tracking_owner = self.tracking_request = self.tracking_last_target = None
        self.tracking_paused = False
        self.tracking_activity = self.tracking_update = self.tracking_sent = 0.0
        self.local_motion_target = None
        self.local_motion_deadline = 0.0
        self.beam_notice = None
        self.saving_preset = False
        self.qrz = None
        self.qrz_auth_failed = False
        self.lookup_results = queue.Queue()
        self.lookup_id = 0
        self.lookup_busy = False
        self.lookup_source = ''
        self.lookup_status = ''
        self.localized = []
        self.log_entries = deque(maxlen=100)
        self.target_error = None
        self.sidebar_width = int(self.map_settings['sidebar_width'])
        self.display_scale = root.winfo_fpixels('1i') / 96
        self.angle = tk.StringVar()
        self.connection_text, self.azimuth_text = tk.StringVar(), tk.StringVar(value='—°')
        self.motion_text, self.tracking_text = tk.StringVar(), tk.StringVar()
        self.detail_text, self.target_text = tk.StringVar(), tk.StringVar()
        self.speed_value = tk.StringVar()
        self.grid_destination = tk.StringVar(value=self.map_settings['target_grid'])
        self.grid_result = tk.StringVar()
        self.callsign = tk.StringVar(value=self.map_settings['target_label']
                                     if self.map_settings['target_source'] in ('', 'qrz') else '')
        self.lookup_text = tk.StringVar()
        self.lookup_mode = tk.StringVar(value=self.map_settings['target_source'] or 'grid')
        self.integration_text = tk.StringVar()
        self.dxcc_query, self.dxcc_text = tk.StringVar(), tk.StringVar()
        self.dxcc_error = ''
        try:
            self.dxcc = DxccCatalog(self.settings_store.folder / 'cty.csv')
        except (ValueError, OSError):
            self.dxcc = None
        root.configure(bg=BG)
        root.geometry('1280x840'); root.minsize(980,720)
        root.protocol('WM_DELETE_WINDOW', self.close)
        self._build(tile_store)
        self._bind_panel_wheel()
        self.render_lookup_modes()
        self.angle.trace_add('write', lambda *_: self._update_enabled())
        self.grid_destination.trace_add('write', self.grid_edited)
        self.callsign.trace_add('write', self.callsign_edited)
        self.dxcc_query.trace_add('write', self.dxcc_edited)
        self.dxcc_edited()
        if self.dxcc is None:
            self.dxcc_error = 'dxcc_unavailable'
        configure_window(root)
        self.refresh_language()
        if self.grid_destination.get() and self.map_panel.station:
            self.calculate_grid(silent=True)
        elif self.map_settings['target_point'] and self.map_panel.station:
            self.preview_target(point=self.map_settings['target_point'], label=self.map_settings['target_label'],
                                source=self.map_settings['target_source'])
        for name in NETWORK_PORTS:
            endpoint = self.network_endpoint(name, self.map_settings)
            if endpoint:
                try:
                    self.open_listener(name, endpoint)
                except OSError:
                    pass
        self._render_connection()
        self.render_integrations()
        root.bind_all('<Escape>', self.stop)
        root.bind('<KeyPress-Left>', lambda e:self.key_start(e,-1))
        root.bind('<KeyPress-Right>', lambda e:self.key_start(e,1))
        root.bind('<KeyRelease-Left>', lambda e:self.key_release(e,-1))
        root.bind('<KeyRelease-Right>', lambda e:self.key_release(e,1))
        root.bind('<FocusOut>',self.focus_out)
        root.bind('<Unmap>',lambda e:self.release_jog() if e.widget is root else None)
        root.bind_all('<ButtonRelease-1>',self.mouse_release,add='+')
        self._update_enabled()
        root.after(50,self.tick)
        if simulate:root.after(100,self.toggle_connection)

    def _label(self,parent,key=None,variable=None,size=11,color=FG,**kw):
        widget=tk.Label(parent,text=self.t(key) if key else None,textvariable=variable,
                 bg=parent.cget('bg'),fg=color,font=(self.font_family,size),**kw)
        if key in TEXT:self.localized.append((widget,key))
        return widget

    def _button(self,parent,key,command=None,color=PANEL,**kw):
        widget=tk.Button(parent,text=self.t(key),command=command,bg=color,fg=FG,
                 activebackground='#344c61',activeforeground=FG,disabledforeground='#72808c',
                 bd=0,relief='flat',font=(self.font_family,9,'bold'),padx=3,pady=7,
                 cursor='hand2',**kw)
        if key in TEXT:self.localized.append((widget,key))
        return widget

    def _build_toolbar(self):
        self.toolbar = toolbar = tk.Frame(self.root, bg=BG, padx=12, pady=4)
        toolbar.grid(row=0, column=0, sticky='ew')
        toolbar.columnconfigure(0, weight=1)

        status = tk.Frame(toolbar, bg=BG)
        status.grid(row=0, column=0, sticky='ew', padx=(0, 10))
        brand = self._label(status, 'ROTOR · PU2PTU', size=14, anchor='w', justify='left')
        connection = self._label(status, variable=self.connection_text, size=9, color=MUTED,
                                 anchor='w', justify='left')
        self.speed_status = self._label(status, size=9, color=MUTED, anchor='w', justify='left')
        brand.pack(fill='x')
        connection.pack(fill='x')

        def wrap_status(event):
            for label in (brand, connection, self.speed_status):
                label.configure(wraplength=max(1, event.width - 4))

        status.bind('<Configure>', wrap_status)
        controls = tk.Frame(toolbar, bg=BG)
        controls.grid(row=0, column=1, sticky='e')
        self.park_button = self._button(controls, 'park', self.park)
        self.park_button.grid(row=0, column=0, padx=(0, 6))
        self.speed_panel = tk.Frame(controls, bg=BG)
        self.speed_panel.grid(row=0, column=1, padx=(0, 6))
        self._label(self.speed_panel, 'max_speed', size=9, color=MUTED).pack()
        self.speed_combo = ttk.Combobox(self.speed_panel, textvariable=self.speed_value,
                                        state='disabled', width=14, font=(self.font_family, 9))
        self.speed_combo.pack(fill='x')
        self.speed_combo.bind('<<ComboboxSelected>>', self.change_speed)
        self.connect_button = self._button(controls, 'connect', self.toggle_connection)
        self.connect_button.grid(row=0, column=2, padx=(0, 6))
        self.settings_button = self._button(controls, 'station_settings', self.edit_station)
        self.settings_button.grid(row=0, column=3)

    def _build(self, tile_store):
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)
        self._build_toolbar()
        self.body = tk.PanedWindow(self.root, orient='horizontal', bg='#314350', bd=0,
                                   sashwidth=7, sashrelief='flat', opaqueresize=True)
        self.body.grid(row=1, column=0, sticky='nsew')
        self.left_panel = tk.Frame(self.body, bg=BG)
        self.left_panel.columnconfigure(0, weight=1)
        self.left_panel.rowconfigure(1, weight=1)
        self.left_header = header = tk.Frame(self.left_panel, bg=BG, padx=12, pady=7)
        header.grid(row=0, column=0, columnspan=2, sticky='ew')
        self.left_canvas = tk.Canvas(self.left_panel, bg=BG, bd=0, highlightthickness=0, height=160)
        self.left_canvas.grid(row=1, column=0, sticky='nsew')
        self.left_scroll=ttk.Scrollbar(self.left_panel,orient='vertical',command=self.left_canvas.yview)
        self.left_canvas.configure(yscrollcommand=self.left_scroll.set)
        frame=tk.Frame(self.left_canvas,bg=BG,padx=12,pady=4)
        self.left_content=frame
        self.left_window=self.left_canvas.create_window(0,0,window=frame,anchor='nw')
        self.left_canvas.bind('<Configure>',self._resize_left)
        frame.bind('<Configure>',lambda e:self.root.after_idle(self._resize_left))
        self.right_host=tk.Frame(self.body,bg=BG)
        self.right_host.columnconfigure(0,weight=1);self.right_host.rowconfigure(0,weight=1)
        self.map_panel = MapPanel(self.right_host, self.font_family, self.map_settings, self.map_changed,
                                  self.select_map_target, tile_store=tile_store, translator=self.t)
        self.map_panel.grid(row=0,column=0,sticky='nsew')
        self._build_map_details()
        self.station_panel=StationPanel(self.right_host,self.font_family,self.t,
                                      self.apply_station_settings,self.close_station,
                                      self.choose_station_on_map,self.available_ports,self.test_qrz_account)
        self.station_panel.pack_propagate(False)
        self.station_panel.grid(row=0,column=0,sticky='nsw');self.station_panel.grid_remove()
        self.settings_max_width = round(SETTINGS_MAX_WIDTH * self.display_scale)
        self.right_host.bind('<Configure>', self._resize_settings)
        display = tk.Frame(header, bg=PANEL, pady=3)
        display.pack(fill='x')
        self._label(display,'current_azimuth',size=9,color=MUTED).pack()
        azimuth_label = self._label(display,variable=self.azimuth_text,size=42,color=CYAN)
        azimuth_label.pack()
        self.motion_label = self._label(display, variable=self.motion_text, size=9, color=GREEN,
                                        wraplength=208, justify='center')
        self.motion_label.pack()
        self.bar = tk.Canvas(display, bg=PANEL, height=13, bd=0, highlightthickness=0)
        self.bar.bind('<Configure>', lambda event: self.draw_bar())
        self.tracking_label = self._label(display, variable=self.tracking_text, size=9, color=CYAN,
                                          wraplength=208, justify='center')
        controls=tk.Frame(header,bg=BG);controls.pack(fill='x',pady=(6,2))
        controls.columnconfigure((0,1,2),weight=1,uniform='buttons')
        self.left_button=self._button(controls,'left');self.left_button.grid(row=0,column=0,sticky='ew',padx=(0,3))
        self.stop_button=self._button(controls,'stop',self.stop,color='#963d4a');self.stop_button.grid(row=0,column=1,sticky='ew',padx=2)
        self.right_button=self._button(controls,'right');self.right_button.grid(row=0,column=2,sticky='ew',padx=(3,0))
        for button in (self.left_button,self.right_button):
            button.configure(font=(self.font_family,9),padx=1)
        for button,direction in ((self.left_button,-1),(self.right_button,1)):
            button.bind('<ButtonPress-1>',lambda e,d=direction:self.start_jog(d,'mouse'))
            button.bind('<Leave>',lambda e:self.release_jog() if self.jog_source=='mouse' else None)
        self._label(header,'hold_hint',size=8,color=MUTED,wraplength=240,justify='left').pack(fill='x')
        self.grid_move_button = self._button(header, 'point_map', self.move_grid, color='#23617a', wraplength=240)
        azimuth_font = tkfont.Font(root=self.root, font=azimuth_label.cget('font'))
        button_font = tkfont.Font(root=self.root, font=self.stop_button.cget('font'))
        button_text = max(button_font.measure(label) for key in ('left', 'stop', 'right') for label in TEXT[key])
        self.sidebar_min_width = max(round(SIDEBAR_MIN_WIDTH * self.display_scale),
                                     azimuth_font.measure('359.9°') + 40, 3 * (button_text + 15) + 24)
        self.sidebar_max_width = max(self.sidebar_min_width, round(SIDEBAR_MAX_WIDTH * self.display_scale))
        self.sidebar_width = min(self.sidebar_max_width, max(self.sidebar_min_width, self.sidebar_width))
        self.body.add(self.left_panel, width=self.sidebar_width, minsize=self.sidebar_min_width, stretch='never')
        self.body.add(self.right_host, minsize=MAP_MIN_WIDTH, stretch='always')
        self.root.minsize(max(980, self.sidebar_min_width + MAP_MIN_WIDTH + int(self.body.cget('sashwidth'))), 720)
        self.body.bind('<Configure>', self._limit_sidebar)
        self.body.bind('<ButtonRelease-1>', lambda event: self.root.after_idle(self.save_sidebar_width), add='+')
        header.bind('<Configure>', self._resize_left)
        self.pointing_panel = tk.Frame(frame, bg=BG)
        self.pointing_panel.pack(fill='x')
        self.pointing_panel.columnconfigure(0, weight=1)
        self.pointing_blocks = {}
        for row, mode in enumerate(('angle', 'presets')):
            block = tk.Frame(self.pointing_panel, bg=BG)
            block.grid(row=row, column=0, sticky='ew')
            self.pointing_blocks[mode] = block

        angles = self.pointing_blocks['angle']
        self._label(angles,variable=self.target_text,size=10,color=MUTED,anchor='w',
                    wraplength=208,justify='left').pack(fill='x')
        target=tk.Frame(angles,bg=BG);target.pack(fill='x',pady=(3,6))
        self.entry=tk.Entry(target,textvariable=self.angle,font=(self.font_family,16),bg=PANEL,
                            fg=FG,insertbackground=FG,relief='flat',width=6)
        self.entry.pack(side='left',fill='x',expand=True,ipady=4,padx=(0,6));self.entry.bind('<Return>',self.move)
        self.move_button=self._button(target,'point',self.move,color='#23617a');self.move_button.pack(side='right')
        presets = self.pointing_blocks['presets']
        self._label(presets,'presets',size=10,color=MUTED,anchor='w',wraplength=208).pack(fill='x')
        memories=tk.Frame(presets,bg=BG)
        memories.pack(fill='x',pady=(3,0))
        memories.columnconfigure((0,1,2),weight=1,uniform='presets')
        self.preset_buttons=[]
        self.preset_font = tkfont.Font(root=self.root, family=self.font_family, size=9, weight='bold')
        self.preset_layout = None
        for index in range(PRESET_COUNT):
            button=self._button(memories,str(index+1),lambda slot=index:self.use_preset(slot))
            button.configure(font=self.preset_font, width=1, height=2)
            button.grid(row=index//3,column=index%3,sticky='nsew',padx=1,pady=1)
            self.preset_buttons.append(button)
        memories.rowconfigure((0, 1), minsize=self.preset_buttons[0].winfo_reqheight() + 2)
        self.save_preset_button=self._button(presets,'preset_save',self.toggle_preset_save,wraplength=208)
        self.save_preset_button.pack(fill='x',pady=(3,6))

        self.lookup_panel = tk.Frame(self.pointing_panel, bg=BG)
        self.lookup_panel.grid(row=2, column=0, sticky='ew', pady=(3, 0))
        self.lookup_panel.columnconfigure(0, weight=1)
        selectors = tk.Frame(self.lookup_panel, bg=BG)
        selectors.grid(row=0, column=0, sticky='ew')
        self.lookup_mode_buttons = {}
        for column, (mode, key) in enumerate(LOOKUP_MODES.items()):
            selector = tk.Radiobutton(selectors, text=self.t(key), value=mode, variable=self.lookup_mode,
                                      command=self._show_lookup_mode, indicatoron=False, bd=0, pady=5,
                                      font=(self.font_family, 9), bg=PANEL, fg=FG, selectcolor='#23617a',
                                      activebackground='#344c61', activeforeground=FG, cursor='hand2')
            selector.grid(row=0, column=column, sticky='ew', padx=1)
            selectors.columnconfigure(column, weight=1, uniform='lookup_modes')
            self.localized.append((selector, key))
            self.lookup_mode_buttons[mode] = selector
            block = tk.Frame(self.lookup_panel, bg=BG)
            block.grid(row=1, column=0, sticky='ew')
            self.pointing_blocks[mode] = block

        grid_block = self.pointing_blocks['grid']
        self._label(grid_block,'grid_label',color=MUTED,anchor='w',size=10,
                    wraplength=208,justify='left').pack(fill='x',pady=(3,2))
        grid=tk.Frame(grid_block,bg=BG);grid.pack(fill='x',pady=(2,4))
        self.grid_entry=tk.Entry(grid,textvariable=self.grid_destination,font=(self.font_family,12),
                    bg=PANEL,fg=FG,insertbackground=FG,relief='flat',width=7,
                    validate='key',validatecommand=(self.root.register(lambda v:len(v)<=MAX_LOCATOR_LENGTH),'%P'))
        self.grid_entry.pack(side='left',fill='x',expand=True,ipady=4,padx=(0,6))
        self.grid_entry.bind('<Return>',lambda e:self.calculate_grid())
        self.calculate_button=self._button(grid,'calculate',self.calculate_grid);self.calculate_button.pack(side='right')
        qrz_block = self.pointing_blocks['qrz']
        self._label(qrz_block,'callsign_label',color=MUTED,anchor='w',size=10,
                    wraplength=208,justify='left').pack(fill='x',pady=(3,2))
        lookup=tk.Frame(qrz_block,bg=BG);lookup.pack(fill='x',pady=(2,4))
        self.callsign_entry=tk.Entry(lookup,textvariable=self.callsign,font=(self.font_family,12),
                    bg=PANEL,fg=FG,insertbackground=FG,relief='flat',width=8)
        self.callsign_entry.pack(side='left',fill='x',expand=True,ipady=4,padx=(0,6))
        self.callsign_entry.bind('<Return>',self.lookup_callsign)
        self.lookup_button=self._button(lookup,'qrz_search',self.lookup_callsign)
        self.lookup_button.pack(side='right')
        self._label(qrz_block,variable=self.lookup_text,color='#ffd375',anchor='w',justify='left',
                    wraplength=208,size=9).pack(fill='x')
        dxcc_block = self.pointing_blocks['dxcc']
        self._label(dxcc_block, 'dxcc_query', color=MUTED, anchor='w', size=10,
                    wraplength=208, justify='left').pack(fill='x', pady=(3, 2))
        dxcc_row = tk.Frame(dxcc_block, bg=BG)
        dxcc_row.pack(fill='x', pady=(2, 4))
        self.dxcc_combo = ttk.Combobox(dxcc_row, textvariable=self.dxcc_query, width=13)
        self.dxcc_combo.pack(side='left', fill='x', expand=True, padx=(0, 6))
        self.dxcc_combo.bind('<Return>', self.preview_dxcc)
        self.dxcc_combo.bind('<<ComboboxSelected>>', self.preview_dxcc)
        self.dxcc_button = self._button(dxcc_row, 'calculate', self.preview_dxcc)
        self.dxcc_button.pack(side='right')
        self._label(dxcc_block, variable=self.dxcc_text, color='#ffd375', anchor='w',
                    size=9, wraplength=208, justify='left').pack(fill='x')
        self.integration_panel = tk.Frame(frame, bg=BG)
        self._label(self.integration_panel, variable=self.integration_text, size=9, color=MUTED,
                    anchor='w', wraplength=220, justify='left').pack(fill='x')
        self.wsjtx_preview_button = self._button(self.integration_panel, 'wsjtx_preview',
                                                 self.preview_wsjtx, wraplength=208)
        self.rearm_button = self._button(self.integration_panel, 'tracking_rearm',
                                         self.rearm_tracking, wraplength=208)
        self._label(frame,variable=self.detail_text,color=MUTED,anchor='w',justify='left',
                    wraplength=208,size=9).pack(fill='x')
        if self.simulate:self._label(frame,'simulation_hint',color='#ffd375',size=9,wraplength=208).pack(pady=(4,0))
        footer=tk.Frame(self.root,bg=BG,padx=12,pady=5);footer.grid(row=2,column=0,sticky='ew')
        self._label(footer,f'Rotor {VERSION} · Mario Pin – PU2PTU',size=9,color=MUTED).pack(side='left')
        flags=tk.Frame(footer,bg=BG);flags.pack(side='right')
        self.flag_buttons={};self.flag_photos=[];self.language_name=tk.StringVar()
        self._label(flags,variable=self.language_name,size=9,color=MUTED).pack(side='left',padx=(0,8))
        for language in LANGUAGES:
            photo=ImageTk.PhotoImage(flag_image(language),master=self.root);self.flag_photos.append(photo)
            wrapper=tk.Frame(flags,bg=BG);wrapper.pack(side='left',padx=3)
            button=tk.Button(wrapper,image=photo,command=lambda lang=language:self.set_language(lang),
                             bg=BG,activebackground=PANEL,bd=0,padx=3,pady=2,cursor='hand2',takefocus=True)
            button.pack()
            marker=tk.Frame(wrapper,height=2,bg=BG);marker.pack(fill='x')
            self.flag_buttons[language]=(button,marker)

    def _build_map_details(self):
        self.target_preview = preview = self.map_panel.target_area
        summary = self._label(preview, variable=self.grid_result, color='#ffd375', anchor='w',
                              justify='left', wraplength=320, size=9)
        summary.pack(fill='x')
        self.preview_actions = actions = tk.Frame(preview, bg=PANEL)
        self.path_button = self._button(actions, 'short_path', self.toggle_path, wraplength=250)
        self.clear_grid_button = self._button(actions, 'clear', self.clear_grid)
        for button in (self.path_button, self.clear_grid_button):
            button.configure(pady=3)
        self.clear_grid_button.pack(side='right')

        def fit_preview(event):
            width = event.width - 12
            summary.configure(wraplength=max(1, width - 4))
            self.path_button.configure(wraplength=max(1, width - self.clear_grid_button.winfo_reqwidth() - 18))

        preview.bind('<Configure>', fit_preview)

        events = self.map_panel.events_area
        self.log_toggle = self._button(events, '', self.toggle_event_log, anchor='w')
        self.log_toggle.configure(pady=3)
        self.log_toggle.pack(fill='x')
        self.log_box = tk.Frame(events, bg=BG)
        self.log = tk.Text(self.log_box, height=3, width=1, bg=PANEL, fg=FG, bd=0, font=(self.font_family, 9),
                           state='disabled', wrap='word')
        scroll = ttk.Scrollbar(self.log_box, orient='vertical', command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.log.pack(side='left', fill='both', expand=True)

    def _bind_panel_wheel(self):
        # Run before the Tk class bindings, which may change a combobox selection.
        tag = 'RotorPanelWheel'
        widgets = [self.root]
        while widgets:
            widget = widgets.pop()
            widget.bindtags((tag, *widget.bindtags()))
            widgets.extend(widget.winfo_children())
        self.root.bind_class(tag, '<MouseWheel>', self._panel_wheel)
        self.root.bind_class(tag, '<Button-4>', lambda event: self._panel_wheel(event, -1))
        self.root.bind_class(tag, '<Button-5>', lambda event: self._panel_wheel(event, 1))

    def _panel_wheel(self, event, units=0):
        if not units:
            if not event.delta:
                return 'break'
            units = max(1, abs(event.delta) // 120) * (-1 if event.delta > 0 else 1)
        # Tk can deliver a wheel event to the focused widget on Windows.
        pointer = str(self.root.tk.call('winfo', 'containing', '-displayof', self.root,
                                        event.x_root, event.y_root))
        canvas = self.map_panel.canvas
        if pointer == str(canvas):
            anchor = (event.x_root - canvas.winfo_rootx(), event.y_root - canvas.winfo_rooty())
            return self.map_panel.zoom_by(1 if units < 0 else -1, anchor)
        for panel, canvas in ((self.left_panel, self.left_canvas), (self.station_panel, self.station_panel.form),
                              (self.log_box, self.log)):
            if pointer == str(panel) or pointer.startswith(f'{panel}.'):
                start, end = canvas.yview()
                if end - start < 1:
                    canvas.yview_scroll(units, 'units')
                break
        return 'break'

    def _limit_sidebar(self, event):
        # O mínimo do mapa também limita o avanço da divisória para a direita.
        minimum = max(MAP_MIN_WIDTH, event.width - self.sidebar_max_width - int(self.body.cget('sashwidth')))
        if int(self.body.panecget(self.right_host, 'minsize')) != minimum:
            self.body.paneconfigure(self.right_host, minsize=minimum)

    def _resize_settings(self, event):
        self.station_panel.configure(width=min(self.settings_max_width, event.width))

    def _fit_preset_labels(self, width):
        # Margens do grid e do botão, incluindo o contorno de foco.
        available = width // 3 - 10
        if available < 1:
            return
        labels = tuple(line for button in self.preset_buttons for line in button.cget('text').splitlines())
        layout = (available, labels)
        if layout == self.preset_layout:
            return
        self.preset_layout = layout
        size = 9
        self.preset_font.configure(size=size)
        while size > 5 and max(map(self.preset_font.measure, labels), default=0) > available:
            size -= 1
            self.preset_font.configure(size=size)

    def _resize_left(self,event=None):
        if self.closing:return
        width=self.left_canvas.winfo_width()
        if width<=1:return
        self.left_canvas.itemconfigure(self.left_window,width=width)
        self._fit_preset_labels(width - 24)
        # A barra de rolagem também ocupa espaço: faça os textos quebrarem
        # dentro da largura útil, inclusive nas traduções mais compridas.
        def wrap_labels(parent, available):
            for child in parent.winfo_children():
                if isinstance(child,(tk.Label, tk.Button)) and int(child.cget('wraplength')):
                    if int(child.cget('wraplength')) != available:
                        child.configure(wraplength=available)
                if isinstance(child, tk.Frame):
                    wrap_labels(child, available)
        wrap_labels(self.left_content, max(1, width - 24))
        wrap_labels(self.left_header, max(1, self.left_header.winfo_width() - 24))
        required=self.left_content.winfo_reqheight()
        self.left_canvas.configure(scrollregion=(0,0,width,required))
        need=required>self.left_canvas.winfo_height()+2
        if need and not self.left_scroll.winfo_ismapped():self.left_scroll.grid(row=1,column=1,sticky='ns')
        elif not need and self.left_scroll.winfo_ismapped():self.left_scroll.grid_remove()

    def save_sidebar_width(self):
        if not self.closing:
            self.sidebar_width = min(self.sidebar_max_width, max(self.sidebar_min_width, self.left_panel.winfo_width()))
            self.map_changed()

    def set_language(self,language):
        if language not in LANGUAGES:return
        self.t.language=language
        self.refresh_language();self.map_changed()

    def refresh_language(self):
        self.root.title(f'Rotor — PU2PTU | {VERSION}'+(' | '+self.t('simulation') if self.simulate else ''))
        for widget,key in self.localized:widget.configure(text=self.t(key))
        self.language_name.set(LANGUAGES[self.t.language])
        for language,(_,marker) in self.flag_buttons.items():marker.configure(bg=CYAN if language==self.t.language else BG)
        self.speed_combo.configure(values=[self.t('speed_value',level=i) for i in range(1,7)])
        self._render_speed()
        self.map_panel.refresh_language();self.station_panel.refresh_language()
        self._render_connection()
        self.render_integrations()
        self.dxcc_text.set(self.t(self.dxcc_error) if self.dxcc_error else '')
        self.lookup_text.set(self.t(self.lookup_status) if self.lookup_status else '')
        self._render_status();self._render_grid();self._render_log();self._update_enabled()
        self._render_log_toggle()

    def uses_pu2ptu(self):
        return self.simulate or self.map_settings['serial_config'].protocol == 'PU2PTU'

    def _render_speed(self):
        if self.uses_pu2ptu():
            self.speed_panel.grid()
            self.bar.pack(fill='x', padx=8, pady=(2, 0), after=self.motion_label)
        else:
            self.speed_panel.grid_remove()
            self.bar.pack_forget()
        level = self.pending_speed[0] if self.pending_speed else self.speed_level
        self.speed_value.set(self.t('speed_value',level=level) if level else '—')
        if self.uses_pu2ptu() and self.link is not None and (self.pending_speed or not self.speed_level):
            self.speed_status.configure(text=self.t('speed_saving' if self.pending_speed else 'speed_wait'))
            self.speed_status.pack(fill='x')
        else:
            self.speed_status.pack_forget()

    def change_speed(self,event=None):
        level=self.speed_combo.current()+1
        if not self.ready or not self.link or not 1<=level<=6 or self.speed_combo.cget('state')=='disabled':
            self._render_speed();return
        if level==self.speed_level:return
        self.pending_speed=(level,time.monotonic())
        self.link.send(f'SPEED,{level}')
        self._render_speed();self._update_enabled()

    def apply_speed(self,level):
        if not 1<=level<=6:return
        self.speed_level=level
        if self.pending_speed and self.pending_speed[0]==level:
            self.pending_speed=None;self.log_message('speed_saved',level=level)
        self._render_speed();self._refresh_ready();self._update_enabled()

    def map_changed(self):
        if not hasattr(self,'map_panel') or self.closing:return
        if self.save_timer is not None:self.root.after_cancel(self.save_timer)
        self.save_timer=self.root.after(600,self.save_settings)

    def save_settings(self):
        self.save_timer=None
        values=dict(self.map_settings, **self.map_panel.values())
        target = self.map_panel.target
        source = self.map_panel.target_source
        if source == 'wsjtx':
            target, source = None, ''
        values.update(target_grid=target[0] if target else '',
                      target_point=target[1:3] if target and not target[0] else None,
                      target_label=self.map_panel.target_label if target else '', target_source=source,
                      sidebar_width=self.sidebar_width, language=self.t.language)
        try:self.settings_store.save(values)
        except OSError:
            if not self.save_error:self.log_message('settings_save_error');self.save_error=True

    def qrz_status(self):
        if self.qrz is None:
            return 'qrz_not_configured'
        return 'qrz_auth' if self.qrz_auth_failed else 'qrz_configured'

    def edit_station(self, section=None):
        if self.settings_open:
            if section and not self.map_panel.picker:
                self.station_panel.select_section(section)
                self.station_panel.focus_section()
            return
        self.stop()
        self.saving_preset = False
        self.lookup_id += 1
        self.station_panel.load(self.map_panel.station, self.map_panel.opening, self.map_settings,
                                section=section, qrz_user=self.qrz.username if self.qrz else '',
                                qrz_status=self.qrz_status())
        self.settings_open=True
        self.map_panel.grid_remove();self.station_panel.grid()
        self.station_panel.focus_section()
        self._update_enabled()

    def close_station(self):
        if self.map_panel.picker:
            self.map_panel.finish_picker()
        self.settings_open=False
        self.station_panel.qrz_password.set('')
        self.station_panel.grid_remove();self.map_panel.grid()
        self.map_panel.invalidate(True);self._render_grid();self._update_enabled()

    def choose_station_on_map(self):
        try:
            point = (number(self.station_panel.lat.get(), -MAX_LAT, MAX_LAT, 'Latitude do mapa'),
                     number(self.station_panel.lon.get(), -180, 180, 'Longitude'))
        except ValueError:
            point = None
        self.station_panel.grid_remove()
        self.map_panel.grid()
        self.map_panel.start_picker(self.pick_station_coordinates, self.return_to_station_editor, point)
        self._render_grid()

    def pick_station_coordinates(self, lat, lon):
        self.station_panel.set_coordinates(lat, lon)
        self.return_to_station_editor()

    def return_to_station_editor(self):
        self.map_panel.finish_picker()
        self.map_panel.grid_remove()
        self.station_panel.grid()
        self.station_panel.lat_entry.focus_set()

    def apply_station_settings(self, station, opening, options, credentials):
        error = self.configure_network(options)
        if error:
            return error
        changed = options['serial_config'] != self.map_settings['serial_config']
        self.map_settings.update(options)
        if changed and not self.simulate:
            self.disconnect('disconnected')
        if credentials is not None:
            username, password = credentials
            self.qrz = QrzClient(username, password) if username else None
            self.qrz_auth_failed = False
            self.set_lookup_status('')
        self.map_panel.bidirectional = options['bidirectional']
        self.map_panel.set_heading(self.current_azimuth())
        self.map_panel.set_opening(opening)
        self.apply_station(station)
        self.close_station()
        self.render_lookup_modes()
        self._render_connection()
        self._render_status()
        self.render_integrations()
        self.save_settings()
        return None

    def apply_station(self, station):
        previous_target = self.map_panel.target
        label, source, path = self.map_panel.target_label, self.map_panel.target_source, self.map_panel.path_index
        self.map_panel.set_station(station)
        if previous_target and source != 'grid':
            self.preview_target(point=previous_target[1:3], label=label, source=source)
        elif self.grid_destination.get().strip():
            self.calculate_grid(silent=True)
        else:
            self.target_error = None
        if previous_target and self.map_panel.target and self.map_panel.target[:3] == previous_target[:3]:
            self.map_panel.select_path(path)
        self._render_grid()
        self._update_enabled()

    def clear_grid(self):
        self.grid_destination.set('')
        self.callsign.set('')
        self.dxcc_query.set('')
        self.clear_target()

    def clear_target(self):
        self.target_error = None
        self.map_panel.set_target()
        self._render_grid()
        self._update_enabled()
        self.map_changed()

    def grid_edited(self, *_):
        self.lookup_id += 1
        self.set_lookup_status('')
        self.clear_target()

    def render_lookup_modes(self):
        show_qrz = self.map_settings['show_qrz_lookup']
        for column, (mode, button) in enumerate(self.lookup_mode_buttons.items()):
            shown = mode != 'qrz' or show_qrz
            (button.grid if shown else button.grid_remove)()
            button.master.columnconfigure(column, weight=int(shown))
        mode = self.lookup_mode.get()
        if mode not in LOOKUP_MODES or (mode == 'qrz' and not show_qrz):
            self.lookup_mode.set('grid')
        self._show_lookup_mode()

    def _show_lookup_mode(self):
        active = self.lookup_mode.get()
        for mode in LOOKUP_MODES:
            block = self.pointing_blocks[mode]
            (block.grid if mode == active else block.grid_remove)()
        self._render_grid()

    def visible_target(self):
        if self.map_panel.target_source == 'wsjtx' and not self.map_settings['wsjtx_enabled']:
            return None
        return self.map_panel.target

    def _render_grid(self):
        choosing_station = self.map_panel.picker is not None
        target = None if choosing_station else self.visible_target()
        summary = ''
        error = self.target_error if not choosing_station else None
        if target:
            grid, lat, lon, azimuth, distance = target
            key = 'grid_result' if grid else 'point_result'
            summary = self.t(key, grid=grid, lat=lat, lon=lon, azimuth=azimuth, distance=distance)
            if self.map_panel.target_label:
                summary = self.map_panel.target_label + ' · ' + summary
            if self.map_panel.target_source == 'dxcc':
                summary = self.t('dxcc_approximate') + '\n' + summary
        if error:
            summary = '\n'.join(filter(None, (summary, self.t.error(error[1]))))
        if target:
            path = self.t('long_path' if self.map_panel.path_index else 'short_path')
            self.path_button.configure(text=f'{path} ⇄')
            self.path_button.pack(side='left', padx=(0, 6))
            self.grid_move_button.pack(fill='x', pady=(4, 0))
        else:
            self.path_button.pack_forget()
            self.grid_move_button.pack_forget()
        if summary:
            self.preview_actions.pack(fill='x', pady=(3, 0))
        else:
            self.preview_actions.pack_forget()
        self.grid_result.set(summary)
        (self.target_preview.grid if summary else self.target_preview.grid_remove)()

    def toggle_path(self):
        if self.visible_target() and not self.settings_open:
            self.map_panel.select_path(1 - self.map_panel.path_index)
            self._render_grid()
            self._update_enabled()

    def calculate_grid(self,*,silent=False):
        if self.map_panel.station is None:
            if not silent:self.edit_station(section='station')
            return None
        try:
            grid=canonical_locator(self.grid_destination.get())
        except ValueError as exc:
            self.grid_edited()
            self.target_error = ('grid', str(exc))
            self._render_grid()
            return None
        if grid != self.grid_destination.get():
            self.grid_destination.set(grid)
        return self.preview_target(grid=grid)

    def select_map_target(self, lat, lon):
        if not self.settings_open and self.map_panel.station:
            self.clear_grid()
            self.preview_target(point=(lat, lon))

    def preview_target(self, *, grid=None, point=None, label='', source=''):
        self.target_error = None
        try:
            target = self.map_panel.set_target(grid, point=point, label=label, source=source)
        except ValueError as exc:
            source = source or ('grid' if grid else 'qrz' if label else 'map')
            self.target_error = (source, str(exc))
            target = None
        self._render_grid()
        self._update_enabled()
        self.map_changed()
        return target[3] if target else None

    def move_grid(self):
        target = self.visible_target()
        if target and self.grid_move_button.cget('state') == 'normal':
            self.send_move(target[3], allow_reverse=False)

    def dxcc_edited(self, *_):
        if self.map_panel.target_source == 'dxcc':
            self.clear_target()
        self.dxcc_error = ''
        self.dxcc_text.set('')
        if self.dxcc is not None:
            self.dxcc_combo.configure(values=[e.label for e in self.dxcc.search(self.dxcc_query.get())])

    def preview_dxcc(self, event=None):
        if self.settings_open or self.dxcc is None:
            return 'break'
        query = self.dxcc_query.get().strip()
        if not query:
            self.dxcc_combo.focus_set()
            self.dxcc_combo.event_generate('<Down>')
            return 'break'
        entities = self.dxcc.search(query)
        if len(entities) != 1:
            self.dxcc_error = 'dxcc_ambiguous' if entities else 'dxcc_unknown'
            self.dxcc_text.set(self.t(self.dxcc_error))
            if entities:
                self.dxcc_combo.focus_set()
                self.dxcc_combo.event_generate('<Down>')
            return 'break'
        if self.map_panel.station is None:
            self.edit_station(section='station')
            return 'break'
        entity = entities[0]
        self.lookup_id += 1
        if self.preview_target(point=entity.point, label=entity.label, source='dxcc') is not None:
            self.map_panel.fit_target()
        return 'break'

    def preview_wsjtx(self):
        if not self.wsjtx_selection or self.settings_open:
            return
        message = self.wsjtx_selection
        if self.map_panel.station is None:
            self.edit_station(section='station')
            return
        self.lookup_id += 1
        if message.grid:
            if self.preview_target(point=locator_center(message.grid), label=f'{message.call} {message.grid}'.strip(),
                                   source='wsjtx') is not None:
                self.map_panel.fit_target()
        elif message.call and self.qrz and not (self.lookup_busy or self.qrz_auth_failed):
            self.start_lookup(self.qrz, message.call, source='wsjtx')

    def callsign_edited(self, *_):
        self.lookup_id += 1
        self.set_lookup_status('')
        if self.map_panel.target_source == 'qrz':
            self.clear_target()

    def set_lookup_status(self, key):
        self.lookup_status = key
        self.lookup_text.set(self.t(key) if key else '')

    def lookup_callsign(self, event=None):
        if self.settings_open or self.lookup_busy or not self.map_settings['show_qrz_lookup']:
            return 'break'
        if self.map_panel.station is None:
            self.edit_station(section='station')
            return 'break'
        try:
            call = normalize_callsign(self.callsign.get())
        except ValueError as exc:
            self.set_lookup_status(str(exc))
            return 'break'
        if self.qrz is None or self.qrz_auth_failed:
            self.edit_station(section='qrz')
            return 'break'
        self.callsign.set(call)
        self.grid_destination.set('')
        self.set_lookup_status('qrz_loading')
        self.start_lookup(self.qrz, call)
        return 'break'

    def test_qrz_account(self):
        if not self.settings_open or self.lookup_busy:
            return
        panel = self.station_panel
        try:
            credentials = panel.qrz_credentials()
        except ValueError as exc:
            panel.set_qrz_test_status(str(exc))
            return
        client = self.qrz if credentials is None else (QrzClient(*credentials) if credentials[0] else None)
        if client is None:
            panel.set_qrz_test_status('qrz_need_both')
            return
        panel.set_qrz_test_status('qrz_testing')
        self.start_lookup(client, None, account_test=True)

    def start_lookup(self, client, call, *, account_test=False, source='qrz'):
        request_id = self.station_panel.qrz_revision if account_test else self.lookup_id
        self.lookup_busy = True
        self.lookup_source = 'test' if account_test else source
        self._update_enabled()

        def lookup():
            try:
                target = client.test_account() if account_test else client.find(call)
            except ValueError as exc:
                self.lookup_results.put((request_id, client, None, str(exc)))
            else:
                self.lookup_results.put((request_id, client, target, ''))

        threading.Thread(target=lookup, daemon=True).start()

    def poll_lookup(self):
        if not self.lookup_busy:
            return
        try:
            request_id, client, target, error = self.lookup_results.get_nowait()
        except queue.Empty:
            return
        self.lookup_busy = False
        source, self.lookup_source = self.lookup_source, ''
        if source == 'test':
            if self.settings_open and request_id == self.station_panel.qrz_revision:
                self.station_panel.set_qrz_test_status(error or 'qrz_test_ok')
        elif client is self.qrz:
            if error == 'qrz_auth':
                self.qrz_auth_failed = True
                if self.settings_open:
                    self.station_panel.set_qrz_status(self.qrz_status())
            if request_id == self.lookup_id and not self.settings_open:
                if source == 'qrz':
                    self.set_lookup_status(error)
                elif error:
                    self.target_error = ('wsjtx', error)
                    self._render_grid()
                if target and self.preview_target(point=(target.lat, target.lon), label=target.call,
                                                  source=source) is not None:
                    self.map_panel.fit_target()
        self._update_enabled()

    def render_presets(self, allow):
        if not allow:
            self.saving_preset = False
        labels_changed = False
        entries = zip(self.preset_buttons, self.map_settings['presets'], self.map_settings['preset_names'])
        for index, (button, angle, name) in enumerate(entries, start=1):
            label = '—' if angle is None else f'{angle:.1f}°'
            text = f'{name or index}\n{label}'
            if button.cget('text') != text:
                button.configure(text=text)
                labels_changed = True
            button.configure(state='normal' if allow and (self.saving_preset or angle is not None) else 'disabled')
        if labels_changed:
            self._fit_preset_labels(self.left_canvas.winfo_width() - 24)
        self.save_preset_button.configure(
            text=self.t('cancel' if self.saving_preset else 'preset_save'),
            state='normal' if allow else 'disabled')
        if self.saving_preset:
            self.save_preset_button.configure(text=self.t('preset_choose') + ' · ' + self.t('cancel'))

    def toggle_preset_save(self):
        if self.can_move():
            self.saving_preset = not self.saving_preset
            self.render_presets(True)

    def use_preset(self, index):
        if not self.can_move():
            return
        presets = self.map_settings['presets']
        if self.saving_preset:
            azimuth = self.current_azimuth()
            if azimuth is None:
                return
            presets[index] = azimuth
            self.saving_preset = False
            self.render_presets(True)
            self.save_settings()
            self.log_message('preset_saved',slot=index+1,angle=presets[index])
        elif presets[index] is not None:
            self.send_move(presets[index])

    def log_message(self,key,**values):
        self.log_entries.append((time.strftime('%H:%M:%S'),key,values));self._render_log()

    def toggle_event_log(self):
        if self.log_box.winfo_manager():
            self.log_box.pack_forget()
        else:
            self.log_box.pack(fill='x', pady=(3, 0))
        self._render_log_toggle()

    def _render_log_toggle(self):
        arrow = '▾' if self.log_box.winfo_manager() else '▸'
        self.log_toggle.configure(text=f'{arrow} {self.t("event_log")}')

    def _render_log(self):
        start, end = self.log.yview()
        self.log.configure(state='normal');self.log.delete('1.0','end')
        for timestamp,key,values in self.log_entries:
            text=self.t.error(values['message']) if key=='_error' else self.t(key,**values)
            self.log.insert('end',timestamp+'  '+text+'\n')
        if end >= 1 or not self.log_box.winfo_ismapped():
            self.log.see('end')
        else:
            self.log.yview_moveto(start)
        self.log.configure(state='disabled')

    @staticmethod
    def available_ports():
        try:
            return sorted(p.device for p in list_ports.comports()) if list_ports else []
        except OSError:
            return []

    def _render_connection(self):
        config = self.map_settings['serial_config']
        if self.ready:
            text = self.t('simulation') if self.simulate else self.t(
                'connected', protocol=config.protocol, port=config.port, baud=config.baud)
        else:
            text = self.t(self.connection_state, port=config.port)
        if self.connection_error:
            text += '\n' + self.t.error(self.connection_error)
        self.connection_text.set(text)

    def toggle_connection(self):
        if self.settings_open or (self.closing_link and self.closing_link.thread.is_alive()):
            return
        if self.link is not None:self.disconnect('disconnected');return
        config = self.map_settings['serial_config']
        self.connection_error = None
        if not self.simulate:
            if serial is None:
                self.connection_error = 'serial_missing'
                self.connection_state = 'connection_error'
                self._render_connection()
                return
            if not config.port or config.port not in self.available_ports():
                self.connection_state = 'port_unavailable' if config.port else 'select_port'
                self._render_connection()
                self.edit_station(section='connection')
                return
        self.last_state=None;self.last_logged=self.last_error=None
        self.ready=False;self.speed_level=self.pending_speed=None
        self.last_ping=0.0
        self.connection_state='connecting'
        self._render_connection()
        if self.simulate:
            self.link=DemoLink()
        elif self.uses_pu2ptu():
            self.link=SerialLink(config.port,config.baud)
        else:
            self.link=ControllerLink(config.port, config.baud, config.protocol)
        self._render_status();self._render_speed()
        self._update_enabled()

    def disconnect(self,key,error=None):
        self.release_tracking(pause=True)
        self.local_motion_target = None
        if self.link:
            self.link.close()
            if isinstance(self.link, SerialLink):
                self.closing_link = self.link
        self.link=None;self.ready=False
        self.set_jog(0)
        self.beam_notice=None
        self.saving_preset=False
        self.speed_level=self.pending_speed=None
        self.connection_state=key
        self.connection_error=error
        self._render_connection();self.azimuth_text.set('—°')
        self.last_state=None;self.map_panel.set_heading(None)
        self._render_status();self._render_speed();self.draw_bar();self._update_enabled()

    def serial_profile(self):
        return PROFILES[self.map_settings['serial_config'].protocol] if not self.uses_pu2ptu() else None

    def has_position_feedback(self):
        profile = self.serial_profile()
        return profile is None or profile.query is not None

    def supports_jog(self):
        profile = self.serial_profile()
        return profile is None or profile.jog is not None

    def _refresh_ready(self):
        valid = (self.link is not None and self.link.verified
                 and (self.last_state is not None or not self.has_position_feedback())
                 and (not self.uses_pu2ptu() or self.speed_level is not None))
        if valid and not self.ready:
            self.ready = True
            self.connection_state = 'connected'
            self._render_connection()
            self.log_message('connection_established')

    def can_move(self):
        state = self.last_state
        return (self.link is not None and self.link.verified and self.ready
                and not self.settings_open and not self.pending_speed
                and (not self.has_position_feedback()
                     or (state is not None and time.monotonic() - self.last_rx <= .8))
                and (not isinstance(state, Status) or (state.mode not in (1, 4, 5) and state.reason != 8)))

    def can_park(self):
        return (self.can_move() and self.has_position_feedback()
                and self.map_settings['park_azimuth'] is not None
                and self.resolve_target(self.map_settings['park_azimuth'], allow_reverse=False) is not None)

    def _update_enabled(self):
        connected = self.link is not None
        allow = self.can_move()
        for widget in (self.left_button, self.right_button):
            widget.configure(state='normal' if allow and self.supports_jog() else 'disabled')
        self.move_button.configure(state='normal' if allow and self.entered_angle() is not None else 'disabled')
        target = self.visible_target()
        can_point = allow and target and self.resolve_target(target[3], allow_reverse=False) is not None
        self.grid_move_button.configure(state='normal' if can_point else 'disabled')
        self.path_button.configure(state='normal' if target and not self.settings_open else 'disabled')
        self.park_button.configure(state='normal' if self.can_park() else 'disabled')
        self.calculate_button.configure(state='disabled' if self.settings_open else 'normal')
        lookup_allowed = self.map_settings['show_qrz_lookup'] and not (self.settings_open or self.lookup_busy)
        self.lookup_button.configure(state='normal' if lookup_allowed else 'disabled')
        self.dxcc_button.configure(state='normal' if self.dxcc and not self.settings_open else 'disabled')
        self.station_panel.qrz_test_button.configure(state='disabled' if self.lookup_busy else 'normal')
        self.stop_button.configure(state='normal' if connected else 'disabled')
        self.speed_combo.configure(state='readonly' if allow and self.uses_pu2ptu() else 'disabled')
        wait = self.closing_link is not None and self.closing_link.thread.is_alive()
        self.connect_button.configure(text=self.t('disconnect' if connected else 'connect'),
                                      state='disabled' if wait or self.settings_open else 'normal')
        self.settings_button.configure(state='disabled' if self.settings_open else 'normal')
        self.render_presets(allow)

    def set_jog(self, direction, source=None):
        self.jog, self.jog_source = direction, source
        for button, value in ((self.left_button, -1), (self.right_button, 1)):
            pressed = direction == value
            button.configure(bg=JOG_GREEN if pressed else PANEL,
                             activebackground=JOG_GREEN if pressed else '#344c61')

    def start_jog(self,direction,source):
        if not self.can_move() or not self.supports_jog():return 'break'
        if self.jog and self.jog!=direction:self.release_jog();return 'break'
        if self.jog==direction:return 'break'
        self.release_tracking(pause=True, stop=True)
        self.local_motion_target = None
        self.beam_notice = None
        self.set_jog(direction, source)
        if source == 'mouse':
            (self.left_button if direction < 0 else self.right_button).focus_set()
        self.link.send('JOG,L' if direction<0 else 'JOG,R');self.last_jog=time.monotonic()
        return 'break'

    def release_jog(self):
        if self.jog:
            self.set_jog(0)
            if self.link:self.link.send('STOP')

    def jog_has_focus(self, focus):
        return focus in tuple(map(str, (self.left_button, self.stop_button, self.right_button)))

    def key_start(self,event,direction):
        if self.jog_has_focus(str(self.root.tk.call('focus'))):
            return self.start_jog(direction,'keyboard')

    def key_release(self,event,direction):
        if self.jog_source=='keyboard' and self.jog==direction:self.release_jog();return 'break'

    def mouse_release(self,event):
        if self.jog_source=='mouse':self.release_jog()

    def focus_out(self,event):
        if self.closing:return
        def check():
            if self.closing:
                return
            focus = str(self.root.tk.call('focus'))
            if not focus or (self.jog_source == 'keyboard' and not self.jog_has_focus(focus)):
                self.release_jog()
        self.root.after(50,check)

    def stop(self, event=None, *, external=False):
        self.release_tracking(pause=True)
        self.local_motion_target = None
        self.beam_notice = None
        self.set_jog(0)
        fault = isinstance(self.last_state, Status) and self.last_state.mode == 4
        if self.link and not (external and fault):
            self.link.send('STOP')
            self.log_message('stop_requested')
        return 'break'

    def entered_angle(self):
        try:
            return parse_angle(self.angle.get())
        except ValueError:
            return None

    def move(self,event=None):
        if self.move_button.cget('state') == 'normal':
            value = self.entered_angle()
            if value is not None:
                self.send_move(value)
        return 'break'

    def current_azimuth(self):
        if self.last_state is not None:
            return antenna_azimuth(self.last_state.azimuth, self.map_settings['azimuth_offset'])
        return None

    def resolve_target(self, azimuth, *, allow_reverse=True, bidirectional=False):
        state = self.last_state
        profile = self.serial_profile()
        travel = profile.travel if profile else PU2PTU_TRAVEL
        step = profile.step if profile else .001
        both = allow_reverse and (self.map_settings['bidirectional'] or bidirectional)
        offset = self.map_settings['azimuth_offset']
        current = state.position if state else None
        if isinstance(state, Status) and state.limit:
            # O firmware sempre resolve a volta mais próxima de cada azimute.
            # Filtre essa escolha física antes de tentar o outro lóbulo.
            headings = (azimuth, azimuth + 180) if both else (azimuth,)
            candidates = [mechanical_target(heading, offset, travel, current, step=step)
                          for heading in headings]
            return min((target for target in candidates if target is not None
                        and (target - current) * state.limit >= 0),
                       key=lambda target: abs(target - current), default=None)
        return mechanical_target(azimuth, offset, travel, current, bidirectional=both, step=step)

    def send_target(self, mechanical, azimuth, *, tracking=False):
        command = mechanical % 360 if self.uses_pu2ptu() else mechanical
        if self.link.send(f'MOVE,{command:.3f}') is False:
            return False
        if not tracking:
            self.local_motion_target = mechanical
            self.local_motion_deadline = time.monotonic() + 60
            self.log_message('move_requested', angle=azimuth)
        return True

    def send_move(self, value, *, allow_reverse=True, bidirectional=False, external=False):
        if not self.can_move() or (external and self.tracking_owner is not None):
            return False
        mechanical = self.resolve_target(value, allow_reverse=allow_reverse, bidirectional=bidirectional)
        if mechanical is None:
            self.log_message('unreachable_angle')
            return False
        if not external:
            self.release_tracking(pause=True, stop=True)
        self.beam_notice = None
        self.release_jog()
        return self.send_target(mechanical, value)

    def park(self):
        if self.can_park():
            self.send_move(self.map_settings['park_azimuth'], allow_reverse=False)

    @staticmethod
    def network_endpoint(name, settings):
        if settings[f'{name}_enabled']:
            return settings[f'{name}_host'], settings[f'{name}_port']
        return None

    def open_listener(self, name, endpoint):
        host, port = endpoint
        listener = RotctldServer(host, port) if name == 'rotctld' else n1mm_socket(port, host)
        setattr(self, name, listener)
        self.listener_addresses[name] = endpoint

    def close_listener(self, name):
        listener = getattr(self, name)
        if listener is not None:
            if name == 'rotctld':
                listener.close(self.tracking_disconnected)
                self.tracking_paused = False
            else:
                listener.close()
            setattr(self, name, None)
        self.listener_addresses.pop(name, None)

    def configure_network(self, settings):
        desired = {name: self.network_endpoint(name, settings) for name in NETWORK_PORTS}
        changes = {name: endpoint for name, endpoint in desired.items()
                   if endpoint != self.listener_addresses.get(name)}
        old = self.listener_addresses.copy()
        released = []
        added = []
        try:
            for name, endpoint in changes.items():
                if name in old and any(other_endpoint and old[name][1] == other_endpoint[1]
                                       and (name == 'rotctld') == (other == 'rotctld')
                                       for other, other_endpoint in changes.items()):
                    self.close_listener(name)
                    released.append(name)
            for name, endpoint in changes.items():
                if endpoint:
                    # Open a new address before replacing an established listener.
                    current = getattr(self, name)
                    self.open_listener(name, endpoint)
                    added.append((name, current))
            for name, previous in added:
                if previous:
                    if name == 'rotctld':
                        previous.close(self.tracking_disconnected)
                        self.tracking_paused = False
                    else:
                        previous.close()
        except OSError:
            failed = name
            for name, previous in added:
                self.close_listener(name)
                if previous:
                    setattr(self, name, previous)
                    self.listener_addresses[name] = old[name]
            for name in released:
                try:
                    self.open_listener(name, old[name])
                except OSError:
                    pass
            return failed
        for name, endpoint in changes.items():
            if endpoint is None:
                self.close_listener(name)
            if name == 'n1mm':
                self.n1mm_last = None
            elif name == 'wsjtx':
                self.reset_wsjtx()
        return None

    def receive_udp(self, name, size):
        listener = getattr(self, name)
        if listener is not None:
            for _ in range(16):
                try:
                    yield listener.recvfrom(size)
                except BlockingIOError:
                    break
                except OSError:
                    self.close_listener(name)
                    break

    def poll_n1mm(self, now):
        stopped = False
        for packet, sender in self.receive_udp('n1mm', 1025):
            command = n1mm_command(packet, self.map_settings['n1mm_name'])
            if command is None:
                continue
            angle = command.heading
            self.n1mm_last = sender[0], command
            if angle is None:
                self.stop(external=True)
                stopped = True
            elif not stopped and self.can_move() and self.has_position_feedback() and not (self.jog or self.tracking_owner):
                azimuth = self.current_azimuth()
                both = self.map_settings['bidirectional'] or command.bidirectional
                if self.map_settings['keep_in_beam'] and (
                    inside_beam(azimuth, angle, self.map_panel.opening)
                    or (both and inside_beam(azimuth + 180, angle, self.map_panel.opening))
                ):
                    self.link.send('STOP')
                    self.local_motion_target = None
                    self.beam_notice = (angle, now + 3)
                    self.log_message('n1mm_inside', angle=angle)
                    self._render_status()
                else:
                    self.send_move(angle, bidirectional=command.bidirectional, external=True)
        host = self.map_settings['n1mm_feedback']
        azimuth = self.current_azimuth()
        if self.n1mm is None or not host or azimuth is None or now - self.last_rx > .8:
            return
        if now - self.n1mm_feedback_at >= .5:
            self.n1mm_feedback_at = now
            name = self.map_settings['n1mm_name']
            if not name and self.n1mm_last:
                name = self.n1mm_last[1].name
            report = n1mm_feedback(name, azimuth)
            if report:
                try:
                    self.n1mm.sendto(report, (host, N1MM_FEEDBACK_PORT))
                except OSError:
                    pass

    def reset_wsjtx(self):
        self.wsjtx_last = self.wsjtx_selection = None
        if self.lookup_source == 'wsjtx':
            self.lookup_id += 1
        if self.map_panel.target_source == 'wsjtx' or (self.target_error and self.target_error[0] == 'wsjtx'):
            self.clear_target()

    def poll_wsjtx(self, now):
        for packet, sender in self.receive_udp('wsjtx', 4097):
            message = wsjtx_message(packet)
            if message is None:
                continue
            peer = sender, message.instance
            if message.kind == 6:
                if self.wsjtx_last and self.wsjtx_last[0] == peer:
                    self.reset_wsjtx()
                continue
            if message.kind == 0 and self.wsjtx_last and self.wsjtx_last[0] != peer:
                continue
            if self.wsjtx_last and self.wsjtx_last[0] != peer:
                self.reset_wsjtx()
            self.wsjtx_last = peer, now
            if message.kind == 1 and message != self.wsjtx_selection:
                self.reset_wsjtx()
                self.wsjtx_last = peer, now
                self.wsjtx_selection = message
        if self.wsjtx is None or (self.wsjtx_last and now - self.wsjtx_last[1] > WSJTX_TIMEOUT):
            if self.wsjtx_last is not None:
                self.reset_wsjtx()

    def release_tracking(self, *, pause=False, stop=False):
        active = self.tracking_owner is not None
        if active and stop and self.link:
            self.link.send('STOP')
        if pause and (active or (self.rotctld and self.rotctld.clients)):
            self.tracking_paused = True
        self.tracking_owner = self.tracking_request = self.tracking_last_target = None
        self.tracking_sent = 0.0

    def rearm_tracking(self):
        if not self.settings_open and not self.jog:
            self.tracking_paused = False
            self.render_integrations()

    def tracking_disconnected(self, client):
        if self.tracking_owner is client:
            self.release_tracking(stop=True)

    def handle_rotctld(self, client, name, args):
        now = time.monotonic()
        if name == 'dump_caps':
            feedback = self.has_position_feedback()
            parked = self.map_settings['park_azimuth'] is not None and feedback
            elevation = f"{self.map_settings['rotctld_elevation']:.1f}"
            return 0, (('Model name', 'Rotor PU2PTU'), ('Mfg name', 'PU2PTU'),
                       ('Rot type', 'Azimuth'), ('Min Azimuth', '0.0'), ('Max Azimuth', '360.0'),
                       ('Min Elevation', elevation), ('Max Elevation', elevation),
                       ('Can get Position', 'Y' if feedback else 'N'),
                       ('Can set Position', 'Y' if feedback else 'N'),
                       ('Can Stop', 'Y' if feedback else 'N'), ('Can park', 'Y' if parked else 'N'))
        if name == 'get_pos':
            azimuth = self.current_azimuth()
            if azimuth is None or now - self.last_rx > .8:
                return NOT_READY, ()
            if client is self.tracking_owner:
                self.tracking_activity = now
            return 0, (('Azimuth', f'{azimuth:.6f}'),
                       ('Elevation', f"{self.map_settings['rotctld_elevation']:.6f}"))
        if not self.has_position_feedback():
            return UNIMPLEMENTED, ()
        if self.tracking_owner is not None and client is not self.tracking_owner:
            return REJECTED, ()
        if name == 'stop':
            if not self.link:
                return NOT_READY, ()
            if self.jog or self.local_motion_target is not None:
                return REJECTED, ()
            self.stop(external=True)
            return 0, ()
        local_motion = self.local_motion_target is not None or (
            self.tracking_owner is None and isinstance(self.last_state, Status) and self.last_state.mode in (2, 3)
        )
        if self.tracking_paused or self.jog or local_motion:
            return REJECTED, ()
        if not self.can_move():
            return NOT_READY, ()
        exact = name == 'park'
        azimuth = self.map_settings['park_azimuth'] if exact else float(args[0]) % 360
        if azimuth is None:
            return UNIMPLEMENTED, ()
        if self.resolve_target(azimuth, allow_reverse=not exact) is None:
            return INVALID, ()
        self.tracking_owner = client
        self.tracking_activity = self.tracking_update = now
        self.tracking_request = azimuth, exact
        return 0, ()

    def poll_tracking(self, now):
        if self.rotctld is not None:
            try:
                self.rotctld.poll(self.handle_rotctld, self.tracking_disconnected)
            except OSError:
                self.close_listener('rotctld')
        if self.tracking_owner is None:
            return
        if (now - self.tracking_activity > TRACKING_TRAFFIC_TIMEOUT
                or now - self.tracking_update > TRACKING_TARGET_TIMEOUT):
            self.release_tracking(stop=True)
            return
        if self.tracking_request is None or now - self.tracking_sent < TRACKING_COMMAND_INTERVAL:
            return
        if not self.can_move():
            return
        azimuth, exact = self.tracking_request
        self.tracking_request = None
        mechanical = self.resolve_target(azimuth, allow_reverse=not exact)
        if mechanical is None:
            self.release_tracking(stop=True)
            return
        tolerance = .05 if exact else self.map_settings['rotctld_tolerance']
        reference = self.tracking_last_target
        if reference is None:
            reference = self.last_state.position
        if abs(mechanical - reference) > tolerance and self.send_target(mechanical, azimuth, tracking=True):
            self.tracking_last_target = mechanical
            self.tracking_sent = now

    def render_integrations(self):
        lines = []
        for name in NETWORK_PORTS:
            endpoint = self.network_endpoint(name, self.map_settings)
            if endpoint:
                key = 'listener_active' if getattr(self, name) is not None else 'listener_unavailable'
                lines.append(self.t(f'{name}_tab') + ' · ' + self.t(key, host=endpoint[0], port=endpoint[1]))
        if self.n1mm_last:
            sender, command = self.n1mm_last
            action = self.t('stop') if command.heading is None else f'{command.heading:.1f}°'
            lines.append(f'N1MM+ · {sender} · {action}')
        if self.wsjtx_last:
            (sender, _), _ = self.wsjtx_last
            target = self.wsjtx_selection
            dx = ' '.join(filter(None, (target.call, target.grid))) if target else ''
            status = dx or self.t('wsjtx_no_target')
            if target and target.call and not target.grid:
                status += ' · ' + self.t('wsjtx_grid_missing')
            lines.append(f'WSJT-X · {sender[0]} · {status}')
        tracking = self.t('tracking_owner', host=self.tracking_owner.peer[0]) if self.tracking_owner else ''
        if tracking != self.tracking_text.get():
            self.tracking_text.set(tracking)
            if tracking:
                self.tracking_label.pack(fill='x')
            else:
                self.tracking_label.pack_forget()
        if self.tracking_paused:
            lines.append(self.t('tracking_paused'))
        elif self.rotctld and self.rotctld.clients:
            lines.append(self.t('tracking_clients', count=len(self.rotctld.clients)))
        text = '\n'.join(lines)
        if self.integration_text.get() != text:
            self.integration_text.set(text)
        if text:
            self.integration_panel.pack(fill='x', after=self.pointing_panel, pady=(0, 5))
        else:
            self.integration_panel.pack_forget()
        if self.wsjtx is not None:
            self.wsjtx_preview_button.pack(fill='x', pady=(3, 0))
        else:
            self.wsjtx_preview_button.pack_forget()
        target = self.wsjtx_selection
        available = target and (target.grid or (target.call and self.qrz and not (self.lookup_busy or self.qrz_auth_failed)))
        self.wsjtx_preview_button.configure(state='normal' if available and not self.settings_open else 'disabled')
        if self.tracking_paused and self.rotctld is not None:
            self.rearm_button.pack(fill='x', pady=(3, 0))
            self.rearm_button.configure(state='disabled' if self.settings_open or self.jog else 'normal')
        else:
            self.rearm_button.pack_forget()

    def draw_bar(self):
        self.bar.delete('all');width=max(100,self.bar.winfo_width())
        if not self.uses_pu2ptu():
            return
        self.bar.create_rectangle(2, 2, width-2, 11, outline=MUTED, width=1)
        if isinstance(self.last_state,Status):
            fraction=self.last_state.bar/100;x=5+fraction*(width-22)
            color=RED if fraction<.04 or fraction>.96 else GREEN
            self.bar.create_rectangle(x, 4, x+12, 9, fill=color, outline='')

    def _render_status(self):
        state=self.last_state
        if state is None:
            no_feedback = self.ready and not self.has_position_feedback()
            self.motion_text.set(self.t('position_unavailable' if no_feedback else
                                        'no_telemetry' if self.link is None else 'waiting_rotor'))
            self.target_text.set(self.t('target_label'))
            self.motion_label.configure(fg=MUTED)
            detail = ('select_port' if self.link is None else
                      'verifying' if self.uses_pu2ptu() else 'gs_verifying')
            if no_feedback:
                detail = 'dcu_one_way'
            elif self.connection_state == 'reason_3':
                detail = 'telemetry_expired'
            self.detail_text.set(self.t(detail))
            return
        azimuth = self.current_azimuth()
        self.azimuth_text.set(f'{round(azimuth, 1) % 360:05.1f}°')
        sector = int((azimuth + 11.25) / 22.5) % 16
        directions=DIRECTIONS
        if self.t.language in ('pt','es'):directions=('N','NNE','NE','ENE','E','ESE','SE','SSE','S','SSO','SO','OSO','O','ONO','NO','NNO')
        elif self.t.language=='de':directions=('N','NNO','NO','ONO','O','OSO','SO','SSO','S','SSW','SW','WSW','W','WNW','NW','NNW')
        elif self.t.language=='ru':directions=('С','ССВ','СВ','ВСВ','В','ВЮВ','ЮВ','ЮЮВ','Ю','ЮЮЗ','ЮЗ','ЗЮЗ','З','ЗСЗ','СЗ','ССЗ')
        cardinal = directions[sector]
        notice = ''
        if self.beam_notice and time.monotonic() < self.beam_notice[1]:
            notice = self.t('n1mm_inside', angle=self.beam_notice[0])
        if not isinstance(state,Status):
            self.motion_text.set(f'{cardinal} · {notice or self.t("unknown_motion")}')
            self.motion_label.configure(fg=GREEN if notice else MUTED)
            self.target_text.set(self.t('target_label'))
            self.detail_text.set(self.t('gs_position',angle=state.position))
            return
        arrows=''
        if state.direction:
            count=next((i for i,p in enumerate(PWM_LEVELS,1) if state.pwm<=p),6)
            arrows=('‹' if state.direction<0 else '›')*count
        motion = self.t(f'mode_{state.mode}') + (f'  {arrows}' if arrows else '')
        if notice and state.mode == 0:
            motion = notice
        self.motion_text.set(f'{cardinal} · {motion}')
        self.motion_label.configure(fg=RED if state.mode==4 or state.pwm>=220 else GREEN)
        self.target_text.set(self.t('active_target',target=antenna_azimuth(state.target, self.map_settings['azimuth_offset']),
                                                    remaining=abs(state.target-state.position))
                             if state.target is not None else self.t('target_label'))
        limit=self.t('left_limit' if state.limit==1 else 'right_limit' if state.limit==-1 else 'course_available')
        detail=self.t(f'reason_{state.reason}' if state.mode in (0,4) else f'mode_{state.mode}')
        text = self.t('detail', detail=detail, limit=limit, pwm=state.pwm)
        if self.map_settings['azimuth_offset']:
            text += '\n' + self.t('gs_position', angle=state.position)
        self.detail_text.set(text)

    def apply_status(self,state):
        self.last_state=state;self.last_rx=time.monotonic()
        self.map_panel.set_heading(self.current_azimuth())
        self._refresh_ready()
        if self.local_motion_target is not None and (
            abs(state.position - self.local_motion_target) <= 1.5 or self.last_rx > self.local_motion_deadline
        ):
            self.local_motion_target = None
        if isinstance(state,Status):
            blocked = state.mode in (1, 4, 5) or state.mode == 0 and state.reason in (2, 3, 8)
            if blocked:
                if self.jog:
                    self.set_jog(0)
                if self.tracking_owner is not None:
                    self.release_tracking(pause=True)
                    if isinstance(self.link, SerialLink):
                        self.link.discard_motion()
                self.local_motion_target = None
            key=state.mode,state.reason,state.limit
            if key!=self.last_logged:
                if state.mode in (0,4) and state.reason!=0:self.log_message(f'reason_{state.reason}')
                self.last_logged=key
        self._render_status();self.draw_bar();self._update_enabled()

    def tick(self):
        if self.closing:return
        now=time.monotonic();link=self.link
        if link:
            if isinstance(link,DemoLink):link.tick()
            for _ in range(128):
                try:kind,payload=link.events.get_nowait()
                except queue.Empty:break
                if kind == 'opened':
                    self._refresh_ready()
                    self._render_status()
                    self._update_enabled()
                elif kind=='status':self.apply_status(payload)
                elif kind=='speed':self.apply_speed(payload)
                elif kind=='identified':self.log_message('identified',version=payload);self.last_ping=0.0
                elif kind=='reply' and payload.startswith('ERR,'):
                    code=payload.split(',',1)[1]
                    if code in ('LOCAL', 'FAULT', 'CONFIG'):
                        if self.jog:
                            self.set_jog(0)
                        self.release_tracking(pause=True)
                        self.local_motion_target = None
                        if isinstance(self.link, SerialLink):
                            self.link.discard_motion()
                    if self.pending_speed and code in ('SPEED','CONFIG'):
                        self.pending_speed=None;self._render_speed();self._update_enabled()
                    if payload!=self.last_error:
                        self.log_message('err_'+code if 'err_'+code in TEXT else '_error',**({} if 'err_'+code in TEXT else {'message':payload}))
                        self.last_error=payload
                elif kind=='error':
                    self.log_message('_error',message=payload)
                    reason = 'speed_timeout' if payload == 'speed_timeout' else 'connection_error'
                    if payload == 'telemetry_missing' and self.last_state is not None:
                        reason = 'reason_3'
                    self.disconnect(reason,payload if reason == 'connection_error' else None)
                    break
                elif kind=='closed':self.disconnect('connection_closed');break
            if self.link is link:
                if self.last_state is not None and now-self.last_rx>.8:
                    self.log_message('telemetry_expired');self.disconnect('reason_3')
                else:
                    if link.verified and now-self.last_ping>=.2:link.send('PING');self.last_ping=now
                    if self.jog and self.ready and now-self.last_jog>=.15:
                        link.send('JOG,L' if self.jog<0 else 'JOG,R');self.last_jog=now
                    if self.pending_speed and now-self.pending_speed[1]>1.5:
                        self.pending_speed=None;self.log_message('speed_timeout')
                        # Falha de confirmacao encerra a conexao, nunca libera movimento
                        # com um limite que o operador pode acreditar ter sido aplicado.
                        self.disconnect('connection_error')
        if self.closing_link and not self.closing_link.thread.is_alive():
            self.closing_link = None
            self._update_enabled()
        self.poll_lookup()
        self.poll_n1mm(now)
        self.poll_wsjtx(now)
        self.poll_tracking(now)
        self.render_integrations()
        self.root.after(50,self.tick)

    def close(self):
        self.closing=True;self.release_jog()
        if self.save_timer is not None:self.root.after_cancel(self.save_timer)
        self.save_settings();self.map_panel.close()
        for name in NETWORK_PORTS:
            self.close_listener(name)
        link=self.link or self.closing_link
        if link:link.close()
        deadline=time.monotonic()+.45
        def finish():
            if isinstance(link,SerialLink) and link.thread.is_alive() and time.monotonic()<deadline:self.root.after(20,finish)
            else:
                for timer in self.root.tk.call('after','info'):self.root.after_cancel(timer)
                self.root.destroy()
        finish()


def main():
    parser = argparse.ArgumentParser(description=f"Rotor PU2PTU {VERSION}")
    parser.add_argument("--simular", action="store_true", help="Abre demonstração sem Arduino")
    args = parser.parse_args()
    configure_process()
    root = tk.Tk()
    RotorApp(root, args.simular)
    root.mainloop()


if __name__ == "__main__":
    main()
