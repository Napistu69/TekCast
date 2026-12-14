"""One window per user: a second launch hands its files to the running TekCast and exits.

Uses Qt's local sockets (QLocalServer / QLocalSocket). On Windows these are named pipes, on Linux and macOS
Unix-domain sockets in the temp folder: local inter-process messages, never a network connection.
The server name is per user, and different for the installed copy and each portable copy."""
from __future__ import annotations

import getpass
import hashlib
import json
import os
import sys

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from ..core import paths

CONNECT_MS = 1500
REPLY_MS = 4000
MAX_MESSAGE = 4 * 1024 * 1024


def _user() -> str:
    try:
        name = getpass.getuser()
    except Exception:  # noqa: BLE001  (no login name in the environment)
        name = str(os.getuid()) if hasattr(os, "getuid") else "user"
    return hashlib.sha1(name.encode("utf-8", "replace")).hexdigest()[:10]


def server_name() -> str:
    """TekCast-<user>-installed, or TekCast-<user>-portable-<folder hash>. Tests get their own name per data folder."""
    parts = ["TekCast", _user()]
    if paths.is_portable():
        folder = os.path.normcase(str(paths.program_dir().resolve()))
        parts += ["portable", hashlib.sha1(folder.encode("utf-8", "replace")).hexdigest()[:10]]
    else:
        parts.append("installed")
    override = os.environ.get("TEKCAST_DATA_DIR")
    if override:
        parts.append(hashlib.sha1(os.path.abspath(override).encode("utf-8", "replace")).hexdigest()[:10])
    return "-".join(parts)


def _read_line(sock: QLocalSocket, timeout_ms: int) -> bytes | None:
    waited = 0
    while b"\n" not in bytes(sock.peek(MAX_MESSAGE)):
        if sock.bytesAvailable() > MAX_MESSAGE:
            return None
        step = 100
        if sock.waitForReadyRead(step):
            continue
        if sock.state() == QLocalSocket.LocalSocketState.UnconnectedState:
            data = bytes(sock.readAll())
            return data if data else None
        waited += step
        if waited >= timeout_ms:
            return None
    return bytes(sock.readAll()).split(b"\n", 1)[0]


def send_to_running(name: str, targets: list[str]) -> bool:
    """Hand targets (absolute file or folder paths, may be empty) to a running instance. True if it accepted them."""
    sock = QLocalSocket()
    sock.connectToServer(name)
    if not sock.waitForConnected(CONNECT_MS):
        return False
    hello = _read_line(sock, REPLY_MS)          # the running instance says who it is (its process id)
    if hello is None:
        return False
    try:
        pid = int(json.loads(hello.decode("utf-8")).get("pid", 0))
    except (ValueError, AttributeError):
        return False
    _allow_foreground(pid)
    payload = json.dumps({"paths": [os.path.abspath(t) for t in targets]}).encode("utf-8") + b"\n"
    sock.write(payload)
    sock.waitForBytesWritten(REPLY_MS)
    reply = _read_line(sock, REPLY_MS)
    sock.disconnectFromServer()
    return reply is not None and reply.strip() == b"ok"


def _allow_foreground(pid: int) -> None:
    """Windows only lets the foreground process pass on the right to come to the front. We are that process."""
    if sys.platform != "win32" or pid <= 0:
        return
    try:
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(pid)
    except Exception:  # noqa: BLE001
        pass


def bring_to_front(win) -> None:
    if win.isMinimized():
        win.showNormal()
    win.raise_()
    win.activateWindow()
    if sys.platform == "win32":
        try:
            import ctypes
            hwnd = int(win.winId())
            user32 = ctypes.windll.user32
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)          # SW_RESTORE
            user32.SetForegroundWindow(hwnd)
        except Exception:  # noqa: BLE001
            pass


class InstanceServer(QObject):
    """Listens for later launches and tells the window what they asked to open."""
    received = Signal(list)

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self.name = name
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self._new_connection)
        self._buffers: dict[QLocalSocket, bytes] = {}
        self.listening = False

    def listen(self) -> bool:
        if self.server.listen(self.name):
            self.listening = True
            return True
        # Could be a leftover from a crash (Unix socket file), or another instance that is alive.
        if self.probe_alive():
            return False
        QLocalServer.removeServer(self.name)
        self.listening = self.server.listen(self.name)
        return self.listening

    def probe_alive(self) -> bool:
        sock = QLocalSocket()
        sock.connectToServer(self.name)
        ok = sock.waitForConnected(CONNECT_MS)
        if ok:
            sock.disconnectFromServer()
        return ok

    def close(self) -> None:
        if self.listening:
            self.server.close()
            QLocalServer.removeServer(self.name)
            self.listening = False

    def _new_connection(self) -> None:
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            self._buffers[sock] = b""
            sock.readyRead.connect(lambda s=sock: self._read(s))
            sock.disconnected.connect(lambda s=sock: self._buffers.pop(s, None))
            sock.write(json.dumps({"pid": os.getpid()}).encode("utf-8") + b"\n")
            sock.flush()
            if sock.bytesAvailable():
                self._read(sock)

    def _read(self, sock: QLocalSocket) -> None:
        if sock not in self._buffers:
            return
        self._buffers[sock] += bytes(sock.readAll())
        buf = self._buffers[sock]
        if b"\n" not in buf:
            if len(buf) > MAX_MESSAGE:
                sock.disconnectFromServer()
            return
        line = buf.split(b"\n", 1)[0]
        try:
            msg = json.loads(line.decode("utf-8"))
            targets = [p for p in msg.get("paths", []) if isinstance(p, str)]
        except (ValueError, AttributeError):
            sock.disconnectFromServer()
            return
        self.received.emit(targets)
        sock.write(b"ok\n")
        sock.flush()
        sock.disconnectFromServer()
