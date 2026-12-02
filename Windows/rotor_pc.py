"""Rotor PU2PTU 1.4.3. Python 3.11+ / Tk / pySerial 3.5.
Controle de movimento no Arduino; Windows envia comandos e acompanha estado.
Execute --simular para experimentar sem hardware. Nao substitui ensaio real.
"""
from __future__ import annotations

import argparse
from collections import deque
from dataclasses import dataclass
import math
import queue
import sys
from pathlib import Path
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
from rotor_geo import MAX_LAT, MAX_LOCATOR_LENGTH, canonical_locator, number, parse_angle
from rotor_gs232 import parse_gs_position
from rotor_map import PRESET_COUNT, SettingsStore, MapPanel, StationPanel
from rotor_network import QrzClient, inside_beam, n1mm_command, n1mm_socket, normalize_callsign
from rotor_i18n import Translator, LANGUAGES, TEXT, flag_image
from PIL import ImageTk

PWM_LEVELS = (70, 90, 110, 140, 175, 220)

VERSION = "1.4.3"
FIRMWARE_VERSION = "1.2"
SIDEBAR_MIN_WIDTH, SIDEBAR_MAX_WIDTH = 260, 390
SETTINGS_MAX_WIDTH, MAP_MIN_WIDTH = 760, 340
INITIAL_SPEED_DEADLINE = 2.5
INITIAL_SPEED_RETRY = .5
MODES = {0: "Parado", 1: "Botões físicos", 2: "Manual pelo computador",
         3: "Apontamento automático", 4: "Falha — pressione PARAR após corrigir", 5: "Configuração local"}
REASONS = {0: "Parada pelo operador", 1: "Alvo atingido", 2: "Limite de curso",
           3: "Comunicação interrompida", 4: "Leitura do sensor inválida",
           5: "Sem mudança de posição por 8 s", 6: "Tempo de movimento excedido",
           7: "Controle pelos botões físicos", 8: "Dois botões físicos pressionados", 9: "Configuração local"}
ERRORS = {"LOCAL": "Os botões físicos têm o controle. Solte-os para usar o PC.",
          "FAULT": "Falha no rotor. Corrija a causa e pressione PARAR.",
          "ANGLE": "Ângulo inválido: use de 0° a 360°.",
          "COMMAND": "Comando não reconhecido pelo firmware.",
          "LINE": "Uma linha serial inválida foi descartada."}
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
                if command == "PING" or command.startswith("JOG,"):
                    self.pending = deque((t, c) for t, c in self.pending
                                         if c != command)
                if len(self.pending) >= 16:
                    self.pending.clear()
                    self.pending.append((time.monotonic(), "STOP"))
                    self.quit.set()
                else:
                    self.pending.append((time.monotonic(), command))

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
                with self.lock:
                    commands = list(self.pending)
                    self.pending.clear()
                for sent_at, command in commands:
                    if command == "STOP" or time.monotonic() - sent_at < 0.30:
                        write(command)
                data = connection.read(min(max(connection.in_waiting, 1), 256))
                for byte in data:
                    if byte == 10:
                        if not overflow and rx:
                            line = rx.decode("ascii", errors="strict").strip()
                            if line.startswith("BOOT,") and self.verified:
                                raise RuntimeError("board_reset")
                            elif line.startswith("ROTOR,"):
                                if line != "ROTOR,2,1.2":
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


