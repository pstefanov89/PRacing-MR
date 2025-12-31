# PRacing-MR

OpenXR Overlays for Sim Racing

## Project Overview

PRacing-MR is a Mixed Reality Python application designed for the Pico 4 headset. It leverages OpenXR (via pyopenxr) and OpenGL to create interactive overlays for sim racing applications. The project aims to provide an immersive racing experience by rendering real-time telemetry data and other useful information directly into the mixed reality environment.

### Key Technologies

- **OpenXR (pyopenxr)**: Cross-platform API for mixed reality and virtual reality devices
- **OpenGL (PyOpenGL)**: Graphics rendering library for creating 3D overlays
- **GLFW**: Window and input management for OpenGL
- **PyQt6**: Modern Qt GUI for Python
- **rembg**: AI background removal for cropping images
- **Nuitka**: Python compiler for creating distributable executables (DLL-based or single-file)
- **Pico 4**: Target mixed reality headset

### Features (Planned)

- Real-time telemetry overlay rendering
- OpenXR integration for Pico 4 headset
- Optimized OpenGL rendering pipeline
- Standalone executable generation using Nuitka

## Installation

### Prerequisites

- Anaconda or Miniconda installed
- Python 3.10 or higher
- Pico 4 headset with OpenXR runtime support

### Setup Steps

1. **Clone the repository**:
   ```bash
   git clone https://github.com/pstefanov89/PRacing-MR.git
   cd PRacing-MR
   ```

2. **Create Conda environment**:
   ```bash
   conda env create -f environment.yml
   ```

3. **Activate the environment**:
   ```bash
   conda activate pracing-mr
   ```

4. **Install extra dependencies (if needed):**
   ```bash
   pip install rembg PyQt6 pygame
   ```

5. **Verify installation**:
   ```bash
   python -c "import xr; import OpenGL.GL; import rembg; import PyQt6; print('All dependencies installed successfully!')"
   ```

### Alternative Installation (pip)

If you prefer using pip directly without Conda:

```bash
# Create a virtual environment
python -m venv venv

# Activate the virtual environment
# On Windows:
venv\Scripts\activate
# On Linux/Mac:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

## Build Instructions

### Running the Application

To run the application in development mode:

```bash
conda activate pracing-mr
python control_main.py
```

### Building with Nuitka

Nuitka compiles Python code into a distributable executable. For best compatibility and smaller size, use DLL-based (not --onefile) mode:

#### Build Standalone Executable (DLL-based, recommended)

1. **Ensure Nuitka is installed**:
   ```bash
   conda activate pracing-mr
   pip install nuitka
   ```

2. **Build the executable (DLL/folder mode):**
   ```bash
   python -m nuitka --standalone --enable-plugin=numpy --enable-plugin=pyqt6 --enable-plugin=pillow --enable-plugin=tk-inter --output-dir=dist control_main.py
   ```

   This will create a folder `dist/control_main.dist/` with an .exe and DLLs. You can zip this folder for distribution.

3. **If you want a single file (not recommended for rembg/AI):**
   ```bash
   python -m nuitka --standalone --onefile --enable-plugin=numpy --enable-plugin=pyqt6 --enable-plugin=pillow --enable-plugin=tk-inter --output-dir=dist control_main.py
   ```
   > Note: --onefile will make startup slower and the .exe will be much larger (often 300MB+). DLL/folder mode is preferred for AI/ML apps.

#### Build Options Explained

- `--standalone`: Creates a folder with all DLLs and dependencies
- `--onefile`: Packages everything into a single executable (not recommended for rembg/AI)
- `--enable-plugin=numpy|pyqt6|pillow|tk-inter`: Ensures all plugins and dependencies are included
- `--output-dir=dist`: Specifies output directory

#### Running the Compiled Application

After building, run the executable from the output folder:

```bash
# Windows
dist\control_main.dist\control_main.exe

# Linux/Mac
./dist/control_main.dist/control_main.bin
```

## Development

### Project Structure

```
PRacing-MR/
├── main.py              # Main application entry point
├── requirements.txt     # Python dependencies
├── environment.yml      # Conda environment specification
├── .gitignore          # Git ignore rules
└── README.md           # This file
```

### Dependencies

- **pyopenxr**: OpenXR Python bindings
- **PyOpenGL**: Python bindings for OpenGL
- **PyOpenGL_accelerate**: Acceleration for PyOpenGL
- **glfw**: Window and input handling
- **Pillow**: Image processing library
- **numpy**: Numerical computing library
- **inputs**: Cross-platform input device support
- **rembg**: AI background removal for cropping
- **PyQt6**: Modern Qt GUI for Python
- **pygame**: Joystick/gamepad support
- **nuitka**: Python to C++ compiler

## Troubleshooting

### Common Issues

1. **OpenXR runtime not found**:
   - Ensure your Pico 4 headset is connected and the OpenXR runtime is properly configured
   - Install the appropriate OpenXR runtime for your system

2. **OpenGL context creation failed**:
   - Update your graphics drivers
   - Verify OpenGL support on your system

3. **Import errors after Nuitka compilation**:
   - Make sure to include all necessary plugins (e.g., `--enable-plugin=numpy`)
   - Check that all dependencies are properly bundled

### Getting Help

If you encounter issues:
- Check the [Issues](https://github.com/pstefanov89/PRacing-MR/issues) page
- Create a new issue with detailed information about your problem
- Include system information, error messages, and steps to reproduce

## License

This project is open source. Please check the repository for license details.

## Contributing

Contributions are welcome! Please feel free to submit pull requests or open issues for bugs and feature requests.

## Roadmap

- [ ] Complete OpenXR session implementation
- [ ] Add telemetry data integration
- [ ] Implement customizable overlay UI
- [ ] Add support for multiple sim racing games
- [ ] Optimize rendering performance
- [ ] Create comprehensive testing suite
