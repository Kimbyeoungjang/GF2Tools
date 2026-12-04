"""Public UI exports, loaded only on first access.

Explicit local imports keep frozen-build dependency discovery static.
"""

__all__ = ['AffinityPage', 'BackupPage', 'DataSyncPage', 'CookingPage', 'ChecklistPage', 'DashboardPage', 'FormationPage', 'InventoryPage', 'RemoldingOptimizerPage', 'SettingsPage', 'TacticsPage']


def __getattr__(name: str):
    if name == "AffinityPage":
        from .affinity import AffinityPage
        value = AffinityPage
    elif name == "BackupPage":
        from .backup import BackupPage
        value = BackupPage
    elif name == "DataSyncPage":
        from .data_sync import DataSyncPage
        value = DataSyncPage
    elif name == "CookingPage":
        from .cooking import CookingPage
        value = CookingPage
    elif name == "ChecklistPage":
        from .checklist import ChecklistPage
        value = ChecklistPage
    elif name == "DashboardPage":
        from .dashboard import DashboardPage
        value = DashboardPage
    elif name == "FormationPage":
        from .formation import FormationPage
        value = FormationPage
    elif name == "InventoryPage":
        from .inventory import InventoryPage
        value = InventoryPage
    elif name == "RemoldingOptimizerPage":
        from .remolding_optimizer import RemoldingOptimizerPage
        value = RemoldingOptimizerPage
    elif name == "SettingsPage":
        from .settings import SettingsPage
        value = SettingsPage
    elif name == "TacticsPage":
        from .tactics import TacticsPage
        value = TacticsPage
    else:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    globals()[name] = value
    return value


def __dir__():
    return sorted(set(globals()) | set(__all__))
