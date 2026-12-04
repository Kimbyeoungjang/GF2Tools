"""Calculator refresh and stock regressions using actual page methods."""
import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from gfl2tool.cooking import cooking_progress_from_state, LEVEL_STAGE_CAPACITY
from gfl2tool.services.calculator_account_state import observed_item_rows, ingredient_stock
from gfl2tool.services.inventory_presentation import item_inventory_quantity, item_sort_key

ROOT = Path(__file__).resolve().parents[1]


def method(page, name, **scope):
    path = ROOT / 'src/gfl2tool/qtui/pages' / (page + '.py')
    cls = next(n for n in ast.parse(path.read_text(encoding='utf-8')).body if isinstance(n, ast.ClassDef) and any(isinstance(m, ast.FunctionDef) and m.name == name for m in n.body))
    node = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), scope)
    return scope[name]


class Field:
    def __init__(self, value=0, blocked=False):
        self.v, self.blocked = value, blocked
        self.capacity = 9999
    def blockSignals(self, value):
        old, self.blocked = self.blocked, value
        return old
    def setValue(self, value):
        assert self.blocked
        self.v = min(value, self.capacity)
    def value(self):
        return self.v
    def setCurrentIndex(self, value):
        self.setValue(value)
    def setRange(self, low, high):
        self.capacity = high
    def setSuffix(self, suffix):
        self.suffix = suffix
    def setEnabled(self, enabled):
        self.enabled = enabled


def test_cooking_session_bound_to_doll_and_food_and_observation():
    state = {'level':1, 'progress':5, 'xp':15}
    dish = {'effect':'공격력'}
    notes = []
    page = SimpleNamespace(_selected_doll=1, _session={}, _food_context=None, _observed_food=None,
        _count_policy='manual', _current_dish=lambda:dish, normal=Field(2), great=Field(1,True),
        current_level=Field(), current_fullness=Field(), _recalculate=lambda:None,
        account_status=SimpleNamespace(setText=notes.append))
    load = method('cooking','_load_food_state', food_state=lambda *a:state, LEVEL_STAGE_CAPACITY=LEVEL_STAGE_CAPACITY)
    load(page)
    assert (page.current_level.v,page.current_fullness.v,page.normal.v,page.great.v) == (1,5,0,0)
    assert page.great.blocked and not page.normal.blocked
    page.normal.v, page.great.v = 2,1
    page._count_policy = 'manual'
    load(page) # same observed state despite unrelated refresh
    assert (page.normal.v,page.great.v,page._count_policy) == (2,1,'manual')
    state = {'level':2,'progress':4,'xp':29}
    load(page)
    assert (page.current_level.v,page.current_fullness.v,page.normal.v,page._count_policy) == (2,4,0,'safe')
    page.normal.v = 3
    dish = {'effect':'체력'}
    state = None
    load(page)
    assert (page.current_level.v,page.current_fullness.v,page.normal.v) == (0,0,0)
    page._selected_doll = None
    load(page)
    page.great.v = 5
    dish = {'effect':'방어력'}
    load(page)
    assert page.great.v == 0 and '직접 입력' in notes[-1]
    page.great.v = 4
    load(page)
    assert page.great.v == 4


@pytest.mark.parametrize('policy', ['minimum','safe','manual'])
def test_cooking_additional_count_follows_actual_successes(policy):
    update = method('cooking','_update_planned_count')
    page = SimpleNamespace(_count_policy=policy,cook_count=Field(9))
    for great in range(11):
        progress = cooking_progress_from_state(0,0,0,great)
        update(page,progress)
        expected = {'minimum':progress.min_more,'safe':progress.max_more,'manual':9}[policy]
        assert page.cook_count.v == expected and not page.cook_count.blocked
    assert page.cook_count.v == (9 if policy=='manual' else 0)


def test_affinity_new_capture_clears_plan_and_same_capture_does_not():
    capture = {'id':1,'source_sha256':'same','stale':False}
    session = {'state':{'level':1}}
    calls=[]
    page=SimpleNamespace(repo=None,_selected_doll_name='test',_doll_entry_by_key={'test':{'doll_id':1}},
        _account_sync_token=None,_account_invalidated=False,_account_session=None,
        item_link_store=SimpleNamespace(resolved_links=lambda:{'RAM':1}),
        _clear_plan=lambda **k:calls.append('clear'),_load_selected_account_state=lambda:calls.append('load'),
        _sync_linked_item_counts=lambda **k:calls.append('sync'),_recalculate=lambda:None,
        account_note=SimpleNamespace(setText=lambda t:calls.append('note')))
    refresh=method('affinity','_refresh_account',current_capture=lambda r:capture,
        normalize_doll_name=lambda name:name, read_saved_v35=lambda r:session,
        affinity_state=lambda s,d:s['state'] if s else None)
    refresh(page)
    assert calls==['clear','load','sync']
    calls.clear()
    page._account_invalidated=True
    refresh(page)
    assert not calls # reference/cache invalidation alone does not discard plan
    capture['id']=2
    refresh(page)
    assert calls==['clear','load','sync']
    calls.clear()
    refresh(page,force=True)
    assert calls==['clear','load','sync']
    calls.clear()
    capture['stale']=True
    session=None
    refresh(page)
    assert calls==['clear','load','note']


def test_item_rows_only_observed_quantities_and_no_ambiguous_duplicates():
    rows=[{'item_id':'1731001','quantity':'0'}, {'item_id':'1731002','quantity':''},
          {'item_id':'1731003','quantity':True}, {'item_id':'1731004','quantity':'4'},
          {'item_id':'1731004','quantity':'5'}, {'item_id':'1731005','quantity':-1},
          {'item_id':'1731006','quantity':'7'}]
    session={'rows':{'items.csv':rows}}
    assert {k:v['quantity'] for k,v in observed_item_rows(session).items()}=={'1731001':0,'1731006':7}
    stock=ingredient_stock(session)
    assert stock['합성 어육']==0 and stock['고구마']==7
    assert stock['합성 짐승고기'] is None and stock['백미'] is None
    assert observed_item_rows(None)=={}


@pytest.mark.parametrize('value,expected', [(0,0),('0',0),('17',17),(None,None),('',None),(False,None),(-2,None),(1.5,None),('1.0',None)])
def test_inventory_stock_zero_is_not_unknown(value,expected):
    assert item_inventory_quantity(value)==expected


def test_unknown_stock_sorts_last_in_both_quantity_orders():
    rows=[('A',None,1),('B',0,2),('C',5,3)]
    for mode, expected in [('quantity_asc',[0,5,None]),('quantity_desc',[5,0,None])]:
        assert [row[1] for row in sorted(rows,key=lambda r:item_sort_key(mode,*r))]==expected
