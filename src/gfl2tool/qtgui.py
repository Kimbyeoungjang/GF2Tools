from __future__ import annotations

import sys
from pathlib import Path


def main(db_path: str | Path = "data/gfl2.db") -> None:
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError as exc:
        raise RuntimeError(
            "PySide6가 설치되지 않았습니다. start_gfl2_tools.bat로 실행하면 전용 런타임에 자동 설치됩니다."
        ) from exc

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("GFL2 Tools")
    app.setOrganizationName("GFL2 Tools")
    from .runtime_paths import SessionBusy, application_session
    try:
        with application_session(db_path):
            _run_locked(app, db_path)
    except SessionBusy as exc:
        QMessageBox.warning(None, "GF2Tools 실행 중", str(exc))
        raise SystemExit(1) from exc


def _run_locked(app, db_path: str | Path) -> None:
    from PySide6.QtCore import QThreadPool, Qt
    from PySide6.QtWidgets import QMessageBox, QSplashScreen
    from PySide6.QtGui import QPixmap
    from .qtui import theme
    from .qtui.app_settings import AppSettings
    from .qtui.fonts import bundled_font_families
    from .settings import recommended_worker_count
    from .repository import SchemaMismatchError
    from .services.data_backup import apply_pending_restore
    from .services.remote_catalog import CatalogRecoveryError, RemoteCatalogBootstrap

    # Register bundled Pretendard before any QWidget starts painting.  Lazy font
    # database changes from inside paint callbacks can trigger recursive repaints
    # on Windows (most visible when the first labelled tactic arrow is drawn).
    bundled_font_families()

    from .runtime_paths import interrupted_update_message
    recovery_message = interrupted_update_message()
    if recovery_message:
        QMessageBox.critical(None, "프로그램 업데이트 복구", recovery_message)
        raise SystemExit(1)

    settings = AppSettings()
    restore_notice = ""
    try:
        restored = apply_pending_restore(Path(db_path).parent, apply_settings=settings.apply_snapshot)
        if restored is not None:
            source = str(restored.get("source") or "")
            restore_notice = f"백업 복원을 적용했습니다.\n{source}" if source else "백업 복원을 적용했습니다."
    except Exception as exc:
        QMessageBox.critical(None, "백업 복원 실패", f"예약된 백업을 적용하지 못했습니다.\n{exc}")
        # Never open/create a database while a directory switch may be incomplete.
        raise SystemExit(1) from exc

    theme.set_active_theme(settings.theme())
    theme.apply_to_application(app)
    QThreadPool.globalInstance().setMaxThreadCount(recommended_worker_count())

    pixmap = QPixmap(420, 132)
    pixmap.fill(app.palette().window().color())
    splash = QSplashScreen(pixmap)
    splash.showMessage("GF2Tools\n로딩 중…", Qt.AlignmentFlag.AlignCenter, app.palette().windowText().color())
    splash.show()
    app.processEvents()
    try:
        from .qtui.mainwindow import MainWindow
        from .qtui.images import PortraitLoader
        from . import reference
        data_root = Path(db_path).parent
        # Recover interrupted data installs before reading or writing any image cache.
        RemoteCatalogBootstrap(data_root).recover_interrupted_install()
        reference.configure_override_root(data_root)
        portraits = PortraitLoader(app)
        # Network image packs are installed by the cancellable data-sync worker.
        def warm_progress(done, total):
            splash.showMessage(f"GF2Tools\n이미지 캐시 준비 중 · {done:,}/{total:,}",
                               Qt.AlignmentFlag.AlignCenter, app.palette().windowText().color())
            app.processEvents()
        try:
            portraits.warm_local_assets(data_root, warm_progress)
        except (OSError, ValueError, RuntimeError):
            # Startup remains usable when the optional cache cannot be written.
            pass
        splash.showMessage("GF2Tools\n화면 준비 중…", Qt.AlignmentFlag.AlignCenter, app.palette().windowText().color())
        app.processEvents()
        window = MainWindow(db_path, portraits=portraits)
    except CatalogRecoveryError as exc:
        splash.close()
        QMessageBox.critical(None, "프로그램 데이터 복구 실패", str(exc))
        raise SystemExit(1) from exc
    except SchemaMismatchError as exc:
        splash.close()
        QMessageBox.critical(
            None,
            "GFL2 Tools 데이터베이스 오류",
            f"{exc}\n\n현재 릴리스에서 생성한 DB만 지원합니다. "
            "기존 DB와 백업을 보관하고 호환되는 버전 또는 정상 백업으로 복구하세요. 자동 삭제하지 않습니다.",
        )
        raise SystemExit(1) from exc
    except (RuntimeError, OSError, ValueError) as exc:
        splash.close()
        QMessageBox.critical(None, "프로그램 시작 실패", f"{exc}\n\n기존 데이터와 백업을 보관한 상태에서 문제를 확인하세요.")
        raise SystemExit(1) from exc
    window.show()
    splash.finish(window)
    if restore_notice:
        QMessageBox.information(window, "백업 복원", restore_notice)
    raise SystemExit(app.exec())


if __name__ == "__main__":
    main()
