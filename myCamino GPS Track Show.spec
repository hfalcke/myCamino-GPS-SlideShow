# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import os
import runpy

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

PROJECT_ROOT = Path(SPECPATH).resolve()
APPLICATION_METADATA = runpy.run_path(str(PROJECT_ROOT / 'application_metadata.py'))
APP_BUNDLE_VERSION = APPLICATION_METADATA['APP_BUNDLE_VERSION']
bundle_build_number = APPLICATION_METADATA['bundle_build_number']
APP_STORE = os.environ.get('MYCAMINO_DISTRIBUTION', '').strip().lower() in {'app-store', 'appstore', 'store'}
CODESIGN_IDENTITY = os.environ.get('MYCAMINO_CODESIGN_IDENTITY') or None
ENTITLEMENTS_FILE = os.environ.get('MYCAMINO_ENTITLEMENTS') or None

hiddenimports = ['pyexpat', 'PIL._tkinter_finder']
hiddenimports += collect_submodules('objc')
hiddenimports += collect_submodules('AppKit')
hiddenimports += collect_submodules('Foundation')
hiddenimports += collect_submodules('AVFoundation')
hiddenimports += collect_submodules('AVKit')
hiddenimports += collect_submodules('CoreMedia')
hiddenimports += collect_submodules('CoreLocation')
hiddenimports += collect_submodules('Quartz')
hiddenimports += collect_submodules(
    'matplotlib',
    filter=lambda name: not (
        name == 'matplotlib.tests' or name.startswith('matplotlib.tests.')
    ),
)
hiddenimports += collect_submodules('contextily')
hiddenimports += collect_submodules(
    'rasterio',
    filter=lambda name: not (
        name == 'rasterio.rio' or name.startswith('rasterio.rio.')
    ),
)
hiddenimports += collect_submodules('geopy')


a = Analysis(
    ['GPSTrackShowGUI.py'],
    pathex=[str(PROJECT_ROOT)],
    binaries=[],
    datas=[
        ('dist/GPSTrackShow', 'GPSTrackShow'),
        ('docs', 'docs'),
        ('demo', 'demo'),
        ('myCaminoTrackLogo.PNG', '.'),
        ('MyCaminoLogo-ohneText.png', '.'),
        ('build/license_bundle/app_resources/licenses', 'licenses'),
        *collect_data_files('docx', includes=['templates/*']),
        # python-docx loads footer XML through docx/parts/../templates.
        *collect_data_files('docx', include_py_files=True, includes=['parts/__init__.py']),
        *([('packaging/app-store/PrivacyInfo.xcprivacy', '.')] if APP_STORE else []),
    ],
    hiddenimports=hiddenimports,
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
    name='myCamino GPS Track Show',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=CODESIGN_IDENTITY,
    entitlements_file=ENTITLEMENTS_FILE,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='myCamino GPS Track Show',
)
app = BUNDLE(
    coll,
    name='myCamino GPS Track Show.app',
    icon='build/MyCaminoLogo-ohneText.icns',
    bundle_identifier='org.mycamino',
    version=APP_BUNDLE_VERSION,
    info_plist={
        'CFBundleVersion': bundle_build_number(),
        'CFBundleDisplayName': 'myCamino',
        'CFBundleName': 'myCamino',
        'NSHighResolutionCapable': True,
        'LSMinimumSystemVersion': '14.0' if APP_STORE else '12.0',
        'LSApplicationCategoryType': 'public.app-category.photography',
        'NSHumanReadableCopyright': 'Copyright © 2026 Heino Falcke',
        'ITSAppUsesNonExemptEncryption': False,
        'MYCaminoDistribution': 'app-store' if APP_STORE else 'direct',
        'CFBundleDocumentTypes': [
            {
                'CFBundleTypeName': 'myCamino Adventure',
                'CFBundleTypeExtensions': ['adv'],
                'CFBundleTypeRole': 'Editor',
            },
            {
                'CFBundleTypeName': 'GPS Exchange Format',
                'CFBundleTypeExtensions': ['gpx'],
                'CFBundleTypeRole': 'Editor',
            },
        ],
    },
)
