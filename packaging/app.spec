# Builds the standalone app:  pyinstaller packaging/app.spec
import os
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs, copy_metadata
ROOT = os.path.dirname(SPECPATH)
datas = [(os.path.join(ROOT, "rm", "static"), "rm/static"), (os.path.join(ROOT, "rm", "samples"), "rm/samples"), (os.path.join(ROOT, "rm", "models.json"), "rm"),
         (os.path.join(ROOT, "THIRD_PARTY_LICENSES.txt"), ".")]
binaries, hidden = [], ["keyring.backends.Windows", "win32timezone", "clr", "webview.platforms.winforms", "webview.platforms.edgechromium"]
for name in ("rapidocr", "pypdfium2", "pypdfium2_raw", "docx", "pptx", "pi_heif", "webview"):
    d, b, h = collect_all(name)
    datas += d; binaries += b; hidden += h
binaries += collect_dynamic_libs("onnxruntime")
for name in ("flask", "requests", "pypdfium2", "pillow", "numpy", "onnxruntime-directml", "rapidocr", "pywebview", "keyring", "python-docx", "python-pptx"):
    datas += copy_metadata(name)
a = Analysis([os.path.join(ROOT, "app.py")], pathex=[ROOT], binaries=binaries, datas=datas, hiddenimports=hidden,
             excludes=["tkinter", "matplotlib", "IPython", "pytest", "torch", "PyQt5", "PyQt6", "PySide6", "gi"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="Reviewer Maker", icon=os.path.join(SPECPATH, "icon.ico"), console=False, upx=False,
          version=os.path.join(SPECPATH, "version.txt"))
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="Reviewer Maker")
