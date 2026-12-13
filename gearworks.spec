# PyInstaller runs this file from the repository root on each target OS.
from PyInstaller.utils.hooks import collect_submodules

packages = ['buildings', 'core', 'entities', 'network', 'renderer', 'save', 'systems', 'ui', 'world']
a = Analysis(
    ['main.py'], pathex=[], binaries=[], datas=[('assets', 'assets')],
    hiddenimports=sum((collect_submodules(p) for p in packages), []),
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='Gearworks', console=True)
coll = COLLECT(exe, a.binaries, a.datas, name='Gearworks')
