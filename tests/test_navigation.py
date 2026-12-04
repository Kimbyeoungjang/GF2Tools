from pathlib import Path
from types import SimpleNamespace
from gfl2tool.services.formation_loadouts import FormationLoadouts

ROOT = Path(__file__).resolve().parents[1] / 'src/gfl2tool/qtui'


def test_invalid_saved_source_does_not_hide_valid_current():
    def broken():
        raise ValueError('stale')
    engine = SimpleNamespace(current=lambda: {'1': {}}, captured=broken,
        read=lambda store: broken(), validate=lambda draft: draft)
    valid, errors = FormationLoadouts.available_sources(engine, None)
    assert valid == ['current']
    assert set(errors) == {'captured', 'saved'}


def test_navigation_and_compact_roster_contract():
    main = (ROOT / 'mainwindow.py').read_text(encoding='utf-8')
    inventory = (ROOT / 'pages/inventory.py').read_text(encoding='utf-8')
    dashboard = (ROOT / 'pages/dashboard.py').read_text(encoding='utf-8')
    formation = (ROOT / 'pages/formation.py').read_text(encoding='utf-8')
    widget = (ROOT / 'formation_widgets.py').read_text(encoding='utf-8')
    assert '("ability", "능력치 계산")' in main and '("support", "협동대열 BETA")' in main
    assert 'self.kind = QTabBar()' in inventory and 'AccountCalculatorDialog' not in inventory
    assert dashboard.index('root.addWidget(self._build_workflow_panel())') < dashboard.index('root.addWidget(self.hero)')
    assert '사용자 데이터 준비 완료' not in dashboard and 'timedelta(days=7)' in dashboard
    assert 'FormationRosterRow(index, plan' in formation
    assert 'range(1, 7)' in widget and 'portrait_column.addWidget(self.name)' in widget
    assert 'self.patterns.set_summary(piece_summary)' in widget


def test_assignment_progress_starts_inside_event_loop():
    source = (ROOT / 'dialogs/formation_loadouts.py').read_text(encoding='utf-8')
    assert 'QTimer.singleShot(0, self._start)' in source
    assert '계산 시작 실패' in source
