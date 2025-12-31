import os
import ctypes
import json
import sys
from PyQt6.QtWidgets import QWidget, QApplication
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtNetwork import QUdpSocket, QHostAddress
from PyQt6.QtGui import QIcon, QColor

from shared_config import UDP_IP, UDP_PORT, UDP_PORT_PANEL, DEFAULT_SETTINGS

class BaseOverlay(QWidget):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("PRacingLab Overlay")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Window |
            Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        
        # Internal State
        self.angle = 0
        self.steeringAngle = DEFAULT_SETTINGS["steeringAngle"]
        self.rectWidth = DEFAULT_SETTINGS["rectWidth"]
        self.rectHeight = DEFAULT_SETTINGS["rectHeight"]
        self.antialiasing = DEFAULT_SETTINGS["antialiasing"]
        self.opacity = DEFAULT_SETTINGS["opacity"]
        self.imageOpacity = DEFAULT_SETTINGS["imageOpacity"]
        self.colorOpacity = DEFAULT_SETTINGS["colorOpacity"]
        self.offsetX = DEFAULT_SETTINGS["offsetX"]
        self.offsetY = DEFAULT_SETTINGS["offsetY"]
        self.color = QColor(DEFAULT_SETTINGS["colorR"], DEFAULT_SETTINGS["colorG"], DEFAULT_SETTINGS["colorB"])

        self.resize(1000, 1000)
        self.centerOnScreen()

        # IPC Receiver (From Panel)
        self.udp_socket = QUdpSocket(self)
        if not self.udp_socket.bind(QHostAddress.SpecialAddress.LocalHost, UDP_PORT):
            print(f"[Overlay] FATAL: Cannot bind to port {UDP_PORT}. Is another overlay running?")
            QTimer.singleShot(0, lambda: QApplication.quit())
            return
        self.udp_socket.readyRead.connect(self.read_datagrams)

        # IPC Sender (To Panel)
        self.status_socket = QUdpSocket(self)
        
        # Status & Watchdog Timers
        self.status_timer = QTimer(self)
        self.status_timer.timeout.connect(self.send_status)
        self.status_timer.start(500)

        self.initial_ppid = os.getppid()
        self.watchdog_timer = QTimer(self)
        self.watchdog_timer.timeout.connect(self.check_parent)
        self.watchdog_timer.start(2000)

        basedir = os.path.dirname(__file__)
        icon_path = os.path.join(basedir, "icon.ico")
        self.setWindowIcon(QIcon(icon_path))
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("pracinglab.steeringwheel.v1")

    def check_parent(self):
        if os.getppid() != self.initial_ppid:
            print("[Overlay] Parent process lost. Shutting down...")
            QApplication.quit()

    def send_status(self):
        try:
            status = {
                "minimized": self.isMinimized(),
                "visible": self.isVisible()
            }
            self.status_socket.writeDatagram(json.dumps(status).encode(), QHostAddress("127.0.0.1"), UDP_PORT_PANEL)
        except:
            pass

    def read_datagrams(self):
        while self.udp_socket.hasPendingDatagrams():
            data_bytes, _, _ = self.udp_socket.readDatagram(self.udp_socket.pendingDatagramSize())
            try:
                data = json.loads(data_bytes.decode())
                
                if "command" in data:
                    cmd = data["command"]
                    self.handle_command(cmd)

                if "angle" in data:
                    self.angle = data["angle"]
                if "rectWidth" in data:
                    self.rectWidth = data["rectWidth"]
                if "rectHeight" in data:
                    self.rectHeight = data["rectHeight"]
                if "steeringAngle" in data:
                    self.steeringAngle = data["steeringAngle"]
                if "antialiasing" in data:
                    self.antialiasing = data["antialiasing"]
                if "color" in data:
                    self.color = QColor(*data["color"])
                if "offsetX" in data:
                    self.offsetX = data["offsetX"]
                if "offsetY" in data:
                    self.offsetY = data["offsetY"]
                if "opacity" in data:
                    self.opacity = data["opacity"]
                if "imageOpacity" in data:
                    self.imageOpacity = data["imageOpacity"]
                if "colorOpacity" in data:
                    self.colorOpacity = data["colorOpacity"]
                if "pivotX" in data:
                    self.pivotX = data["pivotX"]
                if "pivotY" in data:
                    self.pivotY = data["pivotY"]
                
                self.centerOnScreen() # Re-center with potential new offsets
                self.update()
            except Exception as e:
                print(f"Overlay IPC Error: {e}")

    def handle_command(self, cmd):
        if cmd == "minimize":
            self.showMinimized()
        elif cmd == "restore":
            self.setWindowState(Qt.WindowState.WindowNoState)
            self.showNormal()
            self.activateWindow()
            self.raise_()
        elif cmd == "toggle_visibility":
            if self.isMinimized():
                self.setWindowState(Qt.WindowState.WindowNoState)
                self.showNormal()
                self.activateWindow()
            else:
                self.showMinimized()

    def centerOnScreen(self):
        screen = QApplication.primaryScreen().availableGeometry()
        x = (screen.width() - self.width()) // 2 + self.offsetX
        y = (screen.height() - self.height()) // 2 + self.offsetY
        self.move(x, y)

    def paintEvent(self, event):
        # To be implemented by subclasses
        pass
