# -*- mode: python ; coding: utf-8 -*-
# Uso (no Windows, na raiz do projeto):  pyinstaller packaging/organizador.spec --noconfirm
from PyInstaller.utils.hooks import collect_submodules

a = Analysis(
    ["../run.py"],
    pathex=[".."],
    hiddenimports=collect_submodules("app"),
    excludes=["tests", "tkinter", "PySide6.QtWebEngineCore", "PySide6.QtQml", "PySide6.QtQuick"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="OrganizadorDeEstudos", console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="OrganizadorDeEstudos")
