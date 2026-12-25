"""Thin ADB wrapper for the USB mock-location companion app."""

from __future__ import annotations

import re
import os
import subprocess
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parent
ADB = PROJECT_DIR / "bin" / "adb" / "adb.exe"
APK = PROJECT_DIR / "bin" / "LocationBridge.apk"
PACKAGE = "com.wmpf.locationbridge"
SERVICE = f"{PACKAGE}/.MockLocationService"
SERIAL_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


class AdbError(RuntimeError):
    pass


class AdbController:
    def __init__(self) -> None:
        if not ADB.is_file():
            raise AdbError(f"找不到内置 adb.exe：{ADB}")
        if not APK.is_file():
            raise AdbError(f"找不到手机配套 APK：{APK}")

    def run(
        self,
        arguments: list[str],
        *,
        timeout: int = 20,
        serial: str | None = None,
    ) -> str:
        command = [str(ADB)]
        if serial:
            if not SERIAL_PATTERN.match(serial):
                raise AdbError("设备序列号格式无效")
            command.extend(["-s", serial])
        command.extend(arguments)
        creation_flags = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            if os.name == "nt"
            else 0
        )
        try:
            completed = subprocess.run(
                command,
                cwd=PROJECT_DIR,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                creationflags=creation_flags,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise AdbError(str(error)) from error
        output = (completed.stdout + "\n" + completed.stderr).strip()
        if completed.returncode != 0:
            raise AdbError(output or f"adb 命令失败，退出码 {completed.returncode}")
        return output

    def start(self) -> None:
        self.run(["start-server"], timeout=20)

    def devices(self) -> list[dict[str, str]]:
        output = self.run(["devices", "-l"], timeout=15)
        devices: list[dict[str, str]] = []
        for line in output.splitlines():
            line = line.strip()
            if not line or line.startswith("List of devices"):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            entry = {"serial": parts[0], "state": parts[1]}
            for token in parts[2:]:
                if ":" in token:
                    key, value = token.split(":", 1)
                    entry[key] = value
            devices.append(entry)
        return devices

    def mtp_device_name(self) -> str:
        if os.name != "nt":
            return ""
        powershell = os.path.join(
            os.environ.get("SystemRoot", r"C:\Windows"),
            "System32",
            "WindowsPowerShell",
            "v1.0",
            "powershell.exe",
        )
        script = (
            "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);"
            "$d=Get-PnpDevice -PresentOnly -Class WPD -ErrorAction SilentlyContinue "
            "| Where-Object {$_.Status -eq 'OK'} | Select-Object -First 1;"
            "if($d){[Console]::Out.Write($d.FriendlyName)}"
        )
        try:
            completed = subprocess.run(
                [powershell, "-NoLogo", "-NoProfile", "-Command", script],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return completed.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return ""

    def describe(self, serial: str) -> dict[str, str]:
        result = {"serial": serial}
        for key, property_name in [
            ("manufacturer", "ro.product.manufacturer"),
            ("model", "ro.product.model"),
            ("android", "ro.build.version.release"),
            ("sdk", "ro.build.version.sdk"),
        ]:
            try:
                result[key] = self.run(
                    ["shell", "getprop", property_name],
                    serial=serial,
                    timeout=8,
                ).strip()
            except AdbError:
                result[key] = ""
        return result

    def prepare(self, serial: str) -> str:
        messages = []
        installed = False
        try:
            installed = "package:" in self.run(
                ["shell", "pm", "path", PACKAGE],
                serial=serial,
                timeout=15,
            )
        except AdbError:
            installed = False
        if not installed:
            manufacturer = ""
            try:
                manufacturer = self.run(
                    ["shell", "getprop", "ro.product.manufacturer"],
                    serial=serial,
                    timeout=8,
                ).lower()
            except AdbError:
                pass
            use_manual_install = any(
                brand in manufacturer for brand in ["xiaomi", "redmi", "poco"]
            )
            if use_manual_install:
                self.run(
                    [
                        "push",
                        str(APK),
                        "/sdcard/Download/USB-LocationBridge.apk",
                    ],
                    serial=serial,
                    timeout=60,
                )
                return (
                    "MANUAL_INSTALL_REQUIRED: APK 已复制到手机 "
                    "Download/USB-LocationBridge.apk。请在手机文件管理器中打开并安装，"
                    "完成后再次点击“连接并准备手机”。"
                )
            try:
                messages.append(
                    self.run(
                        ["install", "-r", "-d", str(APK)],
                        serial=serial,
                        timeout=120,
                    )
                )
            except AdbError as error:
                try:
                    self.run(
                        [
                            "push",
                            str(APK),
                            "/sdcard/Download/USB-LocationBridge.apk",
                        ],
                        serial=serial,
                        timeout=60,
                    )
                except AdbError as push_error:
                    raise AdbError(
                        "自动安装失败，且无法复制 APK 到手机："
                        f"{push_error}；自动安装错误：{error}"
                    ) from push_error
                return (
                    "MANUAL_INSTALL_REQUIRED: APK 已复制到手机 "
                    "Download/USB-LocationBridge.apk。请在手机文件管理器中打开并安装，"
                    f"完成后再次点击“连接并准备手机”。自动安装错误：{error}"
                )
        for permission in [
            "android.permission.ACCESS_FINE_LOCATION",
            "android.permission.ACCESS_COARSE_LOCATION",
        ]:
            try:
                self.run(
                    ["shell", "pm", "grant", PACKAGE, permission],
                    serial=serial,
                    timeout=15,
                )
            except AdbError:
                # Older releases can grant this lazily; mock_location is decisive.
                pass
        try:
            messages.append(
                self.run(
                    [
                        "shell",
                        "appops",
                        "set",
                        PACKAGE,
                        "android:mock_location",
                        "allow",
                    ],
                    serial=serial,
                    timeout=15,
                )
            )
        except AdbError as error:
            allowed = False
            try:
                current = self.run(
                    [
                        "shell",
                        "cmd",
                        "appops",
                        "get",
                        PACKAGE,
                        "android:mock_location",
                    ],
                    serial=serial,
                    timeout=15,
                )
                allowed = "allow" in current.lower()
            except AdbError:
                pass
            if not allowed:
                messages.append(
                    "APP_OPS_FAILED: 请在手机“开发者选项 → 选择模拟位置信息应用”"
                    f"中选择“USB 自定义定位”。原始信息：{error}"
                )
        try:
            self.run(
                ["shell", "dumpsys", "deviceidle", "whitelist", f"+{PACKAGE}"],
                serial=serial,
                timeout=15,
            )
        except AdbError:
            pass
        return "\n".join(message for message in messages if message)

    def send_location(
        self,
        serial: str,
        longitude: float,
        latitude: float,
        accuracy: float = 8.0,
    ) -> str:
        return self.run(
            [
                "shell",
                "am",
                "start-foreground-service",
                "-n",
                SERVICE,
                "--es",
                "longitude",
                f"{longitude:.8f}",
                "--es",
                "latitude",
                f"{latitude:.8f}",
                "--es",
                "accuracy",
                f"{accuracy:.1f}",
            ],
            serial=serial,
            timeout=20,
        )

    def stop_location(self, serial: str) -> str:
        output = ""
        try:
            output = self.run(
                ["shell", "am", "stopservice", "-n", SERVICE],
                serial=serial,
                timeout=15,
            )
        except AdbError:
            try:
                output = self.run(
                    [
                        "shell",
                        "am",
                        "startservice",
                        "-n",
                        SERVICE,
                        "--es",
                        "command",
                        "stop",
                    ],
                    serial=serial,
                    timeout=15,
                )
            except AdbError as error:
                raise error
        return output

    def restart_wechat(self, serial: str) -> str:
        return self.run(
            ["shell", "am", "force-stop", "com.tencent.mm"],
            serial=serial,
            timeout=15,
        )
