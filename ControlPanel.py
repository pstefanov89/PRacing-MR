import os
import ctypes
import pygame
import json
import sys
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QApplication, QTextEdit, 
                             QSplitter, QLabel, QHBoxLayout, QTabWidget)
from PyQt6.QtCore import Qt, QTimer, QProcess
from PyQt6.QtGui import QIcon, QFont, QColor, QKeyEvent

from shared_config import UDP_PORT, STYLES, DEFAULT_SETTINGS
from SettingsManager import SettingsManager
from IPCManager import IPCManager
from Tabs.MainTab import MainTab
from Tabs.ColorsTab import ColorsTab
from Tabs.SteeringTab import SteeringTab
from Tabs.BindingsTab import BindingsTab

# Global hotkey support
try:
    import keyboard
    KEYBOARD_AVAILABLE = True
except ImportError:
    KEYBOARD_AVAILABLE = False
    print("Warning: 'keyboard' module not available. Global hotkeys disabled.")

class ControlPanel(QWidget):
    def __init__(self):
        self._settings_dirty = False
        self._capturing_binding = None
        super().__init__()
        self.setWindowTitle("PRacingLab ControlPanel")
        self.setMinimumWidth(450)
        self.setMinimumHeight(750)

        self.basedir = os.path.dirname(os.path.abspath(__file__))
        self.settings_manager = SettingsManager()
        self.ipc_manager = IPCManager()
        self.ipc_manager.status_received.connect(self.read_status)

        self.overlay_process = QProcess(self)
        self.overlay_process.stateChanged.connect(self.update_toggle_button)
        self.overlay_process.readyReadStandardError.connect(self.read_process_stderr)
        self.overlay_process.readyReadStandardOutput.connect(self.read_process_stdout)

        self.aspect_ratio = 1.0
        self._pending_restart = False
        self._is_loading = False
        self.overlay_is_minimized = False

        icon_path = os.path.join(self.basedir, "icon.ico")
        self.setWindowIcon(QIcon(icon_path))
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("pracinglab.controlpanel.v3")

        self.init_ui()
        self.index_images()
        self.load_settings()
        self.update_ratio()

        # Pygame Init for Joystick
        pygame.display.init()
        pygame.joystick.init()
        self.joystick = None
        self.init_joystick()

        self.joy_timer = QTimer()
        self.joy_timer.timeout.connect(self.process_joystick)
        self.joy_timer.start(16)

        # Allow keyboard event capturing
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        
        # Global hotkey registration
        self._global_hotkeys_registered = False
        if KEYBOARD_AVAILABLE:
            QTimer.singleShot(1000, self.register_global_hotkeys)
        # Also update pivot controls on style change
        self.main_tab.styleCombo.currentTextChanged.connect(self.update_pivot_enabled)
        self.update_pivot_enabled()

    def init_ui(self):
        main_layout = QVBoxLayout(self)

        self.splitter = QSplitter(Qt.Orientation.Vertical)
        main_layout.addWidget(self.splitter)

        # Tabs
        self.tabs_widget = QTabWidget()
        self.main_tab = MainTab(self)
        self.colors_tab = ColorsTab(self)
        self.steering_tab = SteeringTab(self)
        self.bindings_tab = BindingsTab(self)
        
        self.tabs_widget.addTab(self.main_tab, "Main")
        self.tabs_widget.addTab(self.colors_tab, "Appearance")
        self.tabs_widget.addTab(self.steering_tab, "Steering Wheel")
        self.tabs_widget.addTab(self.bindings_tab, "Button Assignments")
        self.splitter.addWidget(self.tabs_widget)

        # Console
        console_widget = QWidget()
        console_layout = QVBoxLayout(console_widget)
        console_layout.setContentsMargins(0, 5, 0, 0)
        console_layout.addWidget(QLabel("Status Console:"))
        
        self.logConsole = QTextEdit()
        self.logConsole.setReadOnly(True)
        self.logConsole.setFont(QFont("Consolas", 10))
        console_layout.addWidget(self.logConsole)
        self.splitter.addWidget(console_widget)
        
        self.splitter.setSizes([550, 200])

        # Core Signals
        self.main_tab.toggleProcBtn.clicked.connect(self.toggle_process)
        self.main_tab.toggleVisBtn.clicked.connect(lambda: self.ipc_manager.send_command("toggle_visibility"))
        self.main_tab.styleCombo.currentTextChanged.connect(self.on_style_changed)
        self.main_tab.imageCombo.currentTextChanged.connect(self.on_image_changed)
        self.main_tab.saveBtn.clicked.connect(self.save_main_settings)
        self.main_tab.resetBtn.clicked.connect(self.reset_main_defaults)
        self.main_tab.autoSizeBtn.clicked.connect(self.auto_size_from_wheel)
        self.steering_tab.deviceCombo.currentIndexChanged.connect(self.on_joystick_selected)
        self.steering_tab.saveBtn.clicked.connect(self.save_steering_settings)
        self.steering_tab.resetBtn.clicked.connect(self.reset_steering_defaults)
        self.colors_tab.saveBtn.clicked.connect(self.save_colors_settings)
        self.colors_tab.resetBtn.clicked.connect(self.reset_colors_defaults)
        self.bindings_tab.saveBtn.clicked.connect(self.save_bindings_settings)
        self.bindings_tab.resetBtn.clicked.connect(self.reset_bindings_defaults)


    def register_global_hotkeys(self):
        """Register global hotkeys using keyboard library with Ctrl+Alt modifier"""
        if not KEYBOARD_AVAILABLE or self._global_hotkeys_registered:
            return
        
        try:
            for action, bound_val in self.bindings.items():
                if bound_val and str(bound_val).startswith("KEY_"):
                    key_name = str(bound_val).replace("KEY_", "").lower()
                    # Register with Ctrl+Alt modifier for safety
                    hotkey_combo = f"ctrl+alt+{key_name}"
                    keyboard.add_hotkey(hotkey_combo, lambda a=action: self.execute_action(a), suppress=True)
            
            self._global_hotkeys_registered = True
            self.append_log("Global hotkeys registered (Ctrl+Alt+Key)")
        except Exception as e:
            self.append_log(f"Failed to register global hotkeys: {e}")

    def unregister_global_hotkeys(self):
        """Unregister all global hotkeys"""
        if KEYBOARD_AVAILABLE and self._global_hotkeys_registered:
            try:
                keyboard.unhook_all()
                self._global_hotkeys_registered = False
            except:
                pass

    def keyPressEvent(self, event: QKeyEvent):
        if self._capturing_binding:
            if event.key() == Qt.Key.Key_Escape:
                self.append_log("Capture cancelled.")
                self.cancel_capture()
                return
            key_name = event.text().upper() or Qt.Key(event.key()).name
            self.set_binding(self._capturing_binding, f"KEY_{key_name}")
            self._capturing_binding = None
            return
        
        super().keyPressEvent(event)

    def auto_size_from_wheel(self):
        """Auto-sizing: detects wheel dimensions and updates UI with feedback."""
        btn = self.main_tab.autoSizeBtn
        btn.setEnabled(False)
        old_text = btn.text()
        btn.setText("WORKING...")
        self.append_log("Auto-size started...")

        QApplication.processEvents()  # Force UI update

        filename = self.main_tab.imageCombo.currentText()
        if not filename:
            self.append_log("No image selected")
            btn.setText(old_text)
            btn.setEnabled(True)
            return

        from ImageProcessor import ImageProcessor
        img_path = os.path.join(self.basedir, "img", filename)

        if not os.path.exists(img_path):
            self.append_log(f"Image not found: {filename}")
            btn.setText(old_text)
            btn.setEnabled(True)
            return

        self.append_log("Detecting wheel dimensions...")

        width, height = ImageProcessor.get_wheel_dimensions_simple(img_path)

        if width > 0 and height > 0:
            max_dim = max(width, height)
            if max_dim > 1000:
                scale_factor = 1000 / max_dim
                width = int(width * scale_factor)
                height = int(height * scale_factor)
                self.append_log(f"Scaled down by {scale_factor:.2f}x to fit")
            self._is_loading = True
            self.main_tab.widthSlider.setValue(width)
            self.main_tab.heightSlider.setValue(height)
            self._is_loading = False
            self.on_value_changed()
            self.append_log(f"✓ Auto-sized to {width}x{height}")
        else:
            self.append_log("✗ Failed to detect wheel dimensions")

        btn.setText(old_text)
        btn.setEnabled(True)
        self.append_log("Auto-size finished.")

    def init_joystick(self):
        count = pygame.joystick.get_count()
        self.steering_tab.deviceCombo.blockSignals(True)
        self.steering_tab.deviceCombo.clear()
        if count > 0:
            for i in range(count):
                j = pygame.joystick.Joystick(i); self.steering_tab.deviceCombo.addItem(f"{i}: {j.get_name()}")
            self.joystick = pygame.joystick.Joystick(0); self.joystick.init()
        else:
            self.steering_tab.deviceCombo.addItem("No Device Detected")
        self.steering_tab.deviceCombo.blockSignals(False)

    def on_joystick_selected(self, index):
        if index < 0 or index >= pygame.joystick.get_count(): return
        if self.joystick: self.joystick.quit()
        self.joystick = pygame.joystick.Joystick(index); self.joystick.init()
    def update_pivot_enabled(self):
        style = self.main_tab.styleCombo.currentText()
        is_image = (style == "Image")
        self.steering_tab.pivotXSpin.setEnabled(is_image)
        self.steering_tab.pivotYSpin.setEnabled(is_image)

    def on_style_changed(self, new_style):
        if self._is_loading: return
        # Save current settings to the OLD style group before switching
        old_style = self.settings_manager.get_value("selectedStyle") or "Rectangle"
        self.save_settings_for_style(old_style)
        # Now update to new style
        self.settings_manager.set_value("selectedStyle", new_style)
        self.main_tab.update_image_ui_visibility()
        self.load_settings()
        if self.overlay_process.state() == QProcess.ProcessState.Running:
            self._pending_restart = True; self.stop_overlay_async()

    def on_image_changed(self, filename):
        if self._is_loading:
            return
        # Mark as dirty, but do not autosave
        self._settings_dirty = True
        self.main_tab.saveBtn.setEnabled(True)
        if self.overlay_process.state() == QProcess.ProcessState.Running:
            self._pending_restart = True
            self.stop_overlay_async()

    def index_images(self):
        self.main_tab.imageCombo.blockSignals(True)
        self.main_tab.imageCombo.clear()
        
        # Use img subfolder
        img_dir = os.path.join(self.basedir, "img")
        if not os.path.exists(img_dir):
            os.makedirs(img_dir)
            self.append_log("Created 'img' folder for images")
        
        if os.path.exists(img_dir):
            files = [f for f in os.listdir(img_dir) if f.lower().endswith((".png", ".jpg", ".jpeg"))]
            self.main_tab.imageCombo.addItems(files)
        
        self.main_tab.imageCombo.blockSignals(False)

    def updateWidth(self, val):
        self.main_tab.widthLabel.setText(f"Width: {val}px")
        if self.main_tab.lockAspectCheck.isChecked():
            new_h = int(val / self.aspect_ratio)
            self.main_tab.heightSlider.blockSignals(True); self.main_tab.heightSlider.setValue(new_h)
            self.main_tab.heightLabel.setText(f"Height: {new_h}px"); self.main_tab.heightSlider.blockSignals(False)
        self.on_value_changed()

    def updateHeight(self, val):
        self.main_tab.heightLabel.setText(f"Height: {val}px")
        if self.main_tab.lockAspectCheck.isChecked():
            new_w = int(val * self.aspect_ratio)
            self.main_tab.widthSlider.blockSignals(True); self.main_tab.widthSlider.setValue(new_w)
            self.main_tab.widthLabel.setText(f"Width: {new_w}px"); self.main_tab.widthSlider.blockSignals(False)
        self.on_value_changed()

    def update_ratio(self):
        w = self.main_tab.widthSlider.value(); h = self.main_tab.heightSlider.value()
        self.aspect_ratio = w / h if h != 0 else 1.0

    def on_value_changed(self):
        if self._is_loading:
            return
        if not self.main_tab.lockAspectCheck.isChecked():
            self.update_ratio()
        self.send_settings()
        # Mark as dirty for manual save - enable all save buttons
        self._settings_dirty = True
        self.main_tab.saveBtn.setEnabled(True)
        self.steering_tab.saveBtn.setEnabled(True)
        self.colors_tab.saveBtn.setEnabled(True)

    def send_settings(self):
        color = self.colors_tab.colorPicker.color()
        style = self.main_tab.styleCombo.currentText()
        if style == "Image":
            blend = self.main_tab.blendSlider.value(); color_opacity = blend; image_opacity = 100 - blend; master_opacity = 100 
        else:
            master_opacity = 100; color_opacity = 100; image_opacity = 0
            
        data = {
            "steeringAngle": self.steering_tab.degreeSlider.value(),
            "rectWidth": self.main_tab.widthSlider.value(),
            "rectHeight": self.main_tab.heightSlider.value(),
            "fps": self.main_tab.fpsSlider.value(),
            "antialiasing": self.main_tab.аntialiasingCheck.isChecked(),
            "color": [color.red(), color.green(), color.blue()],
            "opacity": master_opacity, "imageOpacity": image_opacity, "colorOpacity": color_opacity,
            "offsetX": self.main_tab.offsetXSpin.value(), "offsetY": self.main_tab.offsetYSpin.value(),
            "pivotX": self.steering_tab.pivotXSpin.value(), "pivotY": self.steering_tab.pivotYSpin.value()
        }
        self.ipc_manager.send_settings(data)

    def process_joystick(self):
        pygame.event.pump()
        for event in pygame.event.get():
            if self._capturing_binding:
                if event.type == pygame.JOYBUTTONDOWN:
                    self.set_binding(self._capturing_binding, f"JOY_{event.button}")
                    self._capturing_binding = None
                    return
            if event.type == pygame.JOYBUTTONDOWN:
                self.check_trigger(f"JOY_{event.button}")

        if self.joystick:
            axisVal = self.joystick.get_axis(0)
            angle = axisVal * (self.steering_tab.degreeSlider.value() / 2)
            self.ipc_manager.send_settings({"angle": angle})

    def start_capture(self, action):
        self._capturing_binding = action
        btn = getattr(self.bindings_tab, f"{action}Btn", None)
        if btn: btn.setText("WAITING...")
        self.append_log(f"Waiting for input (Key/Joy) for '{action}'...")

    def cancel_capture(self):
        if self._capturing_binding:
            btn = getattr(self.bindings_tab, f"{self._capturing_binding}Btn", None)
            if btn: btn.setText("BIND")
            self._capturing_binding = None

    def format_binding_text(self, value):
        """Format binding value for display in UI"""
        # Treat both int -1 and string '-1' (with possible whitespace) as Not Set
        if value is None:
            return "Not Set"
        if isinstance(value, str) and value.strip() == "-1":
            return "Not Set"
        if value == -1:
            return "Not Set"
        elif isinstance(value, str) and value.startswith("KEY_"):
            return value.replace("KEY_", "Key: ")
        elif isinstance(value, str) and value.startswith("JOY_"):
            return value.replace("JOY_", "Button ")
        else:
            return f"Button {value}"

    def set_binding(self, action, identifier):
        self.bindings[action] = identifier
        label = getattr(self.bindings_tab, f"{action}Label", None)
        if label: label.setText(self.format_binding_text(identifier))
        btn = getattr(self.bindings_tab, f"{action}Btn", None)
        if btn: btn.setText("BIND")
        self._settings_dirty = True
        self.bindings_tab.saveBtn.setEnabled(True)
        self.append_log(f"Bound '{action}' to {identifier}")
        # Re-register global hotkeys
        self.unregister_global_hotkeys()
        QTimer.singleShot(500, self.register_global_hotkeys)

    def clear_binding(self, action):
        self.bindings[action] = -1
        label = getattr(self.bindings_tab, f"{action}Label", None)
        if label: label.setText(self.format_binding_text(-1))
        self._settings_dirty = True
        self.bindings_tab.saveBtn.setEnabled(True)
        self.append_log(f"Cleared binding for '{action}'")
        # Re-register global hotkeys
        self.unregister_global_hotkeys()
        QTimer.singleShot(500, self.register_global_hotkeys)

    def check_trigger(self, identifier):
        for action, bound_val in self.bindings.items():
            if str(bound_val) == str(identifier): self.execute_action(action)

    def execute_action(self, action):
        if action == "toggleVisibility": self.ipc_manager.send_command("toggle_visibility")
        elif action == "moveUp": self.update_offset(0, -5)
        elif action == "moveDown": self.update_offset(0, 5)
        elif action == "moveLeft": self.update_offset(-5, 0)
        elif action == "moveRight": self.update_offset(5, 0)
        elif action == "recenter": self.recenter_overlay()

    def recenter_overlay(self):
        self.main_tab.offsetXSpin.setValue(0)
        self.main_tab.offsetYSpin.setValue(0)
        self.append_log("Overlay recentered.")

    def update_offset(self, dx, dy):
        self.main_tab.offsetXSpin.setValue(self.main_tab.offsetXSpin.value() + dx)
        self.main_tab.offsetYSpin.setValue(self.main_tab.offsetYSpin.value() + dy)

    def load_settings(self):
        self._is_loading = True
        sm = self.settings_manager; style = sm.get_value("selectedStyle") or "Rectangle"
        self.main_tab.styleCombo.setCurrentText(style)
        self.main_tab.imageCombo.setCurrentText(sm.get_value("selectedImage") or "")
        self.steering_tab.degreeSlider.setValue(int(sm.get_value("steeringAngle") or 1080))
        self.main_tab.fpsSlider.setValue(int(sm.get_value("fps") or 60))
        self.main_tab.аntialiasingCheck.setChecked(sm.get_value("antialiasing", type=bool))
        self.main_tab.lockAspectCheck.setChecked(sm.get_value("lockAspectRatio", type=bool))
        self.bindings = DEFAULT_SETTINGS["bindings"].copy()
        sm.begin_group("Bindings")
        for action in self.bindings:
            val = sm.get_value(action); self.bindings[action] = val if val is not None else self.bindings[action]
            lbl = getattr(self.bindings_tab, f"{action}Label", None); 
            if lbl: lbl.setText(self.format_binding_text(self.bindings[action]))
        sm.end_group()
        sm.begin_group(style)
        self.main_tab.widthSlider.setValue(int(sm.get_value("rectWidth") or 200))
        self.main_tab.heightSlider.setValue(int(sm.get_value("rectHeight") or 200))
        self.main_tab.blendSlider.setValue(int(sm.get_value("blend") or 0))
        self.main_tab.offsetXSpin.setValue(int(sm.get_value("offsetX") or 0))
        self.main_tab.offsetYSpin.setValue(int(sm.get_value("offsetY") or 0))
        self.steering_tab.pivotXSpin.setValue(int(sm.get_value("pivotX") or 0))
        self.steering_tab.pivotYSpin.setValue(int(sm.get_value("pivotY") or 0))
        color_r = int(sm.get_value("colorR") or 128); color_g = int(sm.get_value("colorG") or 0); color_b = int(sm.get_value("colorB") or 128)
        self.colors_tab.colorPicker.set_color(QColor(color_r, color_g, color_b))
        sm.end_group()
        self.main_tab.update_image_ui_visibility(); self.update_ratio(); self._is_loading = False

    def save_settings_for_style(self, style):
        """Save current UI values to a specific style group"""
        sm = self.settings_manager
        sm.begin_group(style)
        sm.set_value("rectWidth", self.main_tab.widthSlider.value())
        sm.set_value("rectHeight", self.main_tab.heightSlider.value())
        sm.set_value("blend", self.main_tab.blendSlider.value())
        sm.set_value("offsetX", self.main_tab.offsetXSpin.value())
        sm.set_value("offsetY", self.main_tab.offsetYSpin.value())
        sm.set_value("pivotX", self.steering_tab.pivotXSpin.value())
        sm.set_value("pivotY", self.steering_tab.pivotYSpin.value())
        color = self.colors_tab.colorPicker.color()
        sm.set_value("colorR", color.red())
        sm.set_value("colorG", color.green())
        sm.set_value("colorB", color.blue())
        sm.end_group()
        sm.sync()

    def save_settings(self):
        if self._is_loading:
            return
        sm = self.settings_manager
        style = self.main_tab.styleCombo.currentText()
        sm.set_value("selectedStyle", style)
        sm.set_value("selectedImage", self.main_tab.imageCombo.currentText())
        sm.set_value("steeringAngle", self.steering_tab.degreeSlider.value())
        sm.set_value("fps", self.main_tab.fpsSlider.value())
        sm.set_value("antialiasing", self.main_tab.аntialiasingCheck.isChecked())
        sm.set_value("lockAspectRatio", self.main_tab.lockAspectCheck.isChecked())
        sm.begin_group("Bindings")
        for action, val in self.bindings.items():
            sm.set_value(action, val)
        sm.end_group()
        sm.begin_group(style)
        sm.set_value("rectWidth", self.main_tab.widthSlider.value())
        sm.set_value("rectHeight", self.main_tab.heightSlider.value())
        sm.set_value("blend", self.main_tab.blendSlider.value())
        sm.set_value("offsetX", self.main_tab.offsetXSpin.value())
        sm.set_value("offsetY", self.main_tab.offsetYSpin.value())
        sm.set_value("pivotX", self.steering_tab.pivotXSpin.value())
        sm.set_value("pivotY", self.steering_tab.pivotYSpin.value())
        color = self.colors_tab.colorPicker.color()
        sm.set_value("colorR", color.red())
        sm.set_value("colorG", color.green())
        sm.set_value("colorB", color.blue())
        sm.end_group()
        sm.sync()
        # After saving, mark as not dirty and disable all save buttons
        self._settings_dirty = False
        self.main_tab.saveBtn.setEnabled(False)
        self.steering_tab.saveBtn.setEnabled(False)
        self.colors_tab.saveBtn.setEnabled(False)
        self.bindings_tab.saveBtn.setEnabled(False)
        self.append_log("✓ All settings saved.")

    def save_main_settings(self):
        if self._is_loading:
            return
        sm = self.settings_manager
        style = self.main_tab.styleCombo.currentText()
        sm.set_value("selectedStyle", style)
        sm.set_value("selectedImage", self.main_tab.imageCombo.currentText())
        sm.set_value("fps", self.main_tab.fpsSlider.value())
        sm.set_value("antialiasing", self.main_tab.аntialiasingCheck.isChecked())
        sm.set_value("lockAspectRatio", self.main_tab.lockAspectCheck.isChecked())
        sm.begin_group(style)
        sm.set_value("rectWidth", self.main_tab.widthSlider.value())
        sm.set_value("rectHeight", self.main_tab.heightSlider.value())
        sm.set_value("blend", self.main_tab.blendSlider.value())
        sm.set_value("offsetX", self.main_tab.offsetXSpin.value())
        sm.set_value("offsetY", self.main_tab.offsetYSpin.value())
        sm.end_group()
        sm.sync()
        self.main_tab.saveBtn.setEnabled(False)
        self.append_log("✓ Main settings saved.")

    def save_steering_settings(self):
        if self._is_loading:
            return
        sm = self.settings_manager
        style = self.main_tab.styleCombo.currentText()
        sm.set_value("steeringAngle", self.steering_tab.degreeSlider.value())
        sm.begin_group(style)
        sm.set_value("pivotX", self.steering_tab.pivotXSpin.value())
        sm.set_value("pivotY", self.steering_tab.pivotYSpin.value())
        sm.end_group()
        sm.sync()
        self.steering_tab.saveBtn.setEnabled(False)
        self.append_log("✓ Steering settings saved.")

    def save_colors_settings(self):
        if self._is_loading:
            return
        sm = self.settings_manager
        style = self.main_tab.styleCombo.currentText()
        sm.begin_group(style)
        color = self.colors_tab.colorPicker.color()
        sm.set_value("colorR", color.red())
        sm.set_value("colorG", color.green())
        sm.set_value("colorB", color.blue())
        sm.end_group()
        sm.sync()
        self.colors_tab.saveBtn.setEnabled(False)
        self.append_log("✓ Color settings saved.")

    def save_bindings_settings(self):
        if self._is_loading:
            return
        sm = self.settings_manager
        sm.begin_group("Bindings")
        for action, val in self.bindings.items():
            sm.set_value(action, val)
        sm.end_group()
        sm.sync()
        self.bindings_tab.saveBtn.setEnabled(False)
        self.append_log("✓ Bindings saved.")

    def reset_main_defaults(self):
        self._is_loading = True
        d = DEFAULT_SETTINGS
        self.main_tab.fpsSlider.setValue(d["fps"])
        self.main_tab.widthSlider.setValue(d["rectWidth"])
        self.main_tab.heightSlider.setValue(d["rectHeight"])
        self.main_tab.аntialiasingCheck.setChecked(d["antialiasing"])
        self.main_tab.lockAspectCheck.setChecked(d["lockAspectRatio"])
        self.main_tab.blendSlider.setValue(0)
        self.main_tab.offsetXSpin.setValue(d["offsetX"])
        self.main_tab.offsetYSpin.setValue(d["offsetY"])
        self.update_ratio()
        self._is_loading = False
        self.on_value_changed()
        self.append_log("✓ Main settings reset to defaults.")

    def reset_steering_defaults(self):
        self._is_loading = True
        d = DEFAULT_SETTINGS
        self.steering_tab.degreeSlider.setValue(d["steeringAngle"])
        self.steering_tab.pivotXSpin.setValue(0)
        self.steering_tab.pivotYSpin.setValue(0)
        self._is_loading = False
        self.on_value_changed()
        self.append_log("✓ Steering settings reset to defaults.")

    def reset_colors_defaults(self):
        self._is_loading = True
        d = DEFAULT_SETTINGS
        self.colors_tab.colorPicker.set_color(QColor(d["colorR"], d["colorG"], d["colorB"]))
        self._is_loading = False
        self.on_value_changed()
        self.append_log("✓ Color settings reset to defaults.")

    def reset_bindings_defaults(self):
        self._is_loading = True
        d = DEFAULT_SETTINGS
        self.bindings = d["bindings"].copy()
        for action in self.bindings:
            lbl = getattr(self.bindings_tab, f"{action}Label", None)
            if lbl:
                lbl.setText(self.format_binding_text(self.bindings[action]))
        self._is_loading = False
        self._settings_dirty = True
        self.bindings_tab.saveBtn.setEnabled(True)
        self.append_log("✓ Bindings reset to defaults.")
        # Re-register global hotkeys
        self.unregister_global_hotkeys()
        QTimer.singleShot(500, self.register_global_hotkeys)

    def append_log(self, message):
        self.logConsole.append(message); self.logConsole.verticalScrollBar().setValue(self.logConsole.verticalScrollBar().maximum())

    def read_status(self, data):
        is_min = data.get("minimized", False); visible = data.get("visible", True)
        self.overlay_is_minimized = is_min or not visible
        self.main_tab.toggleVisBtn.setText("RESTORE" if self.overlay_is_minimized else "HIDE")
        self.main_tab.toggleVisBtn.setEnabled(True)

    def toggle_process(self):
        if self.overlay_process.state() == QProcess.ProcessState.NotRunning: self.start_overlay()
        else: self.stop_overlay_async()

    def update_toggle_button(self, state):
        if state == QProcess.ProcessState.Running:
            self.main_tab.toggleProcBtn.setText("STOP OVERLAY"); self.main_tab.toggleProcBtn.setStyleSheet("background-color: #c0392b; color: white; font-weight: bold; height: 35px;")
            self.main_tab.toggleVisBtn.setEnabled(True); QTimer.singleShot(500, self.send_settings)
        else:
            self.main_tab.toggleProcBtn.setText("START OVERLAY"); self.main_tab.toggleProcBtn.setStyleSheet("background-color: #27ae60; color: white; font-weight: bold; height: 35px;")
            self.main_tab.toggleVisBtn.setEnabled(False)
            if self._pending_restart: self._pending_restart = False; QTimer.singleShot(200, self.start_overlay)

    def start_overlay(self):
        script_path = os.path.join(self.basedir, "overlay_main.py")
        style = self.main_tab.styleCombo.currentText()
        args = [script_path, "--type", style]
        if style == "Image":
            img = self.main_tab.imageCombo.currentText()
            if img:
                args.extend(["--image", os.path.join(self.basedir, "img", img)])
        self.overlay_process.start(sys.executable, args)

    def stop_overlay_async(self):
        if self.overlay_process.state() != QProcess.ProcessState.NotRunning: self.overlay_process.terminate()

    def read_process_stderr(self):
        err = self.overlay_process.readAllStandardError().data().decode(); self.append_log(f"[Err] {err.strip()}")

    def read_process_stdout(self):
        out = self.overlay_process.readAllStandardOutput().data().decode(); self.append_log(f"[Out] {out.strip()}")

    def closeEvent(self, event):
        self.unregister_global_hotkeys()
        if self.overlay_process.state() != QProcess.ProcessState.NotRunning: self.overlay_process.kill()
        pygame.quit(); event.accept()

if __name__ == "__main__":
    app = QApplication(sys.argv); panel = ControlPanel(); panel.show(); sys.exit(app.exec())
