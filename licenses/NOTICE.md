# Lord of Trombone · Windows components

Lord of Trombone was formerly named SlidePilot. The source and original assets are distributed under the [MIT license](../LICENSE).
The original copyright notice remains in effect. Copyright (c) 2026 SlidePilot contributors.
The Windows application also includes these independent components.

- CPython 3.12, Python Software Foundation and contributors. See Python.txt in the application licenses folder. Source and license history are available at https://www.python.org/downloads/source/.
- Qt, PySide6 Essentials and Shiboken 6.12.1, copyright The Qt Company Ltd. and contributors. The application dynamically loads the libraries under LGPL version 3. See [LGPL v3](LGPL-3.0-only.txt) and [GPL v3](GPL-3.0-only.txt). The unmodified Qt Base, Qt SVG and Qt for Python (including Shiboken) 6.12.1 source archives are supplied alongside the [Windows release](https://github.com/gareth-su/Lord-of-Trombone/releases/tag/v0.10.1). Additional Qt credits are available at https://doc.qt.io/qt-6/licenses-used-in-qt.html.
- truststore 0.10.5, copyright Seth Michael Larson. See truststore.txt in the application licenses folder for the MIT license.
- PyInstaller 6.22.3 bootloader, copyright PyInstaller Development Team and contributors. See PyInstaller.txt in the application licenses folder for the bootloader exception and [Apache 2.0](Apache-2.0.txt) for runtime hooks.
- OpenSSL, copyright The OpenSSL Project Authors. See [Apache 2.0](Apache-2.0.txt) and https://www.openssl.org/.
- Microsoft Visual C++ runtime files are supplied by the upstream Windows distributions. Copyright Microsoft Corporation.

The corresponding upstream archives are [Qt Base](https://download.qt.io/official_releases/qt/6.12/6.12.1/submodules/qtbase-everywhere-src-6.12.1.tar.xz), [Qt SVG](https://download.qt.io/official_releases/qt/6.12/6.12.1/submodules/qtsvg-everywhere-src-6.12.1.tar.xz) and [Qt for Python](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.1-src/pyside-setup-everywhere-src-6.12.1.tar.xz). They include build instructions and third-party notices.

For library replacement use the unpacked Windows distribution. Close Lord of Trombone and replace the corresponding shared libraries under `_internal` next to `Lord of Trombone.exe` with interface-compatible builds. The application does not restrict modification of those libraries or reverse engineering to debug such modifications. The build instructions in CONTRIBUTING.md in the source archive describe rebuilding from source. Preserve all accompanying notices. Before public redistribution, provide corresponding library sources alongside the release and verify all component notices for the actual build.
