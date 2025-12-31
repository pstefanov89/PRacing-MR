import json
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtNetwork import QUdpSocket, QHostAddress
from shared_config import UDP_IP, UDP_PORT, UDP_PORT_PANEL

class IPCManager(QObject):
    status_received = pyqtSignal(dict)

    def __init__(self):
        super().__init__()
        # Socket to send commands/settings to Overlay
        self.command_socket = QUdpSocket(self)
        
        # Socket to receive status from Overlay
        self.status_receiver = QUdpSocket(self)
        self.status_receiver.bind(QHostAddress.SpecialAddress.LocalHost, UDP_PORT_PANEL)
        self.status_receiver.readyRead.connect(self.read_status)

    def send_settings(self, data):
        json_data = json.dumps(data).encode()
        self.command_socket.writeDatagram(json_data, QHostAddress("127.0.0.1"), UDP_PORT)

    def send_command(self, command):
        data = {"command": command}
        self.send_settings(data)

    def read_status(self):
        while self.status_receiver.hasPendingDatagrams():
            data_bytes, _, _ = self.status_receiver.readDatagram(self.status_receiver.pendingDatagramSize())
            try:
                data = json.loads(data_bytes.decode())
                self.status_received.emit(data)
            except:
                pass
