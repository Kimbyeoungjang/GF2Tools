"""Read-only APC share-code viewer. Does not import or save share code."""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QPushButton,
)

from ...services.apc_share import compare_apc_cycle, compare_apc_shares, decode_apc
from ..widgets import dialog_layout, page_title


class APCAnalyzerDialog(QDialog):
    def __init__(
        self,
        *,
        doll_id: int | None = None,
        local_actions: Callable[[], list[str]] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.doll_id = doll_id
        self.local_actions = local_actions
        self.setWindowTitle("APC 공유 코드 분석")
        root = dialog_layout(self, preferred=(760, 630), minimum=(560, 460))
        root.addWidget(page_title("APC 코드 분석"))
        info = QLabel("게임에서 복사한 APC 코드를 붙여넣어 분석합니다. 현재 스킬 사이클이나 보유 데이터는 변경하지 않습니다.")
        info.setWordWrap(True)
        info.setObjectName("Muted")
        root.addWidget(info)
        self.entry = QPlainTextEdit()
        self.entry.setPlaceholderText("APC:...")
        self.entry.setMaximumHeight(95)
        root.addWidget(self.entry)
        self.second_entry = QPlainTextEdit()
        self.second_entry.setPlaceholderText("비교할 APC 코드 (선택 사항)")
        self.second_entry.setMaximumHeight(65)
        root.addWidget(self.second_entry)
        controls = QHBoxLayout()
        run = QPushButton("분석")
        run.setObjectName("AccentButton")
        run.clicked.connect(self._analyze)
        controls.addWidget(run)
        controls.addStretch(1)
        root.addLayout(controls)
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        self.result.setPlaceholderText("분석 결과")
        root.addWidget(self.result, 1)
        footer = QHBoxLayout()
        footer.addStretch(1)
        close = QPushButton("닫기")
        close.clicked.connect(self.accept)
        footer.addWidget(close)
        root.addLayout(footer)

    def _analyze(self) -> None:
        try:
            share = decode_apc(self.entry.toPlainText())
            second_code = self.second_entry.toPlainText().strip()
            second = decode_apc(second_code) if second_code else None
        except ValueError as exc:
            self.result.clear()
            QMessageBox.warning(self, "APC 분석", str(exc))
            return
        lines = [
            f"인형 ID 추정: {share.doll_id_candidate} (식별값 {share.character_key}, 변형값 {share.character_variant})",
            f"버전: {share.version} · 헤더: {share.header_hex}",
            f"헤더 미해독 값: 0x{share.metadata_word:04X}",
            f"행동 항목: {len(share.actions_raw)}개",
            f"확인된 스킬 순서: {share.sequence_label}",
            f"원시 행동값: {', '.join(map(str, share.actions_raw))}",
        ]
        if share.unknown_words:
            lines.append(f"미해독 행동값: {', '.join(map(str, share.unknown_words))}")
        if share.special_action_candidates:
            lines.append("미해독 행동의 스킬 계열 후보 (게임 규칙 미확정):")
            for position, word, skill, suffix in share.special_action_candidates:
                lines.append(f"  {position}번째: {word} → {skill}번 계열 후보 / 하위값 {suffix}")
        if second is not None:
            delta = compare_apc_shares(share, second)
            lines.extend(["", "두 APC 코드 원시 데이터 비교",
                          f"인형 ID: {share.doll_id_candidate} → {second.doll_id_candidate}",
                          f"헤더 미해독 값: 0x{share.metadata_word:04X} → 0x{second.metadata_word:04X}",
                          f"차이 있는 헤더 필드: {', '.join(delta.changed_header_fields) or '없음'}",
                          f"상태: {delta.state} · 행동 {delta.length_before}개 → {delta.length_after}개",
                          f"공통 접두/접미 행동: {delta.common_prefix}/{delta.common_suffix}개"])
            for edit in delta.action_changes:
                lines.append(
                    f"  {edit.kind}: 첫 코드 {edit.before_start}~{edit.before_end} → "
                    f"둘째 코드 {edit.after_start}~{edit.after_end}: "
                    f"{list(edit.before_raw)} → {list(edit.after_raw)}"
                )
            if not delta.same_doll_id:
                lines.append("다른 인형의 코드이므로 상태 변경의 원인을 추론하지 않습니다.")
        if self.local_actions is not None:
            comparison = compare_apc_cycle(
                share, self.local_actions(), expected_doll_id=self.doll_id,
            )
            state_labels = {
                "different_doll": "다른 인형의 APC 코드 — 현재 사이클과 비교하지 않음",
                "no_local_cycle": "비교할 저장 사이클이 없음",
                "different_length": "길이 다름",
                "mismatch": "일부 불일치",
                "partial": "해석되지 않은 항목이 있어 부분 비교",
                "match": "비교 가능한 모든 항목 일치",
            }
            lines.extend([
                "",
                "현재 편집 중인 사이클과 비교",
                state_labels[comparison.state],
                f"일치: {comparison.matched}/{comparison.checked}개 · APC {comparison.length_apc}개 / 편집 사이클 {comparison.length_local}개",
            ])
            if comparison.mismatched:
                lines.append("불일치 T: " + ", ".join(map(str, comparison.mismatched)))
            if comparison.unknown_local:
                lines.append("자유 입력으로 비교 불가 T: " + ", ".join(map(str, comparison.unknown_local)))
            if comparison.unknown_apc:
                lines.append("미해독 APC 행동 T: " + ", ".join(map(str, comparison.unknown_apc)))
        lines.extend([
            "", "주의: 인형 ID와 스킬 번호 매핑은 관측된 예제 기반의 추정입니다.",
            "해석되지 않은 원시값을 임의 행동으로 변환하지 않습니다.",
            "APC 코드를 게임용으로 생성하거나 저장하지 않습니다.",
        ])
        self.result.setPlainText("\n".join(lines))
