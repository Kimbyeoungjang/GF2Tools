import csv
from collections import Counter
from decimal import Decimal
from pathlib import Path

import pytest

from gfl2tool.services.combat_key_effects import REVISION
from gfl2tool.services.doll_combat import registry
from gfl2tool.services.doll_combat.profile import doll_combat_catalog, doll_combat_profile, resolve_doll_skill_term, replay_doll_timeline


def test_named_modules_and_role_reference():
    rows=doll_combat_catalog(revision=REVISION)['dolls']
    assert len(rows)==len({r['module'] for r in rows})==67
    assert len({r['doll_id'] for r in rows})==67
    roles={1:'bulwark',2:'vanguard',3:'support',4:'sentinel'}
    path=Path(__file__).resolve().parents[1]/'src/gf2_account_import/static_tables/DOLL_ROLE_REFERENCE_SAFE.csv'
    with path.open(encoding='utf-8-sig') as f:
        expected={int(r['doll_model_id']):roles[int(r['GunData_field13'])] for r in csv.DictReader(f)}
    assert {r['doll_id']:r['role'] for r in rows}==expected
    by_id={r['doll_id']:r for r in rows}
    assert by_id[1034]['module']=='sentinel_makiatto'
    assert by_id[1001]['module']=='vanguard_krolik'
    assert by_id[1052]['module']=='sentinel_klukai'
    assert by_id[1075]['module']=='sentinel_nemesis_gnosis'
    assert by_id[1084]['module']=='support_colphne_doppelganger'
    assert by_id[1080]['name_ko']=='아스테리아'
    assert by_id[1083]['name_en']=='Agent'
    assert sum(r['skill_term_rules'] for r in rows)==15
    assert sum(r['skill_gain_rules'] for r in rows)==38
    assert all(not r['name_en'].isdigit() and not r['name_ko'].isdigit() for r in rows)
    assert not list(Path(registry.__file__).parent.glob('doll_[0-9]*.py'))


@pytest.mark.parametrize('did,rank,sid,spent,raw,stability',[
    (1001,0,10010401,None,1300,None),
    (1001,6,10010403,None,1300,None),
    (1048,0,10480401,6,1200,None),
    (1048,6,10480403,1,950,None),
    (1065,0,10650401,6,1800,6),
    (1065,6,10650402,6,2400,6),
    (1065,0,10650701,6,900,6),
    (1065,6,10650703,6,1200,6),
    (1075,0,10750401,6,2000,6),
    (1075,6,10750402,6,2600,6),
    (1083,0,10830701,6,1400,None),
    (1083,6,10830702,6,1400,None),
])
def test_skill_term_exact_components(did,rank,sid,spent,raw,stability):
    r=resolve_doll_skill_term(revision=REVISION,doll_id=did,rank=rank,skill_id=sid,spent_points=spent)
    assert r['raw_coefficient']==raw and r['multiplier']==Decimal(raw)/1000
    assert r['stability_damage']==stability
    profile=doll_combat_profile(revision=REVISION,doll_id=did,rank=rank)
    assert next(s for s in profile['skills'] if s['skill_id']==sid)['skill_damage_term']==r['term']


def test_every_term_is_reachable_from_owner_ranks():
    counts=Counter()
    for did,module in registry.BY_DOLL.items():
        if not did:
            continue
        for rank in range(7):
            for s in doll_combat_profile(revision=REVISION,doll_id=did,rank=rank)['skills']:
                if s['skill_damage_term']:
                    counts[did,s['skill_id']]+=1
    assert set(counts)=={(did,sid) for did,module in registry.BY_DOLL.items() for sid in module.SKILL_TERMS}


def _spend(points=6,spent=6,skill=10650401,rank=0,extra=None):
    return replay_doll_timeline(revision=REVISION,doll_id=1065,rank=rank,key_ids=[],initial_points=points,point_cap=6,initial_cooldowns=[],events=[{'event':'confirmed_skill_spend','skill_id':skill,'occurrence':1,'spent_points':spent}]+(extra or []))


def test_full_spend_and_receipt_order():
    r=_spend(extra=[{'event':'confirmed_external_gain','points':3}])
    assert r['remaining_points']==3
    assert r['events'][0]['skill_receipt']['spend_term']['raw_coefficient']==1800
    assert r['events'][0]['points_before']==6 and r['events'][0]['points_after']==0


@pytest.mark.parametrize('spent',[0,True,-1,5,7,None])
def test_reject_invalid_spend(spent):
    with pytest.raises(ValueError):
        _spend(spent=spent)


def test_reject_wrong_variant_owner_and_repeat():
    with pytest.raises(ValueError):
        _spend(skill=10650402)
    with pytest.raises(ValueError):
        _spend(skill=10480401)
    with pytest.raises(ValueError):
        _spend(extra=[{'event':'confirmed_external_gain','points':6},{'event':'confirmed_skill_spend','skill_id':10650401,'occurrence':1,'spent_points':6}])
    with pytest.raises(ValueError):
        resolve_doll_skill_term(revision=REVISION,doll_id=1001,rank=0,skill_id=10010401,spent_points=1)
