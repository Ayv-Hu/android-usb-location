#!/usr/bin/env python3
"""Clean USB-connected Android mock-location control panel."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk

from adb_controller import AdbController, AdbError
from coordinates import gcj02_to_wgs84
from map_picker_server import MapPickerServer


PROJECT_DIR = Path(__file__).resolve().parent
STATE_DIR = PROJECT_DIR / ".state"
SETTINGS_PATH = STATE_DIR / "settings.json"
ICON_PATH = PROJECT_DIR / "assets" / "app.ico"


def find_app_browser() -> str | None:
    if os.name != "nt":
        return None
    program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    program_files_x86 = os.environ.get(
        "ProgramFiles(x86)", r"C:\Program Files (x86)"
    )
    local_app_data = os.environ.get(
        "LOCALAPPDATA", str(Path.home() / "AppData" / "Local")
    )
    candidates = [
        Path(program_files_x86) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(program_files) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(local_app_data) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(program_files) / "Google" / "Chrome" / "Application" / "chrome.exe",
    ]
    return next((str(path) for path in candidates if path.is_file()), None)


class AndroidLocationGui:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("安卓自定义定位")
        if ICON_PATH.is_file():
            try:
                self.root.iconbitmap(default=str(ICON_PATH))
            except tk.TclError:
                pass
        self.root.geometry("720x650")
        self.root.minsize(640, 580)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.controller = AdbController()
        self.settings = self.load_settings()
        self.variables: dict[str, tk.StringVar] = {}
        self.map_picker: MapPickerServer | None = None
        self.devices: list[dict[str, str]] = []
        self.active_serial: str | None = None
        self.prepared_serial: str | None = None
        self.busy_count = 0
        self.refresh_in_progress = False
        self.closed = False
        self.ui_queue: queue.Queue = queue.Queue()

        self.configure_style()
        self.build_ui()
        self.apply_settings()
        self.update_position_card()
        self.status_text.set("请用 USB-C 数据线连接安卓手机并开启 USB 调试")
        self.root.after(100, self.pump_ui)
        self.root.after(300, self.refresh_devices)

    def configure_style(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        self.root.configure(background="#f5f7fa")
        style.configure(".", font=("Microsoft YaHei UI", 10))
        style.configure("App.TFrame", background="#f5f7fa")
        style.configure("Card.TFrame", background="#ffffff")
        style.configure(
            "Title.TLabel",
            background="#f5f7fa",
            foreground="#142236",
            font=("Microsoft YaHei UI", 23, "bold"),
        )
        style.configure(
            "Subtitle.TLabel",
            background="#f5f7fa",
            foreground="#718096",
        )
        style.configure(
            "Card.TLabel", background="#ffffff", foreground="#1d2d3e"
        )
        style.configure(
            "Hint.TLabel",
            background="#ffffff",
            foreground="#778595",
            font=("Microsoft YaHei UI", 9),
        )
        style.configure(
            "Status.TLabel",
            background="#eaf1f8",
            foreground="#244566",
            padding=(13, 9),
            font=("Microsoft YaHei UI", 9, "bold"),
        )
        style.configure(
            "Send.TButton",
            background="#18b95f",
            foreground="#ffffff",
            borderwidth=0,
            padding=(24, 13),
            font=("Microsoft YaHei UI", 12, "bold"),
        )
        style.map(
            "Send.TButton",
            background=[("active", "#10a552"), ("disabled", "#a8d9bd")],
            foreground=[("disabled", "#f5fff8")],
        )
        style.configure(
            "Stop.TButton",
            background="#ffffff",
            foreground="#a43a3a",
            borderwidth=1,
            padding=(18, 12),
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        style.map(
            "Stop.TButton",
            background=[("active", "#fff0f0"), ("disabled", "#f5f6f8")],
            foreground=[("disabled", "#b8c0ca")],
        )
        style.configure(
            "Map.TButton",
            background="#e9f8ef",
            foreground="#0b8645",
            borderwidth=0,
            padding=(17, 10),
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        style.configure(
            "Phone.TButton",
            background="#eaf2fb",
            foreground="#2365a8",
            borderwidth=0,
            padding=(15, 10),
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        style.configure(
            "Expander.TButton",
            background="#f5f7fa",
            foreground="#59697a",
            borderwidth=0,
            padding=(3, 6),
        )
        style.configure("Action.TButton", padding=(10, 7))

    def make_var(self, key: str, default: str = "") -> tk.StringVar:
        variable = tk.StringVar(value=str(self.settings.get(key, default)))
        self.variables[key] = variable
        return variable

    def build_ui(self) -> None:
        for key, default in [
            ("longitude", ""),
            ("latitude", ""),
            ("coordinateSystem", "gcj02"),
            ("accuracy", "8"),
            ("deviceSerial", ""),
        ]:
            self.make_var(key, default)

        outer = ttk.Frame(self.root, style="App.TFrame", padding=(28, 22))
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="安卓自定义定位", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            outer,
            text="USB 连接手机 · 电脑选点 · 手机微信使用",
            style="Subtitle.TLabel",
        ).pack(anchor="w", pady=(1, 15))

        self.status_text = tk.StringVar(value="正在检查手机连接…")
        ttk.Label(
            outer, textvariable=self.status_text, style="Status.TLabel", anchor="w"
        ).pack(fill="x", pady=(0, 12))

        self.build_phone_card(outer)
        self.build_position_card(outer)

        actions = ttk.Frame(outer, style="App.TFrame")
        actions.pack(fill="x", pady=(14, 0))
        self.send_button = ttk.Button(
            actions,
            text="发送到手机",
            command=self.send_location,
            style="Send.TButton",
        )
        self.send_button.pack(side="left", fill="x", expand=True)
        self.stop_button = ttk.Button(
            actions,
            text="停止手机定位",
            command=self.stop_location,
            style="Stop.TButton",
            state="disabled",
        )
        self.stop_button.pack(side="left", padx=(11, 0))

        expanders = ttk.Frame(outer, style="App.TFrame")
        expanders.pack(fill="x", pady=(10, 0))
        self.advanced_toggle = ttk.Button(
            expanders,
            text="▸  操作说明与诊断",
            command=self.toggle_advanced,
            style="Expander.TButton",
        )
        self.advanced_toggle.pack(side="left")
        self.log_toggle = ttk.Button(
            expanders,
            text="▸  运行日志",
            command=self.toggle_log,
            style="Expander.TButton",
        )
        self.log_toggle.pack(side="left", padx=(8, 0))

        self.advanced_frame = ttk.Frame(
            outer, style="Card.TFrame", padding=(18, 14)
        )
        ttk.Label(
            self.advanced_frame,
            text=(
                "1. 手机开启“开发者选项 → USB 调试”，连接数据线并允许 RSA 调试授权。\n"
                "2. 点击“连接并准备手机”，电脑会自动安装配套应用并启用模拟位置权限。\n"
                "3. 选择位置后点击“发送到手机”；手机通知栏会显示当前模拟坐标。\n"
                "4. 在手机微信打开“群报数”，点击“点此获取定位”。用完点击“停止手机定位”。"
            ),
            style="Card.TLabel",
            justify="left",
        ).pack(anchor="w")
        diagnostic = ttk.Frame(self.advanced_frame, style="Card.TFrame")
        diagnostic.pack(fill="x", pady=(11, 0))
        ttk.Label(diagnostic, text="指定设备序列号", style="Card.TLabel").pack(
            side="left"
        )
        ttk.Entry(
            diagnostic, textvariable=self.variables["deviceSerial"], width=22
        ).pack(side="left", padx=(8, 12))
        ttk.Button(
            diagnostic, text="刷新设备", command=self.refresh_devices
        ).pack(side="left")
        ttk.Button(
            diagnostic,
            text="清除微信定位缓存",
            command=self.clear_wechat_cache,
        ).pack(side="left", padx=(8, 0))
        ttk.Label(
            self.advanced_frame,
            text=(
                "说明：Android 会把模拟位置标记为 mock provider。普通小程序的定位可正常使用，"
                "但若小程序或服务端专门检查 mock 标记，仍可能拒绝。小米/Redmi 部分系统还需在"
                "开发者选项中启用“USB 调试（安全设置）”。"
            ),
            style="Hint.TLabel",
            wraplength=620,
            justify="left",
        ).pack(anchor="w", pady=(11, 0))

        self.log_frame = ttk.Frame(outer, style="Card.TFrame", padding=1)
        self.log = tk.Text(
            self.log_frame,
            height=8,
            wrap="word",
            state="disabled",
            background="#17212b",
            foreground="#d8e1ea",
            relief="flat",
            padx=12,
            pady=9,
            font=("Consolas", 9),
        )
        self.log.pack(fill="both", expand=True)
        self.append_log("安卓 USB 定位控制台已启动。\n")

    def build_phone_card(self, outer: ttk.Frame) -> None:
        card = ttk.Frame(outer, style="Card.TFrame", padding=(20, 16))
        card.pack(fill="x")
        card.columnconfigure(1, weight=1)
        canvas = tk.Canvas(
            card, width=54, height=70, background="#ffffff", highlightthickness=0
        )
        canvas.grid(row=0, column=0, rowspan=2, padx=(0, 17))
        canvas.create_rounded = None
        canvas.create_rectangle(12, 2, 42, 68, fill="#23364a", outline="#23364a", width=3)
        canvas.create_rectangle(16, 9, 38, 55, fill="#e8f2fb", outline="")
        canvas.create_oval(24, 59, 30, 65, fill="#9db1c5", outline="")
        self.device_title = tk.StringVar(value="尚未连接安卓手机")
        self.device_detail = tk.StringVar(value="请连接 USB-C 数据线并开启 USB 调试")
        ttk.Label(
            card,
            textvariable=self.device_title,
            style="Card.TLabel",
            font=("Microsoft YaHei UI", 13, "bold"),
        ).grid(row=0, column=1, sticky="sw")
        ttk.Label(
            card, textvariable=self.device_detail, style="Hint.TLabel"
        ).grid(row=1, column=1, sticky="nw", pady=(4, 0))
        ttk.Button(
            card,
            text="连接并准备手机",
            command=self.prepare_phone,
            style="Phone.TButton",
        ).grid(row=0, column=2, rowspan=2, sticky="e")

    def build_position_card(self, outer: ttk.Frame) -> None:
        card = ttk.Frame(outer, style="Card.TFrame", padding=(20, 16))
        card.pack(fill="x", pady=(11, 0))
        card.columnconfigure(1, weight=1)
        canvas = tk.Canvas(
            card, width=62, height=72, background="#ffffff", highlightthickness=0
        )
        canvas.grid(row=0, column=0, rowspan=2, padx=(0, 14))
        canvas.create_oval(9, 2, 53, 46, fill="#18b95f", outline="")
        canvas.create_polygon(28, 59, 15, 37, 47, 37, fill="#18b95f", outline="")
        canvas.create_oval(23, 16, 39, 32, fill="#ffffff", outline="")
        canvas.create_oval(16, 60, 48, 70, fill="#e3e9ef", outline="")
        self.position_title = tk.StringVar(value="尚未选择位置")
        self.position_detail = tk.StringVar(value="在电脑地图上拖动图钉即可选择")
        self.position_coords = tk.StringVar(value="")
        ttk.Label(
            card,
            textvariable=self.position_title,
            style="Card.TLabel",
            font=("Microsoft YaHei UI", 13, "bold"),
        ).grid(row=0, column=1, sticky="sw")
        ttk.Label(
            card, textvariable=self.position_detail, style="Hint.TLabel"
        ).grid(row=1, column=1, sticky="nw", pady=(3, 0))
        ttk.Label(
            card,
            textvariable=self.position_coords,
            style="Card.TLabel",
            font=("Consolas", 10),
        ).grid(row=2, column=1, sticky="w", pady=(4, 0))
        ttk.Button(
            card,
            text="在地图上选择位置",
            command=self.open_map_picker,
            style="Map.TButton",
        ).grid(row=0, column=2, rowspan=3, sticky="e")

    def append_log(self, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text)
        self.log.see("end")
        self.log.configure(state="disabled")

    def toggle_advanced(self) -> None:
        if self.advanced_frame.winfo_ismapped():
            self.advanced_frame.pack_forget()
            self.advanced_toggle.configure(text="▸  操作说明与诊断")
        else:
            self.advanced_frame.pack(fill="x", pady=(5, 0))
            self.advanced_toggle.configure(text="▾  操作说明与诊断")

    def toggle_log(self) -> None:
        if self.log_frame.winfo_ismapped():
            self.log_frame.pack_forget()
            self.log_toggle.configure(text="▸  运行日志")
        else:
            self.log_frame.pack(fill="both", expand=True, pady=(5, 0))
            self.log_toggle.configure(text="▾  运行日志")

    def load_settings(self) -> dict[str, str]:
        try:
            return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def save_settings(self) -> None:
        try:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            SETTINGS_PATH.write_text(
                json.dumps(
                    {key: value.get() for key, value in self.variables.items()},
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
        except OSError:
            pass

    def apply_settings(self) -> None:
        if not self.variables["coordinateSystem"].get():
            self.variables["coordinateSystem"].set("gcj02")
        if not self.variables["accuracy"].get():
            self.variables["accuracy"].set("8")

    def update_position_card(self) -> None:
        try:
            longitude = float(self.variables["longitude"].get())
            latitude = float(self.variables["latitude"].get())
        except ValueError:
            self.position_title.set("尚未选择位置")
            self.position_detail.set("在电脑地图上拖动图钉即可选择")
            self.position_coords.set("")
            return
        self.position_title.set("目标位置已选择")
        self.position_detail.set(
            f"{self.variables['coordinateSystem'].get().upper()} · "
            "发送时自动转换为手机系统使用的 WGS-84"
        )
        self.position_coords.set(f"{longitude:.7f}, {latitude:.7f}")

    def run_background(
        self, name: str, task, success, *, block_ui: bool = True
    ) -> None:
        if block_ui:
            self.busy_count += 1
            self.send_button.configure(state="disabled")

        def worker() -> None:
            try:
                result = task()
                self.ui_queue.put(
                    ("success", name, result, success, block_ui)
                )
            except Exception as error:
                self.ui_queue.put(
                    ("error", name, str(error), None, block_ui)
                )

        threading.Thread(target=worker, daemon=True).start()

    def pump_ui(self) -> None:
        try:
            while True:
                kind, name, payload, callback, block_ui = (
                    self.ui_queue.get_nowait()
                )
                if block_ui:
                    self.busy_count = max(0, self.busy_count - 1)
                elif name == "检查手机":
                    self.refresh_in_progress = False
                if kind == "success":
                    self.status_text.set(f"{name}完成")
                    self.append_log(f"[{name}] {payload}\n")
                    callback(payload)
                else:
                    self.status_text.set(f"{name}失败")
                    self.append_log(f"[{name}] 失败：{payload}\n")
                    if block_ui:
                        messagebox.showerror(name, str(payload))
                    if name == "检查手机" and not self.closed:
                        self.root.after(3000, self.refresh_devices)
                if block_ui and self.busy_count == 0:
                    self.send_button.configure(state="normal")
        except queue.Empty:
            pass
        if not self.closed:
            self.root.after(100, self.pump_ui)

    def refresh_devices(self) -> None:
        if self.refresh_in_progress:
            return
        if self.busy_count:
            if not self.closed:
                self.root.after(3000, self.refresh_devices)
            return
        self.refresh_in_progress = True

        def task():
            self.controller.start()
            return self.controller.devices(), self.controller.mtp_device_name()

        def success(result):
            devices, mtp_name = result
            self.devices = devices
            online = [item for item in devices if item["state"] == "device"]
            unauthorized = [
                item for item in devices if item["state"] == "unauthorized"
            ]
            preferred = self.variables["deviceSerial"].get().strip()
            selected = next(
                (item for item in online if item["serial"] == preferred),
                online[0] if online else None,
            )
            if selected:
                self.active_serial = selected["serial"]
                info = self.controller.describe(selected["serial"])
                name = " ".join(
                    value
                    for value in [info.get("manufacturer"), info.get("model")]
                    if value
                )
                self.device_title.set(f"已连接 · {name or selected['serial']}")
                self.device_detail.set(
                    f"Android {info.get('android') or '?'} · {selected['serial']}"
                )
                self.variables["deviceSerial"].set(selected["serial"])
                self.status_text.set("手机已连接 · 可以准备并发送位置")
            elif unauthorized:
                self.device_title.set("手机尚未授权调试")
                self.device_detail.set("请解锁手机并允许这台电脑的 USB 调试授权")
                self.status_text.set("等待手机上的 USB 调试授权")
            else:
                if mtp_name:
                    self.device_title.set(f"已识别 {mtp_name}")
                    self.device_detail.set(
                        "文件传输已连接，但手机尚未开启“USB 调试”"
                    )
                    self.status_text.set(
                        "请在开发者选项中打开“USB 调试”，然后重新插拔数据线"
                    )
                else:
                    self.device_title.set("尚未连接安卓手机")
                    self.device_detail.set("请连接 USB-C 数据线并开启 USB 调试")
                    self.status_text.set("等待安卓手机通过 USB 连接")
            if not self.closed:
                self.root.after(3000, self.refresh_devices)

        self.run_background("检查手机", task, success, block_ui=False)

    def require_device(self) -> bool:
        if not self.active_serial:
            messagebox.showinfo(
                "还没有连接手机",
                "请用 USB-C 数据线连接安卓手机，开启 USB 调试并允许电脑授权。",
            )
            return False
        return True

    def prepare_phone(self) -> None:
        if not self.require_device():
            return
        serial = self.active_serial
        self.status_text.set("正在安装手机定位组件并启用模拟位置权限…")

        def task():
            return self.controller.prepare(serial)

        def success(result):
            if "MANUAL_INSTALL_REQUIRED" in result:
                self.prepared_serial = None
                self.status_text.set(
                    "APK 已复制到手机 · 请到手机“文件管理 → Download”手动安装"
                )
                self.device_detail.set(
                    "安装 USB-LocationBridge.apk 后，再点一次“连接并准备手机”"
                )
            elif "APP_OPS_FAILED" in result:
                self.prepared_serial = serial
                self.status_text.set(
                    "组件已安装 · 请在手机开发者选项中选择模拟位置信息应用"
                )
                self.device_detail.set(
                    "需要手动选择“USB 自定义定位”作为模拟位置应用"
                )
            else:
                self.prepared_serial = serial
                self.status_text.set("手机已准备完成 · 请选择位置并发送")
                self.device_detail.set(f"定位组件已就绪 · {serial}")

        self.run_background("准备手机", task, success)

    def validate_location(self) -> tuple[float, float, float] | None:
        try:
            longitude = float(self.variables["longitude"].get())
            latitude = float(self.variables["latitude"].get())
            accuracy = float(self.variables["accuracy"].get() or "8")
        except ValueError:
            messagebox.showerror("位置无效", "请重新在地图上选择位置。")
            return None
        if not -180 <= longitude <= 180 or not -90 <= latitude <= 90:
            messagebox.showerror("位置无效", "经度或纬度超出范围。")
            return None
        if not 1 <= accuracy <= 1000:
            messagebox.showerror("精度无效", "accuracy 必须在 1–1000 米之间。")
            return None
        return longitude, latitude, accuracy

    def send_location(self) -> None:
        if not self.require_device():
            return
        location = self.validate_location()
        if location is None:
            return
        serial = self.active_serial
        longitude, latitude, accuracy = location
        coordinate_system = self.variables["coordinateSystem"].get() or "gcj02"
        if coordinate_system == "gcj02":
            phone_longitude, phone_latitude = gcj02_to_wgs84(
                longitude, latitude
            )
        else:
            phone_longitude, phone_latitude = longitude, latitude
        self.save_settings()
        self.status_text.set("正在把坐标发送到手机…")

        def task():
            if self.prepared_serial != serial:
                preparation = self.controller.prepare(serial)
                if "MANUAL_INSTALL_REQUIRED" in preparation:
                    raise AdbError(
                        "请先在手机 Download 文件夹中安装 USB-LocationBridge.apk，"
                        "然后再次点击“连接并准备手机”。"
                    )
            return self.controller.send_location(
                serial, phone_longitude, phone_latitude, accuracy
            )

        def success(_):
            self.prepared_serial = serial
            self.stop_button.configure(state="normal")
            self.status_text.set(
                f"坐标已生效 · 已向手机写入 WGS-84 "
                f"{phone_longitude:.7f}, {phone_latitude:.7f}"
            )

        self.run_background("发送到手机", task, success)

    def stop_location(self) -> None:
        if not self.active_serial:
            return
        serial = self.active_serial
        self.status_text.set("正在停止手机定位…")

        def success(_):
            self.stop_button.configure(state="disabled")
            self.status_text.set("手机定位已停止")

        self.run_background(
            "停止手机定位",
            lambda: self.controller.stop_location(serial),
            success,
        )

    def clear_wechat_cache(self) -> None:
        if not self.require_device():
            return
        serial = self.active_serial
        self.status_text.set("正在停止手机微信，以清除本次定位缓存…")

        def success(_):
            self.status_text.set(
                "手机微信已停止 · 请重新打开微信和群报数，再点击“获取定位”"
            )

        self.run_background(
            "清除微信定位缓存",
            lambda: self.controller.restart_wechat(serial),
            success,
        )

    def open_map_window(self, url: str) -> bool:
        browser = find_app_browser()
        if browser:
            try:
                STATE_DIR.mkdir(parents=True, exist_ok=True)
                profile = STATE_DIR / "map-browser-profile"
                flags = (
                    getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    if os.name == "nt"
                    else 0
                )
                subprocess.Popen(
                    [
                        browser,
                        f"--app={url}",
                        "--window-size=560,860",
                        "--no-first-run",
                        "--disable-default-apps",
                        "--disable-extensions",
                        f"--user-data-dir={profile}",
                    ],
                    cwd=PROJECT_DIR,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=flags,
                )
                return True
            except OSError:
                pass
        return webbrowser.open(url, new=2)

    def open_map_picker(self) -> None:
        if self.map_picker is not None:
            self.map_picker.close()
        longitude = latitude = None
        try:
            longitude = float(self.variables["longitude"].get())
            latitude = float(self.variables["latitude"].get())
        except ValueError:
            pass
        try:
            self.map_picker = MapPickerServer(
                longitude,
                latitude,
                self.variables["coordinateSystem"].get() or "gcj02",
            )
            url = self.map_picker.start()
        except OSError as error:
            self.map_picker = None
            messagebox.showerror("无法打开地图", str(error))
            return
        if not self.open_map_window(url):
            self.map_picker.close()
            self.map_picker = None
            messagebox.showerror("无法打开地图", "没有找到可用的 Edge 或 Chrome。")
            return
        self.status_text.set("地图已打开 · 拖动后点击“确定”")
        self.root.after(200, self.poll_map_picker)

    def poll_map_picker(self) -> None:
        picker = self.map_picker
        if picker is None:
            return
        result = picker.poll_result()
        if result is None:
            self.root.after(200, self.poll_map_picker)
            return
        picker.close()
        self.map_picker = None
        if result.get("cancelled"):
            self.status_text.set("已取消地图选点")
            return
        self.variables["longitude"].set(f"{result['longitude']:.8f}")
        self.variables["latitude"].set(f"{result['latitude']:.8f}")
        self.variables["coordinateSystem"].set(
            str(result.get("coordinateSystem", "gcj02"))
        )
        self.update_position_card()
        self.save_settings()
        self.status_text.set("位置已选择 · 点击“发送到手机”")

    def on_close(self) -> None:
        self.closed = True
        self.save_settings()
        if self.map_picker is not None:
            self.map_picker.close()
            self.map_picker = None
        if self.active_serial and self.prepared_serial:
            try:
                self.controller.stop_location(self.active_serial)
            except AdbError:
                pass
        self.root.destroy()


def main() -> int:
    try:
        root = tk.Tk()
        AndroidLocationGui(root)
    except (AdbError, tk.TclError) as error:
        try:
            messagebox.showerror("启动失败", str(error))
        except Exception:
            print(str(error), file=sys.stderr)
        return 1
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
