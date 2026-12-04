"""Read-only view of the last imported V35 observation."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout
from ..widgets import configure_tree_widget
from ...services.inventory_presentation import concise_observation, technical_label


class InventoryObservationDialog(QDialog):
    def __init__(self, name, sections, parent=None, *, note_text="가져온 계정 기준 · 후보 수치는 확정 능력치가 아닙니다.", developer_mode=False):
        super().__init__(parent)
        self.setWindowTitle(f'{name} · 상세 정보')
        self.resize(780, 540)
        layout = QVBoxLayout(self)
        note = QLabel(note_text if developer_mode else "* 추정 수치 · — 정보 없음")
        note.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(note)
        tabs = QTabWidget()
        for title, rows in sections.items():
            tree = QTreeWidget()
            tree.setHeaderLabels(['항목', '값'])
            tree.setRootIsDecorated(False)
            configure_tree_widget(tree, widths={0:190,1:540})
            for label, value in rows:
                if not developer_mode and technical_label(label):
                    continue
                if not developer_mode:
                    value = concise_observation(value)
                    # IDs embedded in descriptive values are not user-facing data.
                    import re
                    value = re.sub(r"(?:^| · )ID \d+(?: · |$)", "", value)
                item = QTreeWidgetItem([label, value])
                item.setToolTip(1, value)
                tree.addTopLevelItem(item)
            tabs.addTab(tree,title)
        layout.addWidget(tabs,1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
