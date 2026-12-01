"""Điểm khởi chạy ứng dụng: `python -m giapha` hoặc lệnh `giapha`."""

from __future__ import annotations

from ..i18n import tr

import sys


def main(argv: list[str] | None = None) -> int:
    try:
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print(tr("Cần cài PySide6:  pip install PySide6-Essentials"), file=sys.stderr)
        return 1
    from .. import APP_ID
    from ..i18n import LANGUAGES, set_language, system_language
    from .icon import set_windows_app_id

    import os

    early = QSettings("giapha", "giapha")
    chosen = os.environ.get("GIAPHA_LANG") or str(early.value("language") or "")
    set_language(chosen if chosen in LANGUAGES else system_language(default="en"))
    from .main_window import MainWindow   # nhập sau khi đã chọn ngôn ngữ

    set_windows_app_id(APP_ID)

    args = list(sys.argv if argv is None else argv)
    app = QApplication(args)
    app.setApplicationName("giapha")
    app.setOrganizationName("giapha")
    from .. import APP_TITLE
    app.setApplicationDisplayName(tr(APP_TITLE))
    from .icon import app_icon
    app.setWindowIcon(app_icon())
    _install_qt_translations(app)
    app.setStyle("Fusion")
    window = MainWindow(QSettings())
    window.show()
    if len(args) > 1:  # mở thẳng tệp .gpa truyền qua dòng lệnh / double-click
        window.open_project(args[1])
    return app.exec()


def _install_qt_translations(app) -> None:
    """Nút/hộp thoại chuẩn của Qt (Yes/No, hộp chọn tệp…) theo ngôn ngữ đã chọn."""
    from ..i18n import language

    qt_code = {"zh": "zh_CN"}.get(language())
    if not qt_code:
        return
    try:
        from PySide6.QtCore import QLibraryInfo, QTranslator

        translator = QTranslator(app)
        path = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
        if translator.load(f"qtbase_{qt_code}", path):
            app.installTranslator(translator)
    except Exception:  # noqa: BLE001 - chỉ là bản dịch phụ của Qt
        pass


if __name__ == "__main__":
    raise SystemExit(main())
