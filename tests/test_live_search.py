"""Call-local vector cache, bounded ranking and current-capture key-only UI service."""
from copy import deepcopy
from decimal import Decimal as D
import os
from pathlib import Path

import pytest
from gfl2tool.services import general_loadout_search as search
from gfl2tool.services.part_exchange import _replay
from gfl2tool.services.integrated_loadouts import preview_current_panel_keys
from test_integrated_loadouts_v2 import scenario


def test_cache_frozen_original_stays_available_for_replay():
    inventory={'a':dict(part_id=10,effect_id=0,state_raw=2,weapon_uid=1,packed_stats=1*256+10,packed_calibration=0),
               'b':dict(part_id=11,effect_id=0,state_raw=0,weapon_uid=1,packed_stats=1*256+10,packed_calibration=0),
               'c':dict(part_id=11,effect_id=0,state_raw=0,weapon_uid=0,packed_stats=1*256+20,packed_calibration=0)}
    slots=[dict(old_uid='a',new_uid='a'),dict(old_uid='b',new_uid='c')]
    _,pools,vectors=search._part_pools({'attachments_by_uid':inventory},[{'rows':slots}])
    assert 'a' in vectors and all('a' not in pool for pool in pools.values())
    ctx={'calculated_panel':dict(fixed=D(100),bonus_percent=D(0),emblem=D(0),attack=D(100),crit_rate=D(0),crit_damage=D(150))}
    row={'before':D(100)}
    assert _replay(row,inventory,ctx,slots,vectors=vectors)==_replay(row,inventory,ctx,slots)
    assert _replay(row,inventory,ctx,slots,vectors=vectors)['after']==D(110)


def test_bounded_rank_prioritizes_better_spare_part():
    # First candidate by UID is weak, last candidate is strong; exactly two
    # trials (incumbent and one replacement) cannot enumerate all options.
    inventory={u:dict(part_id=11,effect_id=0,state_raw=0,weapon_uid=w,packed_stats=256+v,packed_calibration=0)
               for u,w,v in [('m',1,10),('a',0,11),('z',0,30)]}
    slots=[dict(old_uid='m',new_uid='m',same_model_effect=True)]
    ctx={'calculated_panel':dict(fixed=D(100),bonus_percent=D(0),emblem=D(0),attack=D(100),crit_rate=D(0),crit_damage=D(150))}
    row={'doll_id':1,'rows':slots,'before':D(100),'after':D(100)}
    _,pools,vectors=search._part_pools({'attachments_by_uid':inventory},[row])
    choices,base,count,complete=search._member_choices(row,None,{}, {},{},None,ctx,inventory,pools,vectors,set(),{'m'},2,None)
    assert choices[0][:3]==(D(120),(),('z',)) and count==2 and not complete


def test_panel_key_only_rejects_modified_baseline(scenario):
    engine,draft,repo,_=scenario
    from gfl2tool.services.panel_calculation import VALIDATED_PANEL_REFERENCE
    engine.identity=VALIDATED_PANEL_REFERENCE
    changed=deepcopy(draft);changed['1']['keys'][0]='b'
    with pytest.raises(ValueError,match='현재 장비'):
        preview_current_panel_keys(repo,1,changed)
    assert repo.con.execute('PRAGMA query_only').fetchone()[0]==0


def test_real_capture_key_only(tmp_path):
    path=os.environ.get('GF2_V35_TEST_ZIP')
    if not path: pytest.skip('external private fixture not supplied')
    from gfl2tool.repository import Repository
    from gfl2tool.services.data_exchange import import_user_csv_bundle
    from gfl2tool.services.tactic_equipment import ImportedEquipmentStore
    from gfl2tool.services.panel_part_baseline import prepare_panel_part_inputs
    from gfl2tool.services.formations import FormationService
    from gfl2tool.services.formation_loadouts import FormationLoadouts
    from gfl2tool.services.formation_attachment_optimizer import AssignmentCancelled
    with Repository(tmp_path/'test.db') as repo:
        import_user_csv_bundle(repo,Path(path))
        imported=ImportedEquipmentStore(repo).load()
        _,contexts=prepare_panel_part_inputs(repo,imported,[(r['doll_id'],r['level']) for r in repo.rows('dolls')])
        ids=sorted((d for d in contexts if imported['dolls'][str(d)].get('common_key_uids') and 'crit_rate' in contexts[d]['calculated_panel']), key=lambda d:contexts[d]['calculated_panel']['attack'],reverse=True)[:6]
        assert ids
        pid=FormationService(repo).create_shared('test',[{'position':n+1,'doll_id':d} for n,d in enumerate(ids)])
        engine=FormationLoadouts.from_repo(repo,pid); baseline=engine.current(); original=deepcopy(baseline)
        result=preview_current_panel_keys(repo,pid,baseline)
        assert len(result['scores'])==len(ids)
        assert all(a<=b for a,b in result['scores'].values())
        assert all(result['loadouts'][p]['parts']==baseline[p]['parts'] and result['loadouts'][p]['weapon']==baseline[p]['weapon'] for p in baseline)
        assert baseline==original and ImportedEquipmentStore(repo).load()==imported
        with pytest.raises(AssignmentCancelled): preview_current_panel_keys(repo,pid,baseline,should_cancel=lambda:True)
        assert repo.con.execute('PRAGMA query_only').fetchone()[0]==0
