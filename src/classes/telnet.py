import socket
from PySide6.QtCore import QThread, Signal
from src.classes.mxp import MxpParser

OPT_MXP = 91
IAC = 255
DONT = 254
DO = 253
WONT = 252
WILL = 251
SB = 250
GA = 249
SE = 240
EOR = 239
OPT_ECHO = 1


class TelnetParser:
    def __init__(self, send_raw, on_echo_change):
        self.send_raw = send_raw
        self.on_echo_change = on_echo_change
        self.state = "DATA"
        self.cmd = 0

    def feed(self, data: bytes) -> bytes:
        out = bytearray()
        for b in data:
            if self.state == "DATA":
                if b == IAC:
                    self.state = "IAC"
                else:
                    out.append(b)
            elif self.state == "IAC":
                if b == IAC:
                    out.append(IAC)
                    self.state = "DATA"
                elif b in (GA, EOR):
                    out.append(10)
                    self.state = "DATA"
                elif b in (WILL, WONT, DO, DONT):
                    self.cmd = b
                    self.state = "NEG"
                elif b == SB:
                    self.state = "SB"
                else:
                    self.state = "DATA"
            elif self.state == "NEG":
                self._handle_negotiation(self.cmd, b)
                self.state = "DATA"
            elif self.state == "SB":
                if b == IAC:
                    self.state = "SB_IAC"
            elif self.state == "SB_IAC":
                if b == SE:
                    self.state = "DATA"
                elif b != IAC:
                    self.state = "SB"
        return bytes(out)

    def _handle_negotiation(self, cmd: int, opt: int):
        if opt == OPT_ECHO and cmd == WILL:
            self.on_echo_change(False)
            self.send_raw(bytes([IAC, DO, OPT_ECHO]))
        elif opt == OPT_ECHO and cmd == WONT:
            self.on_echo_change(True)
            self.send_raw(bytes([IAC, DONT, OPT_ECHO]))
        elif cmd == WILL:
            self.send_raw(bytes([IAC, DONT, opt]))
        elif cmd == DO:
            self.send_raw(bytes([IAC, WONT, opt]))
        elif opt == OPT_MXP and cmd == WILL:
            self.send_raw(bytes([IAC, DO, OPT_MXP]))
        elif opt == OPT_MXP and cmd == DO:
            self.send_raw(bytes([IAC, WILL, OPT_MXP]))
            self.send_raw(bytes([IAC, SB, OPT_MXP, IAC, SE]))
class MudThread(QThread):
    newMessage = Signal(str)
    newRichMessage = Signal(str, list)
    echoChanged = Signal(bool)
    roomUpdated = Signal(str, list)
    disconnected = Signal()

    def __init__(self, host: str, port: int):
        super().__init__()
        self.host = host
        self.port = port
        self.sock = None
        self._running = True

    def sendRaw(self, raw: bytes):
        if not self.sock:
            return
        try:
            self.sock.sendall(raw)
        except OSError:
            pass

    def sendMessage(self, message: str):
        if not self.sock:
            return
        try:
            self.sock.sendall((message + "\r\n").encode("utf-8"))
        except OSError as exc:
            self.newMessage.emit(f"\n[Send error: {exc}]\n")

    def stop(self):
        self._running = False
        if self.sock:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.sock.close()
        self.wait(2000)

    def run(self):
        self.newMessage.emit(f"Connecting to {self.host}:{self.port}...\n")
        parser = TelnetParser(self.sendRaw, self.echoChanged.emit)
        mxp = MxpParser(self.sendRaw)
        pending_room: str | None = None
        try:
            with socket.create_connection((self.host, self.port), timeout=10) as sock:
                self.sock = sock
                sock.settimeout(0.04)
                self.newMessage.emit("[Connected]\n")
                while self._running:
                    try:
                        data = sock.recv(4096)
                    except socket.timeout:
                        if pending_room is not None:
                            self.roomUpdated.emit(pending_room, list(mxp.room_exits))
                            pending_room = None
                        continue
                    if not data:
                        self.newMessage.emit("\n[Connection closed by server]\n")
                        break
                    has_prompt_end = (
                        bytes([IAC, GA]) in data or bytes([IAC, EOR]) in data
                    )
                    cleaned = parser.feed(data)
                    if cleaned:
                        text = cleaned.decode("latin-1").replace("\r\n", "\n")
                        plain, events, links = mxp.feed_with_links(text)
                        saw_exits_in_chunk = False
                        for ev in events:
                            if ev.kind == "room_short":
                                if pending_room is not None:
                                    self.roomUpdated.emit(
                                        pending_room, list(mxp.room_exits)
                                    )
                                pending_room = ev.attrs["text"]
                                saw_exits_in_chunk = False
                            elif ev.kind == "room_exits":
                                saw_exits_in_chunk = True
                        if pending_room is not None and (
                            has_prompt_end or saw_exits_in_chunk
                        ):
                            self.roomUpdated.emit(pending_room, list(mxp.room_exits))
                            pending_room = None
                        if plain:
                            self.newMessage.emit(plain)
                            self.newRichMessage.emit(plain, links)

        except OSError as exc:
            if self._running:
                self.newMessage.emit(f"\n[Connection error: {exc}]\n")
        finally:
            self.sock = None
            self.disconnected.emit()
