"""Servidor de azimute Hamlib rotctld, consultado pelo loop de eventos Tk."""
from dataclasses import dataclass, field
import math
import select
import socket
import string

ROTCTLD_PORT = 4533
INVALID, UNIMPLEMENTED, NOT_READY, REJECTED = -1, -4, -11, -9
COMMANDS = {'P': 'set_pos', 'p': 'get_pos', 'S': 'stop', 'K': 'park',
            '1': 'dump_caps', 'q': 'quit'}
ARG_COUNTS = {'set_pos': 2, 'get_pos': 0, 'stop': 0, 'park': 0, 'dump_caps': 0, 'quit': 0}


def parse_command(line):
    text = line.decode('ascii').strip()
    separator = ''
    if text[:1] and text[0] in string.punctuation and text[0] not in r'\_?#':
        separator = '\n' if text[0] == '+' else text[0]
        text = text[1:]
    verb, *args = text.split()
    name = verb[1:] if verb.startswith('\\') else COMMANDS.get(verb)
    if name not in ARG_COUNTS:
        return 'unknown', (), separator, UNIMPLEMENTED
    if len(args) != ARG_COUNTS[name]:
        return name, tuple(args), separator, INVALID
    if name == 'set_pos':
        try:
            azimuth, elevation = map(float, args)
        except ValueError:
            return name, tuple(args), separator, INVALID
        if not (math.isfinite(azimuth) and -180 <= azimuth <= 540
                and math.isfinite(elevation) and -90 <= elevation <= 180):
            return name, tuple(args), separator, INVALID
    return name, tuple(args), separator, 0


def format_response(name, args, separator, code, values):
    result = f'RPRT {code}\n'
    if separator:
        header = f'{name}:' + (' ' + ' '.join(args) if args else '')
        fields = (f'{key}: {value}' for key, value in values)
        return separator.join((header, *fields, result)).encode('ascii')
    if code or not values:
        return result.encode('ascii')
    if name == 'get_pos':
        return ''.join(f'{value}\n' for _, value in values).encode('ascii')
    return ''.join(f'{key}: {value}\n' for key, value in values).encode('ascii')


@dataclass(eq=False)
class Client:
    socket: socket.socket
    peer: tuple[str, int]
    incoming: bytearray = field(default_factory=bytearray)
    outgoing: bytearray = field(default_factory=bytearray)
    closing: bool = False


class RotctldServer:
    def __init__(self, host, port):
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.clients = {}
        try:
            if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.listener.bind((host, port))
            self.listener.listen(4)
            self.listener.setblocking(False)
        except OSError:
            self.listener.close()
            raise

    def drop(self, client, on_close):
        self.clients.pop(client.socket, None)
        client.socket.close()
        on_close(client)

    def close(self, on_close):
        self.listener.close()
        for client in tuple(self.clients.values()):
            self.drop(client, on_close)

    def poll(self, handle, on_close):
        sockets = tuple(self.clients)
        readable, _, _ = select.select((self.listener, *sockets), (), (), 0)
        if self.listener in readable:
            connection, peer = self.listener.accept()
            if len(sockets) == 4:
                connection.close()
            else:
                connection.setblocking(False)
                self.clients[connection] = Client(connection, peer)
        for client in tuple(self.clients.values()):
            try:
                if client.socket in readable and not client.closing:
                    data = client.socket.recv(1024)
                    if not data:
                        self.drop(client, on_close)
                        continue
                    client.incoming.extend(data)
                if not client.closing:
                    self.process(client, handle, on_close)
                if client.socket in self.clients:
                    if client.outgoing:
                        sent = client.socket.send(client.outgoing)
                        del client.outgoing[:sent]
                    if client.closing and not client.outgoing:
                        self.drop(client, on_close)
            except BlockingIOError:
                continue
            except OSError:
                self.drop(client, on_close)

    def process(self, client, handle, on_close):
        for _ in range(16):
            end = client.incoming.find(b'\n')
            if end < 0:
                break
            line = bytes(client.incoming[:end])
            del client.incoming[:end + 1]
            if not line.strip():
                continue
            try:
                if len(line) > 128:
                    raise ValueError
                name, args, separator, code = parse_command(line)
            except ValueError:
                client.outgoing.extend(b'RPRT -1\n')
                continue
            if not code and name == 'quit':
                client.closing = True
                return
            code, values = (code, ()) if code else handle(client, name, args)
            client.outgoing.extend(format_response(name, args, separator, code, values))
        if (len(client.incoming) > 4096 or len(client.outgoing) > 4096
                or (len(client.incoming) > 128 and b'\n' not in client.incoming)):
            self.drop(client, on_close)
