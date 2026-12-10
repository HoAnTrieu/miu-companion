"""Single-owner serial worker for the Companion control panel.

Tk never touches the serial object. Commands and events cross thread-safe
queues, keeping reads, writes, and close operations in this worker alone.
"""

import queue
import threading
import time

from serial_protocol import SETTING_KEYS, parse_settings_line, parse_wifi_status, wifi_trial_command


class SerialController:
    def __init__(
        self,
        serial_factory=None,
        settings_timeout=1.2,
        settings_retries=3,
        read_interval=0.1,
    ):
        self.events = queue.Queue()
        self._commands = queue.Queue()
        self._serial_factory = serial_factory
        self._settings_timeout = settings_timeout
        self._settings_retries = settings_retries
        self._read_interval = read_interval
        self._serial = None
        self._settings = None
        self._running = True
        self._generation = 0
        self._generation_lock = threading.Lock()
        self._thread = threading.Thread(
            target=self._run, name="companion-serial", daemon=True
        )
        self._thread.start()

    def connect(self, port):
        token = self._next_generation()
        self._commands.put(("connect", port, token))

    def disconnect(self):
        token = self._next_generation()
        self._commands.put(("disconnect", token))

    def refresh_settings(self):
        self._commands.put(("refresh", self._current_generation()))

    def set_feature(self, key, enabled):
        if key in SETTING_KEYS and type(enabled) is bool:
            self._commands.put(("set", key, enabled, self._current_generation()))

    def send_raw(self, command):
        self._commands.put(("raw", command, self._current_generation()))

    def try_wifi(self, ssid, password, broker):
        self.send_raw(wifi_trial_command(ssid, password, broker))

    def close(self):
        """Ask the worker to close its port and stop; safe to call repeatedly."""
        if self._running:
            token = self._next_generation()
            self._commands.put(("stop", token))

    def _next_generation(self):
        with self._generation_lock:
            self._generation += 1
            return self._generation

    def _current_generation(self):
        with self._generation_lock:
            return self._generation

    def _is_current(self, token):
        return token == self._current_generation()

    def _emit(self, kind, **data):
        self.events.put({"type": kind, **data})

    def _open(self, port, token):
        if not self._is_current(token):
            return
        self._emit("state", state="connecting", message=f"Đang mở {port}…")
        self._close_port()
        try:
            if self._serial_factory is None:
                import serial

                factory = serial.Serial
            else:
                factory = self._serial_factory
            self._serial = factory(
                port=port,
                baudrate=115200,
                timeout=self._read_interval,
                write_timeout=1,
            )
            if not self._is_current(token):
                self._close_port()
                return
            self._settings = None
            self._emit("state", state="connecting", message="Đang chờ cấu hình từ ESP32…")
            self._query_settings(token)
        except Exception as exc:
            self._emit("error", message=f"Không mở được cổng {port}: {exc}")
            self._close_port()
            self._emit("state", state="disconnected", message="Chưa kết nối")

    def _close_port(self):
        port, self._serial = self._serial, None
        self._settings = None
        if port is not None:
            try:
                port.close()
            except Exception:
                pass

    def _write(self, command):
        if self._serial is None:
            return False
        private = command.lower().startswith("wifi try ")
        try:
            self._serial.write((command.rstrip("\r\n") + "\n").encode("utf-8"))
            self._emit("tx", line="wifi try [ẩn thông tin Wi-Fi]" if private else command.rstrip("\r\n"))
            return True
        except Exception as exc:
            self._port_failed("Không gửi được cấu hình Wi-Fi." if private else f"Lỗi gửi lệnh: {exc}")
            return False

    def _read_line(self):
        if self._serial is None:
            return None
        try:
            line = self._serial.readline()
        except Exception as exc:
            self._port_failed(f"Lỗi đọc cổng nối tiếp: {exc}")
            return None
        if not line:
            return None
        if isinstance(line, bytes):
            try:
                line = line.decode("utf-8", errors="replace")
            except Exception:
                line = repr(line)
        line = str(line).rstrip("\r\n")
        wifi = parse_wifi_status(line)
        if wifi is not None:
            self._emit("wifi", state=wifi[0], ip=wifi[1], broker=wifi[2])
        if line and not line.startswith("ERR"):
            self._emit("rx", line=line)
        return line or None

    def _accept_settings(self, line, token=None):
        if token is not None and not self._is_current(token):
            return False
        snapshot = parse_settings_line(line)
        if snapshot is None:
            return False
        self._settings = snapshot
        self._emit("settings", values=dict(snapshot))
        self._emit("state", state="connected", message="Đã đồng bộ cấu hình ESP32")
        return True

    def _discard_pending_input(self):
        """Drop buffered lines from before a new request, when supported."""
        if self._serial is None:
            return False
        reset = getattr(self._serial, "reset_input_buffer", None)
        if reset is None:
            return True
        try:
            reset()
            return True
        except Exception as exc:
            self._port_failed(f"Không thể làm sạch bộ đệm Serial: {exc}")
            return False

    def _mark_stale(self, message, error=None):
        self._settings = None
        if error:
            self._emit("error", message=error)
        self._emit("state", state="stale", message=message)

    def _query_settings(self, token=None, retries=None, flush_input=False):
        if self._serial is None:
            return
        if token is None:
            token = self._current_generation()
        retries = self._settings_retries if retries is None else retries
        self._settings = None
        for attempt in range(1, retries + 1):
            if (
                self._serial is None
                or not self._is_current(token)
                or (flush_input and not self._discard_pending_input())
                or not self._write("settings get")
            ):
                return
            rejected = False
            deadline = time.monotonic() + self._settings_timeout
            while (
                self._serial is not None
                and self._is_current(token)
                and time.monotonic() < deadline
            ):
                line = self._read_line()
                if line is None:
                    continue
                if line.startswith("ERR"):
                    self._emit("error", message=line)
                    rejected = True
                    break
                if self._accept_settings(line, token):
                    return
            if rejected:
                break
        if self._serial is not None and self._is_current(token):
            self._mark_stale(
                "Chưa nhận được cấu hình. Hãy thử đọc lại hoặc kết nối lại."
            )

    def _set_feature(self, key, enabled, token):
        if not self._is_current(token):
            return
        if self._serial is None or self._settings is None:
            self._emit("error", message="Chưa có cấu hình mới nhất; chưa gửi thay đổi.")
            return
        state = "on" if enabled else "off"
        # A buffered snapshot from an earlier operation is not this command's ACK.
        if not self._discard_pending_input():
            return
        self._settings = None  # Require the device's returned snapshot as the ACK.
        if not self._write(f"settings set {key} {state}"):
            return
        deadline = time.monotonic() + self._settings_timeout
        while (
            self._serial is not None
            and self._is_current(token)
            and time.monotonic() < deadline
        ):
            line = self._read_line()
            if line is None:
                continue
            if line.startswith("ERR"):
                self._mark_stale(
                    "ESP32 từ chối thay đổi. Đọc lại cấu hình trước khi thao tác tiếp.",
                    error=line,
                )
                return
            snapshot = parse_settings_line(line)
            if snapshot is None:
                continue
            if snapshot[key] == enabled:
                self._accept_settings(line, token)
                return

            # Do not publish a mismatched snapshot as the command ACK. Mark the
            # UI stale first, then issue one fresh GET to learn actual device state.
            self._mark_stale(
                f"ESP32 chưa xác nhận {key} ở trạng thái yêu cầu; đang đọc lại.",
                error=f"Phản hồi cấu hình không khớp yêu cầu cho {key}.",
            )
            self._query_settings(token, retries=1, flush_input=True)
            return
        if self._serial is not None and self._is_current(token):
            self._mark_stale(
                message="Chưa xác nhận thay đổi. Đọc lại cấu hình trước khi thao tác tiếp.",
            )

    def _handle_line(self, line):
        if line.startswith("ERR"):
            self._emit("error", message=line)
        if self._accept_settings(line):
            return

    def _port_failed(self, message):
        self._emit("error", message=message)
        self._close_port()
        self._emit("state", state="disconnected", message="Đã ngắt kết nối")

    def _run(self):
        while self._running:
            try:
                command = self._commands.get(timeout=self._read_interval)
            except queue.Empty:
                command = None

            if command is not None:
                action = command[0]
                if action == "stop":
                    self._running = False
                    self._close_port()
                    self._emit("state", state="disconnected", message="Đã ngắt kết nối")
                    break
                if action == "connect":
                    self._open(command[1], command[2])
                    continue
                if action == "disconnect":
                    self._close_port()
                    self._emit("state", state="disconnected", message="Đã ngắt kết nối")
                    continue
                if action == "refresh":
                    self._query_settings(command[1])
                    continue
                if action == "set":
                    self._set_feature(command[1], command[2], command[3])
                    continue
                if action == "raw":
                    text = command[1].lstrip()
                    if not text.lower().startswith("wifi try "):
                        text = text.rstrip()
                    if not self._is_current(command[2]):
                        continue
                    if text and self._serial is not None and self._settings is not None:
                        self._write(text)
                    elif text:
                        self._emit(
                            "error",
                            message="Cần kết nối và đọc được cấu hình mới nhất trước khi gửi lệnh.",
                        )
                    continue

            if self._serial is not None:
                line = self._read_line()
                if line is not None:
                    self._handle_line(line)
