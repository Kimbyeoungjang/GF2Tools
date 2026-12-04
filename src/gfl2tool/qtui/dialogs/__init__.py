"""Public UI exports, loaded only on first access.

Explicit local imports keep frozen-build dependency discovery static.
"""

__all__ = ['DollCategoryAssignDialog', 'GameFormationImportDialog', 'FormationOptimizeDialog', 'DummyCharactersDialog', 'OptionOverrideDialog', 'ScoreConfigDialog', 'SubsetAllocationDialog', 'RemoldingAllocationPriorityDialog']


def __getattr__(name: str):
    if name == "DollCategoryAssignDialog":
        from .category_assign import DollCategoryAssignDialog
        value = DollCategoryAssignDialog
    elif name == "GameFormationImportDialog":
        from .formation import GameFormationImportDialog
        value = GameFormationImportDialog
    elif name == "FormationOptimizeDialog":
        from .formation_optimize import FormationOptimizeDialog
        value = FormationOptimizeDialog
    elif name == "DummyCharactersDialog":
        from .remolding_characters import DummyCharactersDialog
        value = DummyCharactersDialog
    elif name == "OptionOverrideDialog":
        from .remolding_scoring import OptionOverrideDialog
        value = OptionOverrideDialog
    elif name == "ScoreConfigDialog":
        from .remolding_scoring import ScoreConfigDialog
        value = ScoreConfigDialog
    elif name == "SubsetAllocationDialog":
        from .remolding_subset import SubsetAllocationDialog
        value = SubsetAllocationDialog
    elif name == "RemoldingAllocationPriorityDialog":
        from .remolding_priority import RemoldingAllocationPriorityDialog
        value = RemoldingAllocationPriorityDialog
    else:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    globals()[name] = value
    return value


def __dir__():
    return sorted(set(globals()) | set(__all__))