class Gs232Link(SerialLink):
    """Consulta C e traduz apontamento, giro e parada para uma controladora Yaesu."""

    def __init__(self, port, baud, protocol):
        self.protocol = protocol
        super().__init__(port, baud)

    def _worker(self):
        connection = None
        try:
            if serial is None:
                raise RuntimeError('serial_missing')
            connection = serial.Serial(self.port, self.baud, timeout=.03, write_timeout=.15)
            self._event('opened')

            def write(command):
                data = (command + '\r').encode('ascii')
                if connection.write(data) != len(data):
                    raise RuntimeError('serial_partial')

            last_reply = time.monotonic()
            next_poll = 0.0
            motion = None
            last_control = 0.0
            frame = bytearray()
            overflow = False
            while not self.quit.is_set():
                now = time.monotonic()
                if now - last_reply > (1.0 if self.verified else 3.0):
                    raise RuntimeError('telemetry_missing' if self.verified else 'gs_no_position')
                if now >= next_poll:
                    write('C')
                    next_poll = now + .25
                with self.lock:
                    commands = list(self.pending)
                    self.pending.clear()
                for sent_at, command in commands:
                    if not self.verified or (command != 'STOP' and now - sent_at >= .30):
                        continue
                    if command == 'STOP':
                        write('S')
                        motion = None
                    elif command.startswith('MOVE,'):
                        angle = parse_angle(command[5:])
                        write(f'M{math.floor(angle + .5):03d}')
                        motion, last_control = 'auto', sent_at
                    elif command in ('JOG,L', 'JOG,R'):
                        if motion != command:
                            write(command[-1])
                        motion, last_control = command, sent_at
                    elif command == 'PING' and motion == 'auto':
                        last_control = sent_at
                if motion and now - last_control > (.85 if motion == 'auto' else .55):
                    write('S')
                    motion = None
                for byte in connection.read(min(max(connection.in_waiting, 1), 256)):
                    if byte in (10, 13):
                        state = parse_gs_position(frame.decode('ascii', 'replace'), self.protocol)
                        if state is not None and not overflow:
                            if not self.verified:
                                write('S')
                                self.verified = True
                            last_reply = time.monotonic()
                            self._event('status', state)
                        frame.clear()
                        overflow = False
                    elif not overflow:
                        if len(frame) < 48:
                            frame.append(byte)
                        else:
                            overflow = True
                            frame.clear()
        except (OSError, ValueError, RuntimeError) as exc:
            self._event('error', str(exc))
        finally:
            if connection is not None:
                if self.verified:
                    try:
                        connection.write(b'S\r')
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
            candidates = [az + 360*k for k in (-1, 0, 1)
                          if -4.09 <= az + 360*k <= 364.09]
            self.target = min(candidates, key=lambda p: abs(p - self.position))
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
        self.tile_store = tile_store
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
        self.n1mm = None
        self.beam_notice = None
        self.saving_preset = False
        self.qrz = None
        self.qrz_auth_failed = False
        self.lookup_results = queue.Queue()
        self.lookup_id = 0
        self.lookup_busy = False
        self.lookup_is_test = False
        self.lookup_status = ''
        self.localized = []
        self.log_entries = deque(maxlen=100)
        self.target_error = None
        self.sidebar_width = int(self.map_settings['sidebar_width'])
        self.display_scale = root.winfo_fpixels('1i') / 96
        self.angle = tk.StringVar()
        self.connection_text, self.azimuth_text = tk.StringVar(), tk.StringVar(value='—°')
        self.cardinal_text, self.motion_text = tk.StringVar(), tk.StringVar()
        self.detail_text, self.target_text = tk.StringVar(), tk.StringVar()
        self.speed_value, self.speed_hint = tk.StringVar(), tk.StringVar()
        self.grid_destination = tk.StringVar(value=self.map_settings['target_grid'])
        self.grid_result = tk.StringVar()
        self.callsign = tk.StringVar(value=self.map_settings['target_label'])
        self.lookup_text = tk.StringVar()
        root.configure(bg=BG)
        root.geometry('1280x840'); root.minsize(980,720)
        root.protocol('WM_DELETE_WINDOW', self.close)
        self._build()
        self.render_pointing_modes()
        self.angle.trace_add('write', lambda *_: self._update_enabled())
        self.grid_destination.trace_add('write', self.grid_edited)
        self.callsign.trace_add('write', self.callsign_edited)
        self.set_window_icon()
        self.refresh_language()
        if self.grid_destination.get() and self.map_panel.station:
            self.calculate_grid(silent=True)
        elif self.map_settings['target_point'] and self.map_panel.station:
            self.preview_target(point=self.map_settings['target_point'], label=self.callsign.get())
        try:
            self.configure_n1mm(self.map_settings)
        except OSError:
            pass
        self._render_connection()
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

    def _build(self):
        self.root.columnconfigure(0,weight=1);self.root.rowconfigure(0,weight=1)
        self.body = tk.PanedWindow(self.root, orient='horizontal', bg='#314350', bd=0,
                                   sashwidth=7, sashrelief='flat', opaqueresize=True)
        self.body.grid(row=0, column=0, sticky='nsew')
        self.left_panel = tk.Frame(self.body, bg=BG)
        self.left_panel.columnconfigure(0, weight=1)
        self.left_panel.rowconfigure(1, weight=1)
        self.left_header = header = tk.Frame(self.left_panel, bg=BG, padx=12, pady=10)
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
        self.map_panel=MapPanel(self.right_host,self.font_family,self.map_settings,self.map_changed,
                        self.edit_station,self.select_map_target,tile_store=self.tile_store,translator=self.t)
        self.map_panel.grid(row=0,column=0,sticky='nsew')
        self.station_panel=StationPanel(self.right_host,self.font_family,self.t,
                                      self.apply_station_settings,self.close_station,
                                      self.choose_station_on_map,self.available_ports,self.test_qrz_account)
        self.station_panel.pack_propagate(False)
        self.station_panel.grid(row=0,column=0,sticky='nsw');self.station_panel.grid_remove()
        self.settings_max_width = round(SETTINGS_MAX_WIDTH * self.display_scale)
        self.right_host.bind('<Configure>', self._resize_settings)
        self._label(header,'ROTOR · PU2PTU',size=16,anchor='w',wraplength=240).pack(fill='x')
        self._label(header,'subtitle',size=10,color=MUTED,anchor='w',wraplength=240).pack(fill='x',pady=(0,6))
        self.connect_button=self._button(header,'connect',self.toggle_connection)
        self.connect_button.pack(anchor='w')
        self._label(header,variable=self.connection_text,size=9,color=MUTED,anchor='w',
                    justify='left',wraplength=240).pack(fill='x',pady=(4,7))
        display=tk.Frame(header,bg=PANEL,pady=5);display.pack(fill='x')
        self._label(display,'current_azimuth',size=10,color=MUTED).pack()
        azimuth_label = self._label(display,variable=self.azimuth_text,size=42,color=CYAN)
        azimuth_label.pack()
        self._label(display,variable=self.cardinal_text,size=13,color='#ffd375').pack()
        self.motion_label=self._label(display,variable=self.motion_text,size=10,color=GREEN,
                                      wraplength=196,justify='center')
        self.motion_label.pack(pady=(4,0))
        self.bar=tk.Canvas(header,bg=BG,height=24,bd=0,highlightthickness=0)
        self.bar.pack(fill='x',pady=(9,0));self.bar.bind('<Configure>',lambda e:self.draw_bar())
        controls=tk.Frame(header,bg=BG);controls.pack(fill='x',pady=(7,4))
        controls.columnconfigure((0,1,2),weight=1,uniform='buttons')
        self.left_button=self._button(controls,'left');self.left_button.grid(row=0,column=0,sticky='ew',padx=(0,3))
        self.stop_button=self._button(controls,'stop',self.stop,color='#963d4a');self.stop_button.grid(row=0,column=1,sticky='ew',padx=2)
        self.right_button=self._button(controls,'right');self.right_button.grid(row=0,column=2,sticky='ew',padx=(3,0))
        for button in (self.left_button,self.right_button):
            button.configure(font=(self.font_family,9),padx=1)
        for button,direction in ((self.left_button,-1),(self.right_button,1)):
            button.bind('<ButtonPress-1>',lambda e,d=direction:self.start_jog(d,'mouse'))
            button.bind('<Leave>',lambda e:self.release_jog() if self.jog_source=='mouse' else None)
        self._label(header,'hold_hint',size=9,color=MUTED,wraplength=240,justify='left').pack(fill='x')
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
        self.speed_panel=tk.Frame(frame,bg=BG)
        self.speed_panel.pack(fill='x')
        self._label(self.speed_panel,'max_speed',size=10,color=MUTED,anchor='w',wraplength=208).pack(fill='x')
        self.speed_combo=ttk.Combobox(self.speed_panel,textvariable=self.speed_value,state='disabled',width=16)
        self.speed_combo.pack(fill='x',pady=(4,2));self.speed_combo.bind('<<ComboboxSelected>>',self.change_speed)
        self._label(self.speed_panel,variable=self.speed_hint,size=9,color=MUTED,anchor='w',
                    wraplength=208,justify='left').pack(fill='x',pady=(0,6))
        self.pointing_panel = tk.Frame(frame, bg=BG)
        self.pointing_panel.pack(fill='x')
        self.pointing_panel.columnconfigure(0, weight=1)
        self.pointing_blocks = {}
        for row, mode in enumerate(('angle', 'presets', 'grid', 'qrz')):
            block = tk.Frame(self.pointing_panel, bg=BG)
            block.grid(row=row, column=0, sticky='ew')
            self.pointing_blocks[mode] = block

        angles = self.pointing_blocks['angle']
        self._label(angles,variable=self.target_text,size=10,color=MUTED,anchor='w',
                    wraplength=208,justify='left').pack(fill='x')
        target=tk.Frame(angles,bg=BG);target.pack(fill='x',pady=(5,8))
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
        self.target_preview = tk.Frame(self.pointing_panel, bg=BG)
        self.target_preview.grid(row=len(self.pointing_blocks), column=0, sticky='ew')
        self._label(self.target_preview,variable=self.grid_result,color='#ffd375',anchor='w',justify='left',
                    wraplength=208,size=10).pack(fill='x',pady=(0,4))
        actions=tk.Frame(self.target_preview,bg=BG);actions.pack(fill='x',pady=(0,7))
        self.grid_move_button=self._button(actions,'point_grid',self.move_grid,color='#23617a',wraplength=240)
        self.grid_move_button.pack(fill='x')
        self.clear_grid_button=self._button(actions,'clear',self.clear_grid)
        self.clear_grid_button.pack(fill='x',pady=(3,0))
        self._label(frame,variable=self.detail_text,color=MUTED,anchor='w',justify='left',
                    wraplength=208,size=9).pack(fill='x')
        self.log=tk.Text(frame,height=2,width=1,bg=PANEL,fg=MUTED,bd=0,font=(self.font_family,9),
                         state='disabled',wrap='word')
        self.log.pack(fill='x',pady=(8,0))
        if self.simulate:self._label(frame,'simulation_hint',color='#ffd375',size=9,wraplength=208).pack(pady=(4,0))
        footer=tk.Frame(self.root,bg=BG,padx=12,pady=5);footer.grid(row=1,column=0,sticky='ew')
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

    def set_window_icon(self):
        configure_window(self.root)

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
        self.lookup_text.set(self.t(self.lookup_status) if self.lookup_status else '')
        self._render_status();self._render_grid();self._render_log();self._update_enabled()

    def uses_pu2ptu(self):
        return self.simulate or self.map_settings['serial_config'].protocol == 'PU2PTU'

    def _render_speed(self):
        if self.uses_pu2ptu():
            self.speed_panel.pack(fill='x', before=self.pointing_panel)
        else:
            self.speed_panel.pack_forget()
        level=self.pending_speed[0] if self.pending_speed else self.speed_level
        self.speed_value.set(self.t('speed_value',level=level) if level else '—')
        self.speed_hint.set(self.t('speed_saving') if self.pending_speed else
                            ('' if self.speed_level else self.t('speed_wait')))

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
        values.update(target_grid=target[0] if target else '',
                      target_point=target[1:3] if target and not target[0] else None,
                      target_label=self.map_panel.target_label,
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
        self.map_panel.invalidate(True);self._update_enabled()

    def choose_station_on_map(self):
        try:
            point = (number(self.station_panel.lat.get(), -MAX_LAT, MAX_LAT, 'Latitude do mapa'),
                     number(self.station_panel.lon.get(), -180, 180, 'Longitude'))
        except ValueError:
            point = None
        self.station_panel.grid_remove()
        self.map_panel.grid()
        self.map_panel.start_picker(self.pick_station_coordinates, self.return_to_station_editor, point)

    def pick_station_coordinates(self, lat, lon):
        self.station_panel.set_coordinates(lat, lon)
        self.return_to_station_editor()

    def return_to_station_editor(self):
        self.map_panel.finish_picker()
        self.map_panel.grid_remove()
        self.station_panel.grid()
        self.station_panel.lat_entry.focus_set()

    def apply_station_settings(self,station,opening,options,credentials):
        try:
            self.configure_n1mm(options)
        except OSError:
            return False
        changed = options['serial_config'] != self.map_settings['serial_config']
        self.map_settings.update(options)
        if changed and not self.simulate:
            self.disconnect('disconnected')
        if credentials is not None:
            username, password = credentials
            self.qrz = QrzClient(username, password) if username else None
            self.qrz_auth_failed = False
            self.set_lookup_status('')
        self._render_connection()
        self.render_pointing_modes()
        self.map_panel.set_opening(opening)
        self.apply_station(station);self.close_station();self.save_settings()
        return True

    def apply_station(self,station):
        previous_target = self.map_panel.target
        label = self.map_panel.target_label
        self.map_panel.set_station(station)
        if self.grid_destination.get().strip():self.calculate_grid(silent=True)
        elif previous_target and not previous_target[0]:
            self.preview_target(point=previous_target[1:3], label=label)
        else:self.target_error=None;self._render_grid()
        self._update_enabled()

    def clear_grid(self):
        self.grid_destination.set('')
        self.callsign.set('')

    def grid_edited(self, *_):
        self.lookup_id += 1
        self.set_lookup_status('')
        self.target_error = None
        self.map_panel.set_target()
        self._render_grid()
        self._update_enabled()
        self.map_changed()

    def render_pointing_modes(self):
        modes = self.map_settings['pointing_modes']
        for mode, block in self.pointing_blocks.items():
            (block.grid if modes[mode] else block.grid_remove)()

    def visible_target(self):
        target = self.map_panel.target
        if target:
            source = 'grid' if target[0] else ('qrz' if self.map_panel.target_label else 'map')
            if self.map_settings['pointing_modes'][source]:
                return target
        return None

    def _render_grid(self):
        modes = self.map_settings['pointing_modes']
        target = self.visible_target()
        point_to_grid = bool(target[0]) if target else modes['grid']
        self.grid_move_button.configure(text=self.t('point_grid' if point_to_grid else 'point_map'))
        summary = ''
        if self.target_error and modes[self.target_error[0]]:
            summary = self.t.error(self.target_error[1])
        elif target:
            grid, lat, lon, azimuth, distance = target
            key = 'grid_result' if grid else 'point_result'
            summary = self.t(key, grid=grid, lat=lat, lon=lon, azimuth=azimuth, distance=distance)
            if self.map_panel.target_label:
                summary = self.map_panel.target_label + '\n' + summary
        elif modes['grid'] or modes['map']:
            if not self.map_panel.station:
                summary = self.t('grid_initial')
            elif modes['grid'] and modes['map']:
                summary = self.t('grid_prompt')
            else:
                summary = self.t('grid_only_prompt' if modes['grid'] else 'map_only_prompt')
        self.grid_result.set(summary)
        (self.target_preview.grid if summary else self.target_preview.grid_remove)()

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
        if not self.settings_open and self.map_panel.station and self.map_settings['pointing_modes']['map']:
            self.clear_grid()
            self.preview_target(point=(lat, lon))

    def preview_target(self, *, grid=None, point=None, label=''):
        self.target_error = None
        try:
            target = self.map_panel.set_target(grid, point=point, label=label)
        except ValueError as exc:
            source = 'grid' if grid else ('qrz' if label else 'map')
            self.target_error = (source, str(exc))
            target = None
        self._render_grid()
        self._update_enabled()
        self.map_changed()
        return target[3] if target else None

    def move_grid(self):
        if self.grid_move_button.cget('state') == 'normal' and self.map_panel.target:
            self.send_move(self.map_panel.target[3])

    def callsign_edited(self, *_):
        self.lookup_id += 1
        self.set_lookup_status('')
        if self.map_panel.target_label:
            self.grid_edited()

    def set_lookup_status(self, key):
        self.lookup_status = key
        self.lookup_text.set(self.t(key) if key else '')

    def lookup_callsign(self, event=None):
        if self.settings_open or self.lookup_busy:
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

    def start_lookup(self, client, call, *, account_test=False):
        request_id = self.station_panel.qrz_revision if account_test else self.lookup_id
        self.lookup_busy = True
        self.lookup_is_test = account_test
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
        account_test, self.lookup_is_test = self.lookup_is_test, False
        if account_test:
            if self.settings_open and request_id == self.station_panel.qrz_revision:
                self.station_panel.set_qrz_test_status(error or 'qrz_test_ok')
        elif client is self.qrz:
            if error == 'qrz_auth':
                self.qrz_auth_failed = True
                if self.settings_open:
                    self.station_panel.set_qrz_status(self.qrz_status())
            if request_id == self.lookup_id and not self.settings_open:
                self.set_lookup_status(error)
                if target and self.preview_target(point=(target.lat,target.lon),label=target.call) is not None:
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
            presets[index] = self.last_state.azimuth
            self.saving_preset = False
            self.render_presets(True)
            self.save_settings()
            self.log_message('preset_saved',slot=index+1,angle=presets[index])
        elif presets[index] is not None:
            self.send_move(presets[index])

    def log_message(self,key,**values):
        self.log_entries.append((time.strftime('%H:%M:%S'),key,values));self._render_log()

    def _render_log(self):
        self.log.configure(state='normal');self.log.delete('1.0','end')
        for timestamp,key,values in self.log_entries:
            text=self.t.error(values['message']) if key=='_error' else self.t(key,**values)
            self.log.insert('end',timestamp+'  '+text+'\n')
        self.log.see('end');self.log.configure(state='disabled')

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
        if self.map_settings['n1mm_enabled'] and self.n1mm is None:
            text += '\n' + self.t('n1mm_unavailable', port=self.map_settings['n1mm_port'])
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
            self.link=Gs232Link(config.port,config.baud,config.protocol)
        self._render_status();self._render_speed()
        self._update_enabled()

    def disconnect(self,key,error=None):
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

    def _refresh_ready(self):
        valid=(self.link is not None and self.link.verified and self.last_state is not None
               and (not self.uses_pu2ptu() or self.speed_level is not None))
        if valid and not self.ready:
            self.ready=True;self.connection_state='connected'
            self._render_connection()
            self.log_message('connection_established')

    def can_move(self):
        state = self.last_state
        return (self.link is not None and self.link.verified and self.ready and state is not None
                and time.monotonic() - self.last_rx <= .8 and not self.settings_open and not self.pending_speed
                and (not isinstance(state, Status) or (state.mode not in (1, 4, 5) and state.reason != 8)))

    def _update_enabled(self):
        connected=self.link is not None
        allow=self.can_move()
        modes = self.map_settings['pointing_modes']
        for widget in (self.left_button,self.right_button):
            widget.configure(state='normal' if allow else 'disabled')
        self.move_button.configure(state='normal' if allow and modes['angle'] and self.entered_angle() is not None else 'disabled')
        self.grid_move_button.configure(state='normal' if allow and self.visible_target() else 'disabled')
        self.calculate_button.configure(state='normal' if modes['grid'] and not self.settings_open else 'disabled')
        self.lookup_button.configure(state='normal' if modes['qrz'] and not (self.settings_open or self.lookup_busy) else 'disabled')
        self.station_panel.qrz_test_button.configure(state='disabled' if self.lookup_busy else 'normal')
        self.stop_button.configure(state='normal' if connected else 'disabled')
        self.speed_combo.configure(state='readonly' if allow and self.uses_pu2ptu() else 'disabled')
        wait=self.closing_link is not None and self.closing_link.thread.is_alive()
        self.connect_button.configure(text=self.t('disconnect' if connected else 'connect'),
                                      state='disabled' if wait or self.settings_open else 'normal')
        self.render_presets(allow and modes['presets'])

    def set_jog(self, direction, source=None):
        self.jog, self.jog_source = direction, source
        for button, value in ((self.left_button, -1), (self.right_button, 1)):
            pressed = direction == value
            button.configure(bg=JOG_GREEN if pressed else PANEL,
                             activebackground=JOG_GREEN if pressed else '#344c61')

    def start_jog(self,direction,source):
        if not self.can_move():return 'break'
        if self.jog and self.jog!=direction:self.release_jog();return 'break'
        if self.jog==direction:return 'break'
        self.beam_notice=None
        self.set_jog(direction,source)
        if source == 'mouse':
            (self.left_button if direction < 0 else self.right_button).focus_set()
        self.link.send('JOG,L' if direction<0 else 'JOG,R');self.last_jog=time.monotonic()
        return 'break'

    def release_jog(self):
        if self.jog:
            self.set_jog(0)
            if self.link:self.link.send('STOP')

    def key_start(self,event,direction):
        if self.root.focus_get() in (self.left_button, self.stop_button, self.right_button):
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
            focus = self.root.focus_get()
            if focus is None or (self.jog_source == 'keyboard' and
                                 focus not in (self.left_button, self.stop_button, self.right_button)):
                self.release_jog()
        self.root.after(50,check)

    def stop(self,event=None):
        self.beam_notice=None
        self.set_jog(0)
        if self.link:self.link.send('STOP');self.log_message('stop_requested')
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

    def send_move(self, value):
        if self.can_move():
            self.beam_notice=None
            self.release_jog()
            self.link.send(f'MOVE,{value:.3f}')
            self.log_message('move_requested',angle=value)

    def configure_n1mm(self, settings):
        listener = None
        if settings['n1mm_enabled']:
            port = settings['n1mm_port']
            if self.n1mm is not None and self.map_settings['n1mm_port'] == port:
                return
            listener = n1mm_socket(port)
        if self.n1mm is not None:
            self.n1mm.close()
        self.n1mm = listener

    def poll_n1mm(self):
        if self.n1mm is None:
            return
        for _ in range(16):
            try:
                packet = self.n1mm.recv(1025)
            except BlockingIOError:
                break
            except OSError:
                self.n1mm.close()
                self.n1mm = None
                self._render_connection()
                break
            command = n1mm_command(packet, self.map_settings['n1mm_name'])
            if command is None:
                continue
            angle = command.heading
            if angle is None:
                self.stop()
            elif self.can_move() and not self.jog:
                if self.map_settings['keep_in_beam'] and inside_beam(self.last_state.azimuth, angle,
                                                                  self.map_panel.opening):
                    self.link.send('STOP')
                    self.beam_notice = (angle, time.monotonic() + 3)
                    self.log_message('n1mm_inside',angle=angle)
                    self._render_status()
                else:
                    self.send_move(angle)

    def draw_bar(self):
        self.bar.delete('all');width=max(100,self.bar.winfo_width())
        if not self.uses_pu2ptu():
            return
        self.bar.create_rectangle(2,4,width-2,20,outline=MUTED,width=1)
        if isinstance(self.last_state,Status):
            fraction=self.last_state.bar/100;x=5+fraction*(width-22)
            color=RED if fraction<.04 or fraction>.96 else GREEN
            self.bar.create_rectangle(x,7,x+12,17,fill=color,outline='')

    def _render_status(self):
        state=self.last_state
        if state is None:
            self.cardinal_text.set(self.t('no_telemetry' if self.link is None else 'waiting_rotor'))
            self.motion_text.set(self.t('unknown_motion'));self.target_text.set(self.t('target_label'))
            self.motion_label.configure(fg=MUTED)
            detail = ('select_port' if self.link is None else
                      'verifying' if self.uses_pu2ptu() else 'gs_verifying')
            if self.connection_state == 'reason_3':
                detail = 'telemetry_expired'
            self.detail_text.set(self.t(detail))
            return
        self.azimuth_text.set(f'{state.azimuth:05.1f}°')
        sector=int(((state.azimuth%360)+11.25)/22.5)%16
        directions=DIRECTIONS
        if self.t.language in ('pt','es'):directions=('N','NNE','NE','ENE','E','ESE','SE','SSE','S','SSO','SO','OSO','O','ONO','NO','NNO')
        elif self.t.language=='de':directions=('N','NNO','NO','ONO','O','OSO','SO','SSO','S','SSW','SW','WSW','W','WNW','NW','NNW')
        elif self.t.language=='ru':directions=('С','ССВ','СВ','ВСВ','В','ВЮВ','ЮВ','ЮЮВ','Ю','ЮЮЗ','ЮЗ','ЗЮЗ','З','ЗСЗ','СЗ','ССЗ')
        self.cardinal_text.set(directions[sector])
        notice = ''
        if self.beam_notice and time.monotonic() < self.beam_notice[1]:
            notice = self.t('n1mm_inside', angle=self.beam_notice[0])
        if not isinstance(state,Status):
            self.motion_text.set(notice or self.t('unknown_motion'))
            self.motion_label.configure(fg=GREEN if notice else MUTED)
            self.target_text.set(self.t('target_label'))
            self.detail_text.set(self.t('gs_position',angle=state.position))
            return
        arrows=''
        if state.direction:
            count=next((i for i,p in enumerate(PWM_LEVELS,1) if state.pwm<=p),6)
            arrows=('‹' if state.direction<0 else '›')*count
        self.motion_text.set(notice or self.t(f'mode_{state.mode}')+('  '+arrows if arrows else ''))
        self.motion_label.configure(fg=RED if state.mode==4 or state.pwm>=220 else GREEN)
        self.target_text.set(self.t('active_target',target=state.target%360,remaining=abs(state.target-state.position))
                             if state.target is not None else self.t('target_label'))
        limit=self.t('left_limit' if state.limit==1 else 'right_limit' if state.limit==-1 else 'course_available')
        detail=self.t(f'reason_{state.reason}' if state.mode in (0,4) else f'mode_{state.mode}')
        self.detail_text.set(self.t('detail',detail=detail,limit=limit,pwm=state.pwm))

    def apply_status(self,state):
        self.last_state=state;self.last_rx=time.monotonic()
        self.map_panel.set_heading(state.azimuth);self._refresh_ready()
        if isinstance(state,Status):
            if self.jog and (state.mode in (1, 4, 5) or state.mode == 0 and state.reason in (2, 3, 8)):
                self.set_jog(0)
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
                if kind=='status':self.apply_status(payload)
                elif kind=='speed':self.apply_speed(payload)
                elif kind=='identified':self.log_message('identified',version=payload);self.last_ping=0.0
                elif kind=='reply' and payload.startswith('ERR,'):
                    code=payload.split(',',1)[1]
                    if self.jog and code in ('LOCAL','FAULT','CONFIG'):self.set_jog(0)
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
        self.poll_n1mm()
        self.root.after(50,self.tick)

    def close(self):
        self.closing=True;self.release_jog()
        if self.save_timer is not None:self.root.after_cancel(self.save_timer)
        self.save_settings();self.map_panel.close()
        if self.n1mm is not None:
            self.n1mm.close()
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
