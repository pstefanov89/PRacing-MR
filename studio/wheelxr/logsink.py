"""Приема логове от Quest приложението по UDP и ги записва във файл + stdout.

Протокол: един UDP датаграм = един или повече редове UTF-8 текст.
По желание JSON ред: {"level": "...", "msg": "..."}.
"""
from __future__ import annotations

import argparse
import socket
import sys
import threading
import time
from pathlib import Path

DEFAULT_PORT = 9777


class LogSink:
    def __init__(self, path, host="0.0.0.0", port=DEFAULT_PORT, echo=False):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.echo = echo
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind((host, port))
        self._sock.settimeout(0.2)
        self.port = self._sock.getsockname()[1]
        self._stop = threading.Event()
        self._thread = None
        self.count = 0

    def _run(self):
        with self.path.open("a", encoding="utf-8") as f:
            while not self._stop.is_set():
                try:
                    data, addr = self._sock.recvfrom(65535)
                except socket.timeout:
                    continue
                except OSError:
                    break
                text = data.decode("utf-8", errors="replace").rstrip("\r\n")
                for line in text.splitlines() or [""]:
                    stamped = f"{time.strftime('%H:%M:%S')} {addr[0]} {line}"
                    f.write(stamped + "\n")
                    f.flush()
                    self.count += 1
                    if self.echo:
                        print(stamped, flush=True)

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        self._sock.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description="WheelXR log receiver")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--out", default="logs/quest.log")
    args = ap.parse_args(argv)
    sink = LogSink(args.out, port=args.port, echo=True).start()
    print(f"Listening on UDP {sink.port}, writing to {args.out}. Ctrl+C to stop.", file=sys.stderr)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        sink.stop()


if __name__ == "__main__":
    main()
