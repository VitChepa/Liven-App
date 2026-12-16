# Сборка: pyinstaller --noconfirm liven_app.spec
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform.startswith("win")

datas = [("assets", "assets")]
datas += collect_data_files("cv2", includes=["data/*.xml"])
datas += collect_data_files("imageio_ffmpeg", includes=["binaries/*"])
binaries = collect_dynamic_libs("pypdfium2_raw") + collect_dynamic_libs("pillow_heif")

hidden = ["pillow_heif", "pypdfium2", "pypdfium2_raw", "pdf2docx", "onnxruntime", "certifi"]
if IS_MAC:
    hidden += ["objc", "AppKit", "Foundation"]
if IS_WIN:
    hidden += ["win32com", "win32com.client", "pythoncom", "pywintypes"]

a = Analysis(
    ["run.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "matplotlib", "pandas", "scipy", "IPython", "pkg_resources", "setuptools", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
              "PySide6.Qt3DCore", "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtMultimedia"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="LivenApp",
    console=False,
    icon="assets/icon.ico" if IS_WIN else "assets/icon.png",
)
coll = COLLECT(exe, a.binaries, a.datas, name="LivenApp")

if IS_MAC:
    app = BUNDLE(
        coll,
        name="Liven App.app",
        icon="assets/icon.png",
        bundle_identifier="ru.live-n.livenapp",
        info_plist={
            "CFBundleName": "Liven App",
            "CFBundleDisplayName": "Liven App",
            "CFBundleShortVersionString": "1.0.0",
            "LSUIElement": True,  # только значок в строке меню, без Дока
            "NSHighResolutionCapable": True,
        },
    )
