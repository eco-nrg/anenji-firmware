from __future__ import annotations

import hashlib
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from urllib.parse import urljoin, urlsplit
from urllib.request import urlopen
from pathlib import Path
from tkinter import messagebox, ttk

from serial.tools import list_ports

# Replace with the public raw HTTPS URL of firmware-releases/latest.json.
MANIFEST_URL = "https://raw.githubusercontent.com/eco-nrg/anenji-firmware/main/latest.json"
EXPECTED_MODEL = "ANJ-6200W-48V-W"
EXPECTED_OFFSET = "0x10000"


def resource_path(name: str) -> Path:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return root / name


class Updater(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("ANENJI — обновление стенда")
        self.geometry("570x390")
        self.resizable(False, False)
        self.messages: queue.Queue[tuple[str, str]] = queue.Queue()
        self.busy = False

        ttk.Label(self, text="Обновление ESP32", font=("Segoe UI", 18, "bold")).pack(
            anchor="w", padx=20, pady=(18, 8)
        )
        ttk.Label(
            self,
            text=(
                "Обновлятор прошивает только ESP32. Он не стирает весь чип и не меняет "
                "распайку. Перед началом выньте кабель RS‑232 из инвертора."
            ),
            wraplength=525,
        ).pack(anchor="w", padx=20, pady=(0, 14))

        row = ttk.Frame(self)
        row.pack(fill="x", padx=20)
        ttk.Label(row, text="USB-порт ESP32:").pack(side="left")
        self.port = tk.StringVar()
        self.ports = ttk.Combobox(row, textvariable=self.port, state="readonly", width=30)
        self.ports.pack(side="left", padx=8)
        self.refresh_button = ttk.Button(row, text="Обновить список", command=self.refresh_ports)
        self.refresh_button.pack(side="left")

        self.update_button = ttk.Button(
            self, text="Обновить прошивку", command=self.start_update
        )
        self.update_button.pack(anchor="w", padx=20, pady=16)

        self.progress = ttk.Progressbar(self, mode="indeterminate")
        self.progress.pack(fill="x", padx=20, pady=(0, 10))
        self.status = tk.StringVar(value="Подключите ESP32 по USB и выберите порт.")
        ttk.Label(self, textvariable=self.status, wraplength=525).pack(
            anchor="w", padx=20, pady=(0, 8)
        )
        self.log = tk.Text(self, height=8, wrap="word", state="disabled")
        self.log.pack(fill="both", expand=True, padx=20, pady=(0, 16))

        self.refresh_ports()
        self.after(150, self.drain_messages)

    def refresh_ports(self) -> None:
        found = list(list_ports.comports())
        names = [f"{item.device} — {item.description}" for item in found]
        self.ports["values"] = names
        if names:
            self.ports.current(0)
            self.status.set("Порт найден. Выберите ESP32 и нажмите «Обновить прошивку».")
        else:
            self.port.set("")
            self.status.set(
                "COM-порт не найден. Проверьте USB-кабель и установите драйвер USB–UART платы."
            )

    def selected_device(self) -> str:
        value = self.port.get()
        return value.split(" — ", 1)[0] if value else ""

    def start_update(self) -> None:
        if self.busy:
            return
        device = self.selected_device()
        runner = resource_path("esptool-runner.exe")
        if not device:
            messagebox.showerror("Порт не выбран", "Подключите ESP32 и выберите её USB-порт.")
            return
        if not runner.is_file():
            messagebox.showerror("Нет загрузчика", "В комплекте обновлятора отсутствует serial-загрузчик.")
            return

        self.busy = True
        self.update_button.configure(state="disabled")
        self.refresh_button.configure(state="disabled")
        self.progress.start(12)
        self.status.set("Проверяю последнюю прошивку на GitHub…")
        threading.Thread(target=self.update_worker, args=(runner, device), daemon=True).start()

    def update_worker(self, runner: Path, device: str) -> None:
        try:
            parsed = urlsplit(MANIFEST_URL)
            if parsed.scheme != "https" or not parsed.netloc:
                raise ValueError("В обновляторе не задан HTTPS-адрес манифеста прошивки.")
            self.messages.put(("status", "Загружаю список версий…"))
            with urlopen(MANIFEST_URL, timeout=30) as response:
                manifest_bytes = response.read(16 * 1024 + 1)
            if len(manifest_bytes) > 16 * 1024:
                raise ValueError("Список версий слишком большой.")
            manifest = json.loads(manifest_bytes.decode("utf-8"))
            if manifest.get("model") != EXPECTED_MODEL:
                raise ValueError("Манифест предназначен для другой модели инвертора.")
            if manifest.get("flash_offset") != EXPECTED_OFFSET:
                raise ValueError("Недопустимый адрес прошивки; запись отменена.")
            firmware_path = manifest.get("firmware_path", "")
            firmware_url = urljoin(MANIFEST_URL, firmware_path)
            target = urlsplit(firmware_url)
            if target.scheme != "https" or target.netloc != parsed.netloc or ".." in firmware_path.split("/"):
                raise ValueError("Некорректный адрес файла прошивки.")
            expected_hash = str(manifest.get("sha256", "")).lower()
            if len(expected_hash) != 64 or any(c not in "0123456789abcdef" for c in expected_hash):
                raise ValueError("В манифесте нет корректной контрольной суммы прошивки.")
            version = str(manifest.get("version", "unknown"))
            self.messages.put(("status", f"Скачиваю прошивку {version}…"))
            with urlopen(firmware_url, timeout=60) as response:
                firmware_bytes = response.read(2 * 1024 * 1024 + 1)
            if not firmware_bytes or len(firmware_bytes) > 2 * 1024 * 1024:
                raise ValueError("Размер файла прошивки недопустим.")
            if hashlib.sha256(firmware_bytes).hexdigest() != expected_hash:
                raise ValueError("Контрольная сумма не совпала; запись отменена.")

            self.messages.put(("status", f"Прошивка {version} проверена. Записываю ESP32…"))
            env = os.environ.copy()
            env["PYTHONIOENCODING"] = "utf-8"
            with tempfile.TemporaryDirectory(prefix="anenji-fw-") as temp_dir:
                firmware = Path(temp_dir) / "firmware.bin"
                firmware.write_bytes(firmware_bytes)
                args = [
                    str(runner), "--chip", "esp32", "--port", device, "--baud", "460800",
                    "--before", "default_reset", "--after", "hard_reset", "write_flash",
                    "--flash_mode", "dio", "--flash_freq", "40m", "--flash_size", "detect",
                    EXPECTED_OFFSET, str(firmware),
                ]
                proc = subprocess.Popen(
                    args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace", bufsize=1, env=env,
                )
                assert proc.stdout is not None
                for line in proc.stdout:
                    self.messages.put(("line", line.rstrip()))
                code = proc.wait()
            self.messages.put(("done", f"{code}|{version}"))
        except Exception as exc:
            self.messages.put(("error", str(exc)))

    def drain_messages(self) -> None:
        try:
            while True:
                kind, value = self.messages.get_nowait()
                if kind == "line":
                    self.log.configure(state="normal")
                    self.log.insert("end", value + "\n")
                    self.log.see("end")
                    self.log.configure(state="disabled")
                elif kind == "status":
                    self.status.set(value)
                elif kind == "done":
                    code, version = value.split("|", 1)
                    self.finish(code == "0", f"Прошивка {version} загружена." if code == "0" else "Загрузчик вернул ошибку.")
                else:
                    self.finish(False, "Не удалось запустить загрузчик: " + value)
        except queue.Empty:
            pass
        self.after(150, self.drain_messages)

    def finish(self, success: bool, text: str) -> None:
        self.busy = False
        self.progress.stop()
        self.update_button.configure(state="normal")
        self.refresh_button.configure(state="normal")
        self.status.set(text)
        if success:
            messagebox.showinfo(
                "Готово",
                "Прошивка загружена. Отключите USB. Пока не подключайте RS‑232 к инвертору: "
                "сначала владелец стенда должен подтвердить RX-цепь и нумерацию контактов.",
            )
        else:
            messagebox.showerror(
                "Не удалось обновить",
                "Проверьте выбранный COM-порт и драйвер. Если вывод ниже содержит "
                "Connecting failed, повторите загрузку; при необходимости удерживайте BOOT "
                "на ESP32 до начала записи. Не меняйте распайку.\n\n" + text,
            )


if __name__ == "__main__":
    Updater().mainloop()
