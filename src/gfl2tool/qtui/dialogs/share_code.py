from __future__ import annotations

from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QTextEdit

from ..widgets import dialog_layout


SHARE_CODE_DIALOG_SIZE = (700, 390)


class ShareCodeImportDialog(QDialog):
    """Reusable large multiline editor for GFL2T share-code imports."""

    def __init__(
        self,
        *,
        title: str = "공유 코드 불러오기",
        placeholder: str = "GFL2T:// 공유 코드를 붙여넣으세요.",
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(*SHARE_CODE_DIALOG_SIZE)
        self.setMinimumSize(560, 320)

        root = dialog_layout(self)
        self.text = QTextEdit()
        self.text.setAcceptRichText(False)
        self.text.setPlaceholderText(placeholder)
        root.addWidget(self.text, 1)

        row = QHBoxLayout()
        cancel = QPushButton("취소")
        accept = QPushButton("불러오기")
        accept.setObjectName("AccentButton")
        cancel.clicked.connect(self.reject)
        accept.clicked.connect(self.accept)
        row.addStretch(1)
        row.addWidget(cancel)
        row.addWidget(accept)
        root.addLayout(row)

    def code(self) -> str:
        return self.text.toPlainText().strip()


def prompt_share_code(
    parent=None,
    *,
    title: str = "공유 코드 불러오기",
    placeholder: str = "GFL2T:// 공유 코드를 붙여넣으세요.",
) -> str | None:
    dialog = ShareCodeImportDialog(title=title, placeholder=placeholder, parent=parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.code() or None
