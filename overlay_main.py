import sys
import argparse
from PyQt6.QtWidgets import QApplication

from RectOverlay import RectOverlay
from CircleOverlay import CircleOverlay
from ImageOverlay import ImageOverlay

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--type", type=str, default="Rectangle", choices=["Rectangle", "Circle", "Image"])
    parser.add_argument("--image", type=str, default="")
    args = parser.parse_args()

    app = QApplication(sys.argv)
    
    if args.type == "Circle":
        overlay = CircleOverlay()
    elif args.type == "Image":
        overlay = ImageOverlay(image_path=args.image)
    else:
        overlay = RectOverlay()
        
    overlay.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
