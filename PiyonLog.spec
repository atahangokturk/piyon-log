# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['piyon_log.py'],
    pathex=[],
    binaries=[],
    datas=[('web', 'web')],
    # pystray arka ucunu çalışma anında seçtiği için PyInstaller kendisi göremez.
    hiddenimports=['pystray._win32'],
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
    a.binaries,
    a.datas,
    [],
    name='PiyonLog',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['piyon-log.ico'],
)
