import sys
from PyQt6.QtWidgets import QApplication
from ControlPanel import ControlPanel

def main():
    app = QApplication(sys.argv)
    panel = ControlPanel()
    panel.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
