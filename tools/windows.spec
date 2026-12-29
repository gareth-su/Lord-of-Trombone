# PyInstaller spec executed from a clean Lord of Trombone source export.
from pathlib import Path

root = Path(SPECPATH).parent
app_name = 'Lord of Trombone'
data = [(str(root / name), str(Path(name).parent)) for name in (
    'assets/mark.png', '弹窗应用操作指南.md', 'CHANGELOG.md', 'examples/simple_scale.tmb', 'LICENSE',
)]
data.append((str(root / 'licenses'), 'licenses'))
a = Analysis(
    [str(root / 'autoplay_windows.py')],
    datas=data,
    hiddenimports=['test_autoplay_core', 'test_live_player', 'test_desktop'],
    excludes=['numpy', 'PIL', 'tkinter', 'trombone_chart_pipeline'],
)
# The widget UI uses native raster drawing, SVG paths and Qt's built-in PNG decoder.
def used(name):
    path = Path(name)
    if path.parent.name == 'imageformats':
        return path.name in ('qico.dll', 'qsvg.dll')
    return path.name.lower() != 'opengl32sw.dll'


a.binaries = [b for b in a.binaries if used(b[0])]
a.datas = [d for d in a.datas if not d[0].endswith('.qm') or d[0].endswith('_zh_CN.qm')]
pyz = PYZ(a.pure)
options = dict(console=False, upx=False, icon=str(root / 'assets/mark.png'),
               version=str(root / 'version.txt'))
gui = EXE(pyz, a.scripts, [], exclude_binaries=True, name=app_name, **options)
COLLECT(gui, a.binaries, a.datas, name=app_name, upx=False)
EXE(pyz, a.scripts, a.binaries, a.datas, [], name=app_name + '-standalone', **options)
