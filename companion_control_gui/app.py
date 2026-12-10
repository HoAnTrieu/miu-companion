"""Windows desktop control panel for ESP32 Companion."""

import tkinter as tk
from tkinter import ttk

from serial_controller import SerialController
from serial_protocol import parse_servo_status, servo_move_command


BG = "#e7ebe5"
SURFACE = "#fbfcf8"
INK = "#18352f"
MUTED = "#60736d"
LINE = "#c9d4cc"
GREEN = "#176253"
GREEN_LIGHT = "#dcece3"
AMBER = "#d89b3c"
AMBER_LIGHT = "#f4e8cf"
RED = "#a3463d"
MONO = "Cascadia Mono"
SANS = "Segoe UI"

FEATURES = (
    ("dht", "DHT11", "Nhiệt độ · độ ẩm"),
    ("mic", "Mic INMP441", "Âm thanh đầu vào"),
    ("ir_rx", "Nhận IR", "Mắt thu hồng ngoại"),
    ("oled", "OLED", "Màn hình trạng thái"),
    ("ir_tx", "Phát IR", "Đèn phát hồng ngoại"),
)


class CompanionApp:
    def __init__(self, root, controller=None):
        self.root = root
        self.controller = controller or SerialController()
        self.port_state = "disconnected"
        self.settings = None
        self.pending = False
        self.wifi_stage = None
        self._closed = False
        self.feature_buttons = {}
        self._configure_root()
        self._build()
        self._refresh_ports()
        self._set_state("disconnected", "Chưa kết nối")
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(70, self._drain_events)

    def _configure_root(self):
        self.root.title("Companion · Bảng điều khiển")
        self.root.geometry("1020x790")
        self.root.minsize(820, 740)
        self.root.configure(bg=BG)
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Port.TCombobox",
            font=(SANS, 10),
            fieldbackground=SURFACE,
            background=SURFACE,
            foreground=INK,
            padding=(8, 7),
            arrowsize=14,
        )
        style.map(
            "Port.TCombobox",
            fieldbackground=[("readonly", SURFACE)],
            foreground=[("readonly", INK)],
        )

    def _frame(self, parent, **kwargs):
        return tk.Frame(parent, bg=kwargs.pop("bg", SURFACE), **kwargs)

    def _label(self, parent, text, **kwargs):
        defaults = {
            "bg": SURFACE,
            "fg": INK,
            "font": (SANS, 10),
            "anchor": "w",
        }
        defaults.update(kwargs)
        return tk.Label(parent, text=text, **defaults)

    def _button(self, parent, text, command, style="secondary", **kwargs):
        palettes = {
            "primary": (GREEN, "#ffffff", "#104b40"),
            "secondary": (SURFACE, INK, "#e5eee8"),
            "quiet": (BG, INK, "#dce3dd"),
            "amber": (AMBER_LIGHT, "#503a19", "#ebd9b6"),
        }
        bg, fg, active = palettes[style]
        options = {
            "text": text,
            "command": command,
            "bg": bg,
            "fg": fg,
            "activebackground": active,
            "activeforeground": fg,
            "disabledforeground": "#8b9992",
            "font": (SANS, 10, "bold"),
            "relief": "flat",
            "borderwidth": 0,
            "padx": 13,
            "pady": 9,
            "cursor": "hand2",
            "highlightthickness": 2,
            "highlightbackground": bg,
            "highlightcolor": AMBER,
            "takefocus": True,
        }
        options.update(kwargs)
        return tk.Button(parent, **options)

    def _build(self):
        self.root.grid_columnconfigure(0, weight=1)
        self.root.grid_rowconfigure(2, weight=1)

        # A dark instrument header is the single high-contrast anchor.
        header = tk.Frame(self.root, bg=INK, height=94)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_propagate(False)
        header.grid_columnconfigure(1, weight=1)
        marker = tk.Canvas(header, width=38, height=38, bg=INK, highlightthickness=0)
        marker.grid(row=0, column=0, padx=(24, 13), pady=22)
        marker.create_oval(5, 5, 33, 33, fill=GREEN, outline="#73b59e", width=2)
        marker.create_oval(14, 14, 24, 24, fill=AMBER, outline="")
        title_block = tk.Frame(header, bg=INK)
        title_block.grid(row=0, column=1, sticky="w")
        tk.Label(
            title_block, text="Companion", bg=INK, fg="#f7faf6",
            font=(SANS, 21, "bold"), anchor="w"
        ).pack(anchor="w")
        tk.Label(
            title_block, text="Bảng điều khiển thiết bị", bg=INK, fg="#b9cbc2",
            font=(SANS, 10), anchor="w"
        ).pack(anchor="w", pady=(1, 0))
        tk.Label(
            header, text="UART  ·  115200", bg=INK, fg="#d0ded7",
            font=(MONO, 9), anchor="e"
        ).grid(row=0, column=2, padx=24, sticky="e")

        connection = tk.Frame(self.root, bg=SURFACE, highlightthickness=1,
                              highlightbackground=LINE)
        connection.grid(row=1, column=0, padx=20, pady=(16, 13), sticky="ew")
        connection.grid_columnconfigure(1, weight=1)
        self._label(connection, "Cổng thiết bị", font=(SANS, 10, "bold")).grid(
            row=0, column=0, padx=(16, 10), pady=12
        )
        self.port_var = tk.StringVar()
        self.port_select = ttk.Combobox(
            connection, textvariable=self.port_var, state="readonly",
            style="Port.TCombobox", width=19,
        )
        self.port_select.grid(row=0, column=1, sticky="w", pady=9)
        self._button(connection, "Quét cổng", self._refresh_ports, "quiet").grid(
            row=0, column=2, padx=(8, 6), pady=8
        )
        self.connect_button = self._button(
            connection, "Kết nối", self._connect, "primary"
        )
        self.connect_button.grid(row=0, column=3, padx=(4, 8), pady=8)
        self.disconnect_button = self._button(
            connection, "Ngắt", self.controller.disconnect, "secondary"
        )
        self.disconnect_button.grid(row=0, column=4, padx=(4, 8), pady=8)
        self.refresh_button = self._button(
            connection, "Đọc cấu hình", self.controller.refresh_settings, "secondary"
        )
        self.refresh_button.grid(row=0, column=5, padx=(4, 14), pady=8)
        self.status_dot = tk.Canvas(connection, width=12, height=12,
                                    bg=SURFACE, highlightthickness=0)
        self.status_dot.grid(row=0, column=6, padx=(0, 7))
        self.status_dot_id = self.status_dot.create_oval(
            2, 2, 10, 10, fill="#89958f", outline=""
        )
        self.status_var = tk.StringVar(value="Chưa kết nối")
        self._label(connection, "", textvariable=self.status_var, fg=MUTED,
                    font=(SANS, 9), width=27).grid(row=0, column=7, padx=(0, 15))

        body = tk.Frame(self.root, bg=BG)
        body.grid(row=2, column=0, padx=20, pady=(0, 12), sticky="nsew")
        body.grid_columnconfigure(0, weight=13, minsize=420)
        body.grid_columnconfigure(1, weight=9, minsize=260)
        body.grid_rowconfigure(0, weight=1)

        self._build_features(body)
        tools = ttk.Notebook(body)
        tools.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        self._build_servos(tools)
        self._build_wifi(tools)
        self._build_manual(tools)
        self._build_console()

    def _build_features(self, parent):
        card = tk.Frame(parent, bg=SURFACE, highlightthickness=1,
                        highlightbackground=LINE)
        card.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        card.grid_columnconfigure(0, weight=1)
        self._label(card, "Tính năng", font=(SANS, 16, "bold")).grid(
            row=0, column=0, sticky="w", padx=20, pady=(18, 2)
        )
        self._label(
            card, "Trạng thái chỉ đổi sau khi ESP32 xác nhận.",
            fg=MUTED, font=(SANS, 9)
        ).grid(row=1, column=0, sticky="w", padx=20, pady=(0, 10))

        self.actual_var = tk.StringVar(value="Chưa có trạng thái được xác nhận")
        actual = tk.Frame(card, bg=GREEN_LIGHT)
        actual.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 9))
        actual.grid_columnconfigure(0, weight=1)
        self._label(
            actual, "TRẠNG THÁI THIẾT BỊ", bg=GREEN_LIGHT, fg=GREEN,
            font=(SANS, 8, "bold")
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(8, 1))
        self._label(
            actual, "", textvariable=self.actual_var, bg=GREEN_LIGHT,
            fg=INK, font=(SANS, 10, "bold")
        ).grid(row=1, column=0, sticky="w", padx=12, pady=(0, 8))

        list_frame = tk.Frame(card, bg=SURFACE)
        list_frame.grid(row=3, column=0, sticky="nsew", padx=18)
        list_frame.grid_columnconfigure(0, weight=1)
        for index, (key, name, description) in enumerate(FEATURES):
            row = tk.Frame(list_frame, bg=SURFACE)
            row.grid(row=index, column=0, sticky="ew")
            row.grid_columnconfigure(1, weight=1)
            rail = tk.Frame(row, bg=LINE, width=3, height=38)
            rail.grid(row=0, column=0, sticky="ns", padx=(0, 12), pady=3)
            self.feature_buttons[key] = (None, None)
            text = tk.Frame(row, bg=SURFACE)
            text.grid(row=0, column=1, sticky="w", pady=5)
            self._label(text, name, font=(SANS, 11, "bold")).pack(anchor="w")
            self._label(text, description, fg=MUTED, font=(SANS, 9)).pack(
                anchor="w", pady=(1, 0)
            )
            value = tk.Button(
                row, text="—", command=lambda setting=key: self._toggle(setting),
                bg="#edf0eb", fg=MUTED, activebackground="#e2e8e2",
                activeforeground=INK, disabledforeground="#8b9992", width=12,
                font=(SANS, 9, "bold"), padx=7, pady=6, relief="flat",
                borderwidth=0, takefocus=True, cursor="arrow",
                highlightthickness=2, highlightbackground="#edf0eb",
                highlightcolor=AMBER,
            )
            value.grid(row=0, column=2, padx=(8, 0), pady=5)
            self.feature_buttons[key] = (value, rail)

        footer = tk.Frame(card, bg=BG)
        footer.grid(row=4, column=0, sticky="ew", padx=18, pady=(11, 16))
        self._label(
            footer,
            "Mỗi thay đổi được lưu trên ESP32; ứng dụng không lưu cấu hình cục bộ.",
            bg=BG, fg=MUTED, font=(SANS, 9), wraplength=500, justify="left"
        ).pack(anchor="w", padx=10, pady=9)

    def _build_servos(self, tabs):
        panel = self._frame(tabs)
        tabs.add(panel, text="Thử servo")
        panel.grid_columnconfigure(0, weight=1)
        self._label(panel, "Thử servo", font=(SANS, 16, "bold")).grid(
            row=0, column=0, sticky="w", padx=18, pady=(12, 2)
        )
        self._label(
            panel, "Cấp 5 V riêng, chung GND. Góc thử: 60–120°.",
            fg=MUTED, font=(SANS, 9), wraplength=270, justify="left",
        ).grid(row=1, column=0, sticky="w", padx=18, pady=(0, 8))
        self.servo_angles = (tk.StringVar(value="90"), tk.StringVar(value="90"))
        self.servo_widgets = []
        for index, label in enumerate(("MG90S · GPIO23", "SG90 · GPIO14"), start=1):
            row = self._frame(panel)
            row.grid(row=index + 1, column=0, sticky="ew", padx=18, pady=(0, 4))
            row.grid_columnconfigure(0, weight=1)
            self._label(row, label).grid(row=0, column=0, sticky="w")
            entry = tk.Entry(row, textvariable=self.servo_angles[index - 1], width=5,
                             justify="center", font=(MONO, 10))
            entry.grid(row=0, column=1, padx=8, ipady=4)
            move = self._button(
                row, f"Gửi servo {index}",
                lambda channel=str(index): self._move_servo(channel), padx=7, pady=4,
            )
            move.grid(row=0, column=2)
            self.servo_widgets.extend((entry, move))
        actions = self._frame(panel)
        actions.grid(row=4, column=0, sticky="ew", padx=18, pady=(4, 6))
        for text, command, style in (
            ("Gửi cả hai", lambda: self._move_servo("both"), "primary"),
            ("Đọc", lambda: self.controller.send_raw("servo status"), "secondary"),
            ("Ngắt PWM", lambda: self.controller.send_raw("servo off"), "amber"),
        ):
            button = self._button(actions, text, command, style, padx=7, pady=5)
            button.pack(side="left", padx=(0, 4))
            self.servo_widgets.append(button)
        self.servo_status_var = tk.StringVar(value="Chưa đọc trạng thái servo.")
        self.servo_status_label = self._label(
            panel, "", textvariable=self.servo_status_var, bg=BG,
            wraplength=275, justify="left", padx=9, pady=7, font=(SANS, 9),
        )
        self.servo_status_label.grid(row=5, column=0, sticky="ew", padx=18, pady=(0, 10))

    def _move_servo(self, target):
        if not self._is_ready():
            return
        angles = [angle.get() for angle in self.servo_angles]
        if target != "both":
            angles = [angles[int(target) - 1]]
        try:
            command = servo_move_command(target, *angles)
        except ValueError as exc:
            self._append_console(f"! {exc}", "error")
            return
        self.controller.send_raw(command)

    def _show_servo_status(self, status):
        servo1, servo2, uptime, reason, brownout, boot = status
        angle1 = "tắt PWM" if servo1 == "off" else f"{servo1}°"
        angle2 = "tắt PWM" if servo2 == "off" else f"{servo2}°"
        reset = "sụt áp (brownout)" if brownout else f"mã {reason}"
        reboot = "ESP32 vừa khởi động lại\n" if boot else ""
        self.servo_status_var.set(
            f"{reboot}Lệnh: MG90S {angle1} · SG90 {angle2}\n"
            f"Uptime: {uptime / 1000:.1f} s · Reset gần nhất: {reset}"
        )
        self.servo_status_label.configure(fg=RED if brownout else INK)

    def _build_wifi(self, tabs):
        panel = self._frame(tabs)
        tabs.add(panel, text="Wi-Fi qua COM")
        panel.grid_columnconfigure(0, weight=1)
        self._label(panel, "Đổi Wi-Fi", font=(SANS, 16, "bold")).grid(
            row=0, column=0, sticky="w", padx=18, pady=(12, 2)
        )
        self._label(
            panel, "Thử mạng mới qua DHCP. Miu giữ tài khoản MQTT hiện tại.",
            fg=MUTED, wraplength=270, justify="left",
        ).grid(row=1, column=0, sticky="w", padx=18, pady=(0, 8))
        self.wifi_fields = [tk.StringVar() for _ in range(3)]
        self.wifi_entries = []
        for row, (label, variable) in enumerate(
            zip(("Tên Wi-Fi", "Mật khẩu Wi-Fi", "IPv4 máy chủ"), self.wifi_fields)
        ):
            self._label(panel, label).grid(row=2 + row * 2, column=0, sticky="w", padx=18)
            entry = ttk.Entry(panel, textvariable=variable, show="*" if row == 1 else "",
                              exportselection=False)
            entry.grid(row=3 + row * 2, column=0, sticky="ew", padx=18, pady=(0, 5))
            self.wifi_entries.append(entry)

        actions = self._frame(panel)
        actions.grid(row=8, column=0, sticky="w", padx=18, pady=(5, 4))
        self.wifi_try = self._button(actions, "Thử", self._try_wifi, "primary", padx=8, pady=4)
        self.wifi_save = self._button(
            actions, "Lưu lâu dài", lambda: self._wifi_action("save"), padx=8, pady=4
        )
        self.wifi_cancel = self._button(
            actions, "Quay lại", lambda: self._wifi_action("cancel"), padx=8, pady=4
        )
        for column, button in enumerate((self.wifi_try, self.wifi_save, self.wifi_cancel)):
            button.grid(row=0, column=column, padx=(0, 5))
        self.wifi_read = self._button(
            panel, "Đọc trạng thái Wi-Fi", lambda: self.controller.send_raw("wifi status"),
            "quiet", padx=8, pady=4,
        )
        self.wifi_read.grid(row=9, column=0, sticky="w", padx=18)
        self.wifi_status = tk.StringVar(value="Chưa đọc trạng thái Wi-Fi từ ESP32.")
        self._label(panel, "", textvariable=self.wifi_status, bg=BG, wraplength=265,
                    justify="left", padx=8, pady=5).grid(
            row=10, column=0, sticky="ew", padx=18, pady=(4, 6)
        )

    def _try_wifi(self):
        if not self._is_ready() or self.wifi_stage != "idle":
            return
        try:
            self.controller.try_wifi(*(field.get() for field in self.wifi_fields))
        except ValueError as exc:
            self.wifi_status.set(str(exc))
            return
        self.wifi_fields[1].set("")
        self.wifi_stage = "trying"
        self.wifi_status.set("Đang chờ Miu xác nhận thử mạng…")
        self._render_wifi()

    def _wifi_action(self, action):
        allowed = ("ready",) if action == "save" else ("trying", "ready")
        if not self._is_ready() or self.wifi_stage not in allowed:
            return
        self.controller.send_raw(f"wifi {action}")
        self.wifi_stage = "waiting"
        self.wifi_status.set("Đang chờ Miu xác nhận…")
        self._render_wifi()

    def _show_wifi_status(self, event):
        state = event["state"]
        messages = {
            "current": "Đang dùng cấu hình đã lưu.",
            "trying": "Đang nối Wi-Fi và MQTT. Sẽ tự quay lại nếu không nối được.",
            "ready": "Đã nối Wi-Fi và MQTT. Bạn có thể thử D4 trước khi lưu.",
            "saved": "Miu đã lưu mạng mới. Cấu hình dùng được sau khi khởi động lại.",
            "restored": "Đã quay lại cấu hình trước khi thử.",
            "timeout": "Hết thời gian thử. Miu đã quay lại cấu hình cũ.",
            "not_ready": "Chưa thể lưu. Đọc lại trạng thái Wi-Fi.",
            "save_failed": "Chưa lưu được vào ESP32. Có thể thử lưu lại hoặc quay về.",
            "voice_busy": "Miu đang ghi âm hoặc gửi bản ghi. Hãy chờ rồi thử lại.",
            "invalid": "ESP32 từ chối cấu hình Wi-Fi không hợp lệ.",
            "trial_active": "Đã có một lượt thử Wi-Fi. Đọc lại trạng thái.",
            "mqtt_missing": "Miu chưa có tài khoản MQTT. Hãy cấu hình lần đầu qua Miu-Setup.",
        }
        if state in ("trying", "ready"):
            self.wifi_stage = state
        elif state == "save_failed":
            self.wifi_stage = "ready"
        elif state in ("current", "saved", "restored", "timeout", "invalid", "mqtt_missing"):
            self.wifi_stage = "idle"
        else:
            self.wifi_stage = None
        if event["broker"] != "0.0.0.0" and not self.wifi_fields[2].get():
            self.wifi_fields[2].set(event["broker"])
        self.wifi_status.set(f"{messages[state]}\nMiu: {event['ip']} · Máy chủ: {event['broker']}")
        self._render_wifi()

    def _render_wifi(self):
        connected = self._is_ready()
        for button, stages in (
            (self.wifi_try, ("idle",)),
            (self.wifi_save, ("ready",)),
            (self.wifi_cancel, ("ready", "trying")),
        ):
            button.configure(state="normal" if connected and self.wifi_stage in stages else "disabled")
        self.wifi_read.configure(state="normal" if connected else "disabled")
        for entry in self.wifi_entries:
            entry.configure(state="normal" if connected and self.wifi_stage == "idle" else "disabled")

    def _build_manual(self, parent):
        card = tk.Frame(parent, bg=SURFACE, highlightthickness=1,
                        highlightbackground=LINE)
        parent.add(card, text="Loa và lệnh Serial")
        card.grid_columnconfigure(0, weight=1)
        self._label(card, "Thử thủ công", font=(SANS, 16, "bold")).grid(
            row=0, column=0, sticky="w", padx=19, pady=(18, 2)
        )
        self._label(
            card, "Không tự chạy khi kết nối.", fg=MUTED, font=(SANS, 9)
        ).grid(row=1, column=0, sticky="w", padx=19, pady=(0, 14))
        self.greeting_button = self._button(
            card, "Thử lời chào  ·  g",
            lambda: self.controller.send_raw("g"), "primary",
        )
        self.greeting_button.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 8))
        self.tone_button = self._button(
            card, "Thử âm báo  ·  t",
            lambda: self.controller.send_raw("t"), "secondary",
        )
        self.tone_button.grid(row=3, column=0, sticky="ew", padx=18, pady=(0, 13))
        note = tk.Frame(card, bg=AMBER_LIGHT)
        note.grid(row=4, column=0, sticky="ew", padx=18)
        self._label(
            note,
            "Lời chào lúc khởi động do firmware phát đúng một lần. "
            "Hai nút trên chỉ chạy khi bạn bấm.",
            bg=AMBER_LIGHT, fg="#59431f", font=(SANS, 9), wraplength=255,
            justify="left"
        ).pack(anchor="w", padx=11, pady=10)

        tk.Frame(card, bg=LINE, height=1).grid(
            row=5, column=0, sticky="ew", padx=18, pady=(15, 13)
        )
        self._label(card, "Lệnh nối tiếp", font=(SANS, 11, "bold")).grid(
            row=6, column=0, sticky="w", padx=19, pady=(0, 5)
        )
        self._label(
            card,
            "Lệnh thủ công có thể phát IR. Kiểm tra lệnh trước khi gửi; "
            "IR replay hoặc bật tự động có thể điều khiển thiết bị bên ngoài.",
            fg=RED, font=(SANS, 9), wraplength=275, justify="left"
        ).grid(row=7, column=0, sticky="w", padx=19, pady=(0, 9))
        command_row = tk.Frame(card, bg=SURFACE)
        command_row.grid(row=8, column=0, sticky="ew", padx=18)
        command_row.grid_columnconfigure(0, weight=1)
        self.command_var = tk.StringVar()
        self.command_entry = tk.Entry(
            command_row, textvariable=self.command_var, font=(MONO, 10),
            bg="#f5f7f3", fg=INK, insertbackground=INK, relief="flat",
            highlightthickness=1, highlightbackground=LINE,
            highlightcolor=AMBER, disabledbackground="#edf0eb",
            disabledforeground=MUTED,
        )
        self.command_entry.grid(row=0, column=0, sticky="ew", ipady=9, padx=(0, 7))
        self.command_entry.bind("<Return>", self._send_command)
        self.send_button = self._button(
            command_row, "Gửi", self._send_command, "amber", padx=11
        )
        self.send_button.grid(row=0, column=1)

    def _build_console(self):
        outer = tk.Frame(self.root, bg=INK)
        outer.grid(row=3, column=0, padx=20, pady=(0, 18), sticky="ew")
        outer.grid_columnconfigure(0, weight=1)
        outer.grid_rowconfigure(1, weight=1)
        top = tk.Frame(outer, bg=INK)
        top.grid(row=0, column=0, sticky="ew", padx=14, pady=(9, 5))
        top.grid_columnconfigure(1, weight=1)
        tk.Label(
            top, text="Serial console", bg=INK, fg="#f2f6f1",
            font=(SANS, 10, "bold")
        ).grid(row=0, column=0, sticky="w")
        tk.Label(
            top, text="CHỈ ĐỌC  /  TX và log thiết bị", bg=INK, fg="#b9cbc2",
            font=(SANS, 8)
        ).grid(row=0, column=1, sticky="e")
        console_frame = tk.Frame(outer, bg=INK)
        console_frame.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 12))
        console_frame.grid_columnconfigure(0, weight=1)
        self.console = tk.Text(
            console_frame, height=7, wrap="word", state="disabled",
            bg="#102923", fg="#d4e4db", insertbackground="#f2c56f",
            font=(MONO, 9), relief="flat", padx=10, pady=8,
            highlightthickness=1, highlightbackground="#35564c",
        )
        self.console.grid(row=0, column=0, sticky="ew")
        scroll = ttk.Scrollbar(console_frame, orient="vertical", command=self.console.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.console.configure(yscrollcommand=scroll.set)
        self.console.tag_configure("error", foreground="#ffad98")
        self.console.tag_configure("tx", foreground="#f2c56f")

    def _refresh_ports(self):
        existing = self.port_var.get().strip()
        ports = []
        try:
            from serial.tools import list_ports

            ports = sorted(port.device for port in list_ports.comports())
        except Exception:
            pass
        self.port_select.configure(values=ports)
        if existing not in ports:
            self.port_var.set("COM6" if "COM6" in ports else next(iter(ports), ""))

    def _connect(self):
        port = self.port_var.get().strip()
        if port:
            self.controller.connect(port)

    def _toggle(self, key):
        if not self._is_ready() or self.pending:
            return
        self.pending = True
        self._render_features()
        self.actual_var.set("Đang chờ ESP32 xác nhận…")
        self.controller.set_feature(key, not self.settings[key])

    def _send_command(self, _event=None):
        command = self.command_var.get().strip()
        if command and self._is_ready():
            self.controller.send_raw(command)
            self.command_var.set("")
        return "break"

    def _is_ready(self):
        return self.port_state == "connected" and self.settings is not None

    def _set_state(self, state, message):
        just_connected = state == "connected" and self.port_state != "connected"
        self.port_state = state
        if state != "connected":
            self.wifi_stage = None
            self.wifi_fields[1].set("")
            self.wifi_status.set("Chưa đọc trạng thái Wi-Fi từ ESP32.")
        colors = {
            "connected": GREEN,
            "connecting": AMBER,
            "stale": RED,
            "disconnected": "#89958f",
        }
        color = colors.get(state, "#89958f")
        self.status_dot.itemconfigure(self.status_dot_id, fill=color)
        self.status_var.set(message)
        self._render_features()
        if just_connected:
            self.wifi_status.set("Đang đọc Wi-Fi. Firmware cũ có thể chưa hỗ trợ đổi mạng qua COM.")
            self.controller.send_raw("wifi status")

    def _render_features(self):
        ready = self._is_ready()
        if not ready:
            self.actual_var.set({
                "connecting": "Đang chờ cấu hình từ ESP32",
                "stale": "Trạng thái cũ · cần đọc lại",
                "disconnected": "Chưa có trạng thái được xác nhận",
            }.get(self.port_state, "Chưa có trạng thái được xác nhận"))
        for key, name, _description in FEATURES:
            button, rail = self.feature_buttons[key]
            if not ready:
                button.configure(
                    text="—",
                    bg="#edf0eb",
                    fg=MUTED,
                    cursor="arrow",
                    state="disabled",
                    highlightbackground="#edf0eb",
                )
                rail.configure(bg=LINE)
                continue
            enabled = self.settings[key]
            button.configure(
                text="ĐANG BẬT" if enabled else "ĐANG TẮT",
                bg=GREEN_LIGHT if enabled else "#edf0eb",
                fg=GREEN if enabled else MUTED,
                activebackground="#cfe4d6" if enabled else "#e2e8e2",
                activeforeground=GREEN if enabled else INK,
                cursor="hand2",
                state="disabled" if self.pending else "normal",
                highlightbackground=GREEN_LIGHT if enabled else "#edf0eb",
            )
            rail.configure(bg=GREEN if enabled else LINE)

        action_state = "normal" if ready else "disabled"
        for widget in (
            self.greeting_button, self.tone_button, self.command_entry, self.send_button,
            *self.servo_widgets,
        ):
            widget.configure(state=action_state)
        self._render_wifi()
        if hasattr(self, "connect_button"):
            self.connect_button.configure(
                text="Kết nối lại" if self.port_state == "stale" else "Kết nối"
            )
            self.connect_button.configure(
                state="disabled" if self.port_state in ("connecting", "connected")
                else "normal"
            )
            self.disconnect_button.configure(
                state="normal" if self.port_state != "disconnected" else "disabled"
            )

    def _append_console(self, text, tag=None):
        self.console.configure(state="normal")
        self.console.insert("end", text + "\n", tag or ())
        # Bound the text widget so long-running sessions remain light.
        line_count = int(self.console.index("end-1c").split(".")[0])
        if line_count > 450:
            self.console.delete("1.0", "50.0")
        self.console.see("end")
        self.console.configure(state="disabled")

    def _drain_events(self):
        if self._closed:
            return
        while True:
            try:
                event = self.controller.events.get_nowait()
            except Exception:
                break
            kind = event.get("type")
            if kind == "state":
                if event["state"] in ("stale", "disconnected"):
                    self.settings = None
                    self.pending = False
                    self.servo_status_var.set("Chưa đọc trạng thái servo.")
                    self.servo_status_label.configure(fg=INK)
                self._set_state(event["state"], event.get("message", ""))
                self._append_console(f"• {event.get('message', '')}")
            elif kind == "settings":
                self.settings = event["values"]
                self.pending = False
                self.actual_var.set("ESP32 đã xác nhận cấu hình hiện tại")
                self._render_features()
            elif kind == "rx":
                line = event["line"]
                status = parse_servo_status(line)
                if status is not None:
                    self._show_servo_status(status)
                self._append_console(f"← {line}", "error" if "Brownout" in line else None)
            elif kind == "tx":
                self._append_console(f"→ {event['line']}", "tx")
            elif kind == "wifi":
                if self._is_ready():
                    self._show_wifi_status(event)
            elif kind == "error":
                self._append_console(f"! {event['message']}", "error")
        self.root.after(70, self._drain_events)

    def close(self):
        if self._closed:
            return
        self._closed = True
        self.controller.close()
        self.root.destroy()


def main():
    root = tk.Tk()
    CompanionApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
