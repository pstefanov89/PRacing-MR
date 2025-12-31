import os
from PyQt6.QtCore import QSettings
from shared_config import DEFAULT_SETTINGS

class SettingsManager:
    def __init__(self, filename="settings.ini"):
        self.basedir = os.path.dirname(os.path.abspath(__file__))
        self.settings = QSettings(os.path.join(self.basedir, filename), QSettings.Format.IniFormat)

    def get_value(self, key, default_key=None, type=None):
        default = DEFAULT_SETTINGS.get(default_key or key)
        if type:
            return self.settings.value(key, default, type=type)
        return self.settings.value(key, default)

    def set_value(self, key, value):
        self.settings.setValue(key, value)

    def begin_group(self, name):
        self.settings.beginGroup(name)

    def end_group(self):
        self.settings.endGroup()

    def sync(self):
        self.settings.sync()
