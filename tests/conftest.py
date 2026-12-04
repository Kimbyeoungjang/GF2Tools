"""Opt-in suite/doll selection without changing default full collection."""
import pytest

from _suite_catalog import ROOT, catalog, classify

pytest_plugins = ['_release_test_report']


def pytest_addoption(parser):
    group = parser.getgroup('gf2tools')
    group.addoption('--gf2-suite', action='append', default=[], help='Select primary test suite; repeat for OR')
    group.addoption('--gf2-doll', action='append', default=[], help='Select named doll module; repeat for OR')


def pytest_configure(config):
    groups, _, dolls, _, _, _ = catalog()
    for suite in groups:
        config.addinivalue_line('markers', f'suite_{suite}: GF2Tools primary test suite')
    for name in dolls.values():
        config.addinivalue_line('markers', f'doll_{name}: GF2Tools doll reference or focused behavior')
    for opt, valid in (('--gf2-suite', groups), ('--gf2-doll', dolls.values())):
        unknown = set(config.getoption(opt)) - set(valid)
        if unknown:
            raise pytest.UsageError(f'{opt}: unknown {sorted(unknown)}; available: {", ".join(sorted(valid))}')


def pytest_collection_modifyitems(config, items):
    suites = set(config.getoption('--gf2-suite'))
    dolls = set(config.getoption('--gf2-doll'))
    selected, excluded = [], []
    for item in items:
        relative = item.path.relative_to(ROOT).as_posix()
        params = getattr(getattr(item, 'callspec', None), 'params', {})
        group, owners = classify(relative, getattr(item, 'originalname', item.name), params)
        item.add_marker(f'suite_{group}')
        for name in sorted(owners):
            item.add_marker(f'doll_{name}')
        if (not suites or group in suites) and (not dolls or dolls & owners):
            selected.append(item)
        else:
            excluded.append(item)
    if excluded:
        config.hook.pytest_deselected(items=excluded)
        items[:] = selected
