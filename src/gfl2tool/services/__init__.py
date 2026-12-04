"""GF2Tools service namespace.

Community-derived combat research calculators are exported as an explicitly
opt-in, data-independent developer API. They do not run during recommendations.
"""
from .combat_formula_research import research_damage_scenario, research_panel_attack
from .panel_formula_audit import compare_panel_observations
from .damage_observation_audit import compare_damage_observations

__all__ = [research_damage_scenario.__name__, research_panel_attack.__name__, compare_panel_observations.__name__, compare_damage_observations.__name__]
