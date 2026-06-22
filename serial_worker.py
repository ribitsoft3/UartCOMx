import time
import serial
import serial.tools.list_ports
from PySide6.QtCore import QThread, Signal

PORT_COLORS = [
    "#60a5fa",
    "#4ade80",
    "#facc15",
    "#c084fc",
    "#9ca3af",
    "#f472b6",
    "#34d399",
    "#fb923c",
    "#38bdf8",
    "#a3e635",
]

_port_color_map = {}
_port_color_idx = 0


def get_port_color(port_name: str) -> str:
    global _port_color_idx
    if port_name not in _port_color_map:
        _port_color_map[port_name] = PORT_COLORS[_port_color_idx % len(PORT_COLORS)]
        _port_color_idx += 1
    return _port_color_map[port_name]


def list_serial_ports():
    ports = serial.tools.list_ports.comports()
    return sorted(ports, key=lambda p: p.device)


class SerialWorker(QThread):
    data_received = Signal(str, str, bytes)
    error_occurred = Signal(str, str)
    connection_changed = Signal(str, bool)

    def __init__(
        self,
        port_name: str,
        baudrate: int = 115200,
        bytesize: int = 8,
        parity: str = "N",
        stopbits: float = 1,
        parent=None,
    ):
        super().__init__(parent)
        self.port_name = port_name
        self.baudrate = baudrate
        self.bytesize = bytesize
        self.parity = parity
        self.stopbits = stopbits
        self._running = False
        self._serial = None

    def run(self):
        self._running = True
        try:
            self._serial = serial.Serial(
                port=self.port_name,
                baudrate=self.baudrate,
                bytesize=self.bytesize,
                parity=self.parity,
                stopbits=self.stopbits,
                timeout=0.1,
            )
            self.connection_changed.emit(self.port_name, True)
        except Exception as e:
            self.error_occurred.emit(self.port_name, str(e))
            self._running = False
            return

        while self._running:
            try:
                if self._serial.in_waiting > 0:
                    data = self._serial.read(self._serial.in_waiting)
                    if data:
                        ts = time.strftime("%H:%M:%S", time.localtime())
                        ms = int(time.time() * 1000) % 1000
                        self.data_received.emit(self.port_name, f"{ts}.{ms:03d}", data)
                self.msleep(10)
            except serial.SerialException as e:
                if self._running:
                    self.error_occurred.emit(self.port_name, str(e))
                break
            except Exception as e:
                if self._running:
                    self.error_occurred.emit(self.port_name, str(e))
                break

        self._close_port()

    def _close_port(self):
        if self._serial and self._serial.is_open:
            try:
                self._serial.close()
            except Exception:
                pass
        self._serial = None
        self.connection_changed.emit(self.port_name, False)

    def stop(self):
        self._running = False
        self.wait(3000)

    def send_data(self, data: bytes):
        if self._serial and self._serial.is_open:
            try:
                self._serial.write(data)
            except Exception as e:
                self.error_occurred.emit(self.port_name, str(e))
