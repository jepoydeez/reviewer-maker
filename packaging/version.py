"""Writes the file that gives the .exe its version number, and prints the version."""
import re
from pathlib import Path
root = Path(__file__).parent.parent
v = re.search(r'"([\d.]+)"', (root / "rm" / "__init__.py").read_text()).group(1)
t = tuple((list(map(int, v.split("."))) + [0] * 4)[:4])
(root / "packaging" / "version.txt").write_text(f"""VSVersionInfo(ffi=FixedFileInfo(filevers={t}, prodvers={t}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
kids=[StringFileInfo([StringTable('040904B0', [StringStruct('FileDescription', 'Reviewer Maker'), StringStruct('FileVersion', '{v}'), StringStruct('ProductName', 'Reviewer Maker'),
StringStruct('ProductVersion', '{v}'), StringStruct('OriginalFilename', 'Reviewer Maker.exe')])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])])""")
print(v)
