from __future__ import annotations

import hashlib
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from urllib.parse import urljoin, urlsplit
from urllib.request import urlopen

from serial.tools import list_ports

MANIFEST = "https://raw.githubusercontent.com/eco-nrg/anenji-firmware/anenji-rs485-11kw/rs485-11kw/latest.json"
MODEL = "ANJ-HHS-11KW-48V-WIFI"
OFFSETS = {"bootloader.bin": "0x1000", "partitions.bin": "0x8000",
           "boot_app0.bin": "0xe000", "firmware.bin": "0x10000"}


def resource(name):
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / name


def fetch(url, limit):
    with urlopen(url, timeout=60) as response:
        data = response.read(limit + 1)
    if not data or len(data) > limit:
        raise ValueError("Недопустимый размер загрузки.")
    return data


def download_images(folder, full):
    manifest = json.loads(fetch(MANIFEST, 16384))
    if manifest.get("model") != MODEL:
        raise ValueError("Манифест предназначен для другого устройства.")
    version = str(manifest.get("version", ""))
    images = manifest.get("images", [])
    if not re.fullmatch(r"[a-zA-Z0-9._-]{1,40}", version) or len(images) != 4:
        raise ValueError("Некорректный манифест.")
    by_name = {}
    for image in images:
        name = image.get("name", "")
        path = image.get("path", "")
        digest = image.get("sha256", "")
        if (name not in OFFSETS or name in by_name or
            image.get("offset") != OFFSETS[name] or
            path != f"{version}/{name}" or not re.fullmatch(r"[0-9a-f]{64}", digest)):
            raise ValueError("Некорректный файл или адрес записи.")
        by_name[name] = (urljoin(MANIFEST, path), digest)
    args = []
    for name in OFFSETS:
        if not full and name != "firmware.bin":
            continue
        url, digest = by_name[name]
        data = fetch(url, 4 * 1024 * 1024)
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Контрольная сумма не совпала. Запись отменена.")
        path = folder / name
        path.write_bytes(data)
        args.extend([OFFSETS[name], str(path)])
    return version, args


class Updater(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("ANENJI RS-485 11 кВт — обновлятор")
        self.geometry("620x460")
        self.messages = queue.Queue()
        self.busy = False
        ttk.Label(self, text="Прошивка ESP32 · RS-485", font=("Segoe UI", 17, "bold")).pack(anchor="w", padx=20, pady=14)
        ttk.Label(self, text="Отключите кабель инвертора от стенда. Подключите ESP32 по USB к компьютеру.",
                  wraplength=570).pack(anchor="w", padx=20)
        row = ttk.Frame(self)
        row.pack(fill="x", padx=20, pady=12)
        ttk.Label(row, text="COM-порт").pack(side="left")
        self.port = tk.StringVar()
        self.ports = ttk.Combobox(row, textvariable=self.port, state="readonly", width=33)
        self.ports.pack(side="left", padx=8)
        self.refresh = ttk.Button(row, text="Обновить список", command=self.refresh_ports)
        self.refresh.pack(side="left")
        self.full = tk.BooleanVar(value=True)
        self.mode = ttk.Checkbutton(self, text="Первая прошивка (включая загрузчик и таблицу разделов)",
                                    variable=self.full)
        self.mode.pack(anchor="w", padx=20)
        ttk.Label(self, text="Для уже работающего стенда снимите галочку. Обновится только приложение.",
                  wraplength=570).pack(anchor="w", padx=20, pady=4)
        self.start = ttk.Button(self, text="Прошить ESP32", command=self.begin)
        self.start.pack(anchor="w", padx=20, pady=10)
        self.progress = ttk.Progressbar(self, mode="indeterminate")
        self.progress.pack(fill="x", padx=20)
        self.status = tk.StringVar(value="Выберите COM-порт ESP32.")
        ttk.Label(self, textvariable=self.status, wraplength=570).pack(anchor="w", padx=20, pady=8)
        self.log = tk.Text(self, height=8, state="disabled", wrap="word")
        self.log.pack(fill="both", expand=True, padx=20, pady=(0, 15))
        self.refresh_ports()
        self.after(150, self.drain)
        self.protocol("WM_DELETE_WINDOW", self.close)

    def close(self):
        if not self.busy:
            self.destroy()

    def refresh_ports(self):
        names = [f"{p.device} — {p.description}" for p in list_ports.comports()]
        self.ports["values"] = names
        if names:
            self.ports.current(0)
        else:
            self.port.set("")
            self.status.set("COM-порт не найден. Проверьте USB-кабель и драйвер USB–UART.")

    def begin(self):
        if self.busy:
            return
        device = self.port.get().split(" — ", 1)[0]
        if not device:
            messagebox.showerror("Нет порта", "Выберите COM-порт ESP32.")
            return
        runner = resource("esptool-runner.exe")
        if not runner.is_file():
            messagebox.showerror("Нет загрузчика", "Распакуйте весь архив заново.")
            return
        full = self.full.get()
        self.busy = True
        for widget in (self.start, self.refresh, self.mode):
            widget.configure(state="disabled")
        self.ports.configure(state="disabled")
        self.progress.configure(mode="indeterminate", value=0)
        self.progress.start(12)
        self.status.set("Загружаю и проверяю файлы с GitHub…")
        threading.Thread(target=self.worker, args=(runner, device, full), daemon=True).start()

    def worker(self, runner, device, full):
        try:
            with tempfile.TemporaryDirectory(prefix="anenji485-") as temp:
                version, files = download_images(Path(temp), full)
                self.messages.put(("status", f"Версия {version}. Записываю ESP32…"))
                args = [str(runner), "--chip", "esp32", "--port", device, "--baud", "460800",
                        "--before", "default_reset", "--after", "hard_reset", "write_flash",
                        "--flash_mode", "dio", "--flash_freq", "40m", "--flash_size", "detect", *files]
                env = os.environ.copy()
                env["PYTHONIOENCODING"] = "utf-8"
                proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        text=True, encoding="utf-8", errors="replace", env=env)
                assert proc.stdout is not None
                for line in proc.stdout:
                    self.messages.put(("line", line.rstrip()))
                if proc.wait():
                    raise RuntimeError("Загрузчик вернул ошибку. Проверьте COM-порт и повторите.")
            self.messages.put(("done", f"Версия {version} записана."))
        except Exception as exc:
            self.messages.put(("error", str(exc)))

    def drain(self):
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
                else:
                    self.busy = False
                    self.progress.stop()
                    self.progress.configure(mode="determinate", maximum=100, value=100 if kind == "done" else 0)
                    for widget in (self.start, self.refresh, self.mode):
                        widget.configure(state="normal")
                    self.ports.configure(state="readonly")
                    self.status.set(value)
                    if kind == "done":
                        messagebox.showinfo("Готово", value + " Можно отключить USB.")
                    else:
                        messagebox.showerror("Ошибка", value)
        except queue.Empty:
            pass
        self.after(150, self.drain)


if __name__ == "__main__":
    Updater().mainloop()
