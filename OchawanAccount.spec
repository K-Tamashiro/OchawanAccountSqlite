# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

ROOT = Path(SPECPATH).resolve()

a = Analysis(
    [str(ROOT / 'run_app.py')],
    pathex=[],
    binaries=[],
    datas=[
        (str(ROOT / 'ochawan' / 'assets'), 'ochawan/assets'),
        (str(ROOT / 'ochawan' / 'images'), 'ochawan/images'),
        (str(ROOT / 'ochawan' / 'favicon.ico'), 'ochawan'),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='OchawanAccount',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version=str(ROOT / 'build' / 'version_info.txt'),
    icon=[str(ROOT / 'ochawan' / 'favicon.ico')],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='OchawanAccount',
)
