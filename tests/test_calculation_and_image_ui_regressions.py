"""Regression coverage for Windows feedback; no live account data required."""
from itertools import product
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import json
import pytest

from gfl2tool.repository import Repository
from gfl2tool.qtui.jobs.remolding_optimizer import remolding_progress_state
from gfl2tool.services.remote_assets import ui_asset_warmup_plan
from gfl2tool.services.data_backup import _is_catalog_temporary
from test_job_lifecycle import methods
from test_v109_exact_optimizer import _planner, _seeded_inventory, _metric


def test_best_button_uses_count_preflight_not_list_as_count():
    fn = methods('pages/remolding_optimizer.py','RemoldingOptimizerPage','_best')._best
    page = SimpleNamespace(_selected_key='nemesis',_optimization_active=lambda:False,
                           _start_allocation=Mock(),best_btn=object())
    fn(page)
    page._start_allocation.assert_called_once_with(['nemesis'],'리몰딩 6개 추천',page.best_btn)


def test_count_preflight_routes_correctly():
    token = (1,2)
    fn = methods('pages/remolding_optimizer.py','RemoldingOptimizerPage','_allocation_count_finished',
                 result_is_current=lambda *a:True)._allocation_count_finished
    for single in (True,False):
        page = SimpleNamespace(_all_job=SimpleNamespace(cancelled=False),_all_finished=Mock(),
                               page_active=True,repo=SimpleNamespace(state_token=lambda:token),
                               best_btn=object(),_allocation_mode=Mock(return_value=(True,None)),
                               _optimization_active=lambda:False,_launch_best=Mock(),_launch_allocation=Mock())
        keys = ['nemesis'] if single else ['nemesis','daiyan']
        button = page.best_btn if single else object()
        page._allocation_preflight=(keys,'title',button)
        page._allocation_count_payload=(token,token,token,1234)
        fn(page)
        page._allocation_mode.assert_called_once_with(1234,'title')
        if single:
            page._launch_best.assert_called_once_with('nemesis',None)
            page._launch_allocation.assert_not_called()
        else:
            page._launch_allocation.assert_called_once_with(keys,'title',button,None)


def test_ocr_result_kept_when_not_active():
    class Result: pass
    fn = methods('pages/tactics.py','TacticsPage','_image_import_ready',TacticImageImportResult=Result)._image_import_ready
    page = SimpleNamespace(page_active=False,_image_import_path='test.png',_pending_ocr=None,
                           image_import_progress=Mock(),image_import_stage=Mock())
    result=Result();fn(page,result)
    assert page._pending_ocr == ('test.png',result)


@pytest.mark.parametrize('event,expected',[
    ({'detail':'단계'},('단계',0,0)),
    ({'detail':'교환','work_done':8,'work_total':45,'work_unit':'인형 쌍'},('교환 · 8/45 인형 쌍',45,8)),
    ({'detail':'탐색','work_done':10**10,'work_total':2*10**10},('탐색 · 10,000,000,000/20,000,000,000 작업',1000,500)),
])
def test_progress_counts(event,expected):
    assert remolding_progress_state(event)==expected


def test_warmup_only_local_thumbnail_assets(tmp_path):
    site=tmp_path/'remote-api-cache/site';index=site/'api/v1/images.json';index.parent.mkdir(parents=True)
    rows=[]
    def row(category,kind,variant,name,ident=1,exists=True,source=''):
        rel=f'assets/{category}/{name}.webp';p=site/rel
        if exists: p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'local')
        rows.append(dict(category=category,entity_type=kind,entity_id=ident,variant=variant,path='../../'+rel,source_name=source))
    row('icons','common_key','default','key');row('icons','item','default','gift',7)
    row('icons','item','default','other',8);row('icons','item','default','chip',9,source='Support_chip')
    row('portraits','doll','default','doll');row('portraits','doll','variant','skin')
    row('gacha','doll','default','gacha');row('weapons','weapon','icon','missing',exists=False)
    rows.append(dict(category='icons',entity_type='common_key',path='../../assets/icons/../../escape.webp'))
    index.write_text(json.dumps({'items':rows}))
    plan={Path(p).stem:v for p,v in ui_asset_warmup_plan(tmp_path,[7])}
    assert plan=={'key':True,'gift':True,'other':False,'chip':True,'doll':True}
    assert _is_catalog_temporary(Path('remote-api-cache/ui-thumbnails-v1/test.png'))


def test_swap_member_vectors_match_original_global_metric(tmp_path):
    with Repository(tmp_path/'test.db') as repo:
        for seed in range(12):
            repo.replace_remoldings(_seeded_inventory(seed))
            planner=_planner(repo)
            allocation=planner._search_best_allocation()
            for explicit,favorite,targets in product((False,True),repeat=3):
                saved=planner.targets
                if not targets: planner.targets={}
                planner.has_explicit_character_priority=explicit
                planner.priority_character_keys={'nemesis'} if favorite else set()
                planner.character_priority_order=['daiyan','nemesis']
                actual=tuple(map(sum,zip(*(planner._member_metric_vector(k,allocation[k]) for k in planner.keys))))
                assert actual==_metric(planner,allocation)
                planner.targets=saved
            events=[];planner.on_progress=events.append
            before=_metric(planner,allocation)
            result=planner._global_swap_rebalance(allocation)
            assert _metric(planner,result)>=before
            assert len({p['uid'] for items in result.values() for p in items})==sum(map(len,result.values()))
            assert any(e.get('work_unit')=='인형 쌍' and e['work_done']==e['work_total'] for e in events)


@pytest.mark.parametrize('path,cls,method,handle,bar,status',[
    ('pages/remolding_optimizer.py','RemoldingOptimizerPage','_optimization_progress','_best_job','optimization_progress','optimization_status'),
    ('dialogs/remolding_subset.py','SubsetAllocationDialog','_job_progress','_job_handle','progress','status'),
])
def test_progress_ui_distinguishes_unknown_and_counted_stage(path,cls,method,handle,bar,status):
    import json
    fn = getattr(methods(path,cls,method,json=json,remolding_progress_state=remolding_progress_state),method)
    page = SimpleNamespace(_best_job=None,_all_job=None, **{bar:Mock(),status:Mock()})
    setattr(page,handle,SimpleNamespace(cancelled=False))
    progress = getattr(page,bar)
    fn(page,json.dumps({'detail':'탐색'}))
    progress.setRange.assert_called_with(0,0)
    progress.setFormat.assert_called_with('단계 진행 중 · 전체 진행률 미산정')
    fn(page,json.dumps({'detail':'교환','work_done':5,'work_total':10}))
    progress.setRange.assert_called_with(0,10)
    progress.setValue.assert_called_with(5)
    progress.setFormat.assert_called_with('현재 단계 %p%')
