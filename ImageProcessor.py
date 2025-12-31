import os
import numpy as np
from PIL import Image

class ImageProcessor:
    @staticmethod
    def remove_background_and_get_dimensions(image_path):
        """
        Uses rembg AI to remove background and get wheel dimensions.
        Returns (width, height) or (0, 0) on failure.
        """
        try:
            from rembg import remove
            
            # Load image
            with open(image_path, 'rb') as f:
                input_data = f.read()
            
            # Remove background using AI
            output_data = remove(input_data)
            
            # Convert to PIL Image
            from io import BytesIO
            img = Image.open(BytesIO(output_data)).convert("RGBA")
            data = np.array(img)
            
            # Find bounding box of non-transparent pixels
            alpha = data[:, :, 3]
            coords = np.argwhere(alpha > 0)
            
            if len(coords) == 0:
                return 0, 0
            
            y0, x0 = coords.min(axis=0)
            y1, x1 = coords.max(axis=0) + 1
            
            width = x1 - x0
            height = y1 - y0
            
            return width, height
            
        except ImportError:
            print("rembg library not installed. Install with: pip install rembg")
            return 0, 0
        except Exception as e:
            print(f"AI Background Removal Error: {e}")
            return 0, 0
    
    @staticmethod
    def get_wheel_dimensions_simple(image_path):
        """
        Simple dimension detection for PNG with alpha channel.
        Returns (width, height) or (0, 0) on failure.
        """
        if not os.path.exists(image_path):
            return 0, 0

        try:
            img = Image.open(image_path).convert("RGBA")
            data = np.array(img)
            
            # Check if has transparency
            alpha = data[:, :, 3]
            has_transparency = not np.all(alpha == 255)
            
            if has_transparency:
                # Use alpha channel for PNG
                coords = np.argwhere(alpha > 0)
                if len(coords) == 0:
                    return 0, 0
                y0, x0 = coords.min(axis=0)
                y1, x1 = coords.max(axis=0) + 1
                width = x1 - x0
                height = y1 - y0
                return width, height
            else:
                # For JPEG, return full dimensions
                return img.width, img.height
                
        except Exception as e:
            print(f"Dimension Detection Error: {e}")
            return 0, 0
