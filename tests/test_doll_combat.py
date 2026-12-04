import hashlib
import json
from collections import Counter

import pytest

from gfl2tool.services.combat_key_catalog import KEY_CATALOG
from gfl2tool.services.combat_key_effects import REVISION, resolve_key_effects
from gfl2tool.services.doll_combat import registry
from gfl2tool.services.doll_combat.profile import doll_combat_profile, replay_doll_timeline


def test_migrated_rules_unchanged():
    # Canonical digest of RC151's six original collections before migration.
    old = {'effects': registry.KEY_EFFECTS, 'partial': sorted(registry.PARTIAL_KEYS),
           'start': sorted(registry.START_KEYS), 'events': registry.KEY_EVENTS,
           'limits': registry.TURN_LIMITS, 'cooldowns': registry.COOLDOWN_RULES}
    assert hashlib.sha256(json.dumps(old,sort_keys=True,ensure_ascii=False).encode()).hexdigest() == '15a07c5f9cf5730a72e2bb1ffd08f1b55dca2c613b54a5b135639f6d27de8712'
    assert len(registry.KEY_EFFECTS)==149
    assert sum(map(len,registry.KEY_EFFECTS.values()))==161
    assert len(registry.START_KEYS)+len(registry.KEY_EVENTS)==41
    assert len(registry.COOLDOWN_RULES)==5


def test_module_ownership_and_shared_keys():
    assert len(registry.BY_DOLL)==68
    counts=Counter()
    for did,module in registry.BY_DOLL.items():
        for name in ('KEY_EFFECTS','KEY_EVENTS','COOLDOWN_RULES','HIT_GUARDS','PROPERTY_ELEMENTS','REQUIRES_EFFECTS','TURN_LIMITS','PARTIAL_KEYS','START_KEYS'):
            for kid in getattr(module,name):
                assert did==(0 if KEY_CATALOG[kid][0]==2 else KEY_CATALOG[kid][3])
                counts[name,kid]+=1
    assert max(counts.values())==1
    assert len(registry.BY_DOLL[0].KEY_EFFECTS)==55


def test_all_ranks_and_reference_positions():
    totals=Counter()
    for did in registry.BY_DOLL:
        if not did:
            continue
        for rank in range(7):
            p=doll_combat_profile(revision=REVISION,doll_id=did,rank=rank)
            totals['profiles']+=1
            totals['skills']+=len(p['skills'])
            totals['gain']+=sum(s['skill_gain_rule'] is not None for s in p['skills'])
            totals['links']+=len(p['rank_key_skill_references'])
            assert p['module']==registry.BY_DOLL[did].__name__.rsplit('.',1)[-1]
            assert all(k['source_doll_id']==did and not k['transferable'] for k in p['personal_keys'])
            assert all(k['source_doll_id']==did and k['transferable'] for k in p['originated_common_keys'])
            assert p['shared_common_key_count']==158
    assert totals=={'profiles':469,'skills':2009,'gain':126,'links':14}
    assert len(registry.SKILL_GAINS)==38


def _timeline(did=1024,rank=6,keys=None,events=None,cooldowns=None,points=0,cap=6):
    return replay_doll_timeline(revision=REVISION,doll_id=did,rank=rank,key_ids=keys or [],
                                initial_points=points,point_cap=cap,initial_cooldowns=cooldowns or [],events=events or [])


def _receipt(sid,number=1,**extra):
    return {'event':'confirmed_skill_gain','skill_id':sid,'occurrence':number,**extra}


def test_cheeta_rank_variant_and_combined_cooldown():
    p=doll_combat_profile(revision=REVISION,doll_id=1024,rank=0)
    sid=next(s['skill_id'] for s in p['skills'] if s['skill_gain_rule'])
    assert sid==10240401
    r=_timeline(rank=0,events=[_receipt(sid,recipient_count=4)])
    assert r['remaining_points']==4
    r=_timeline(keys=[921024],events=[_receipt(10240403,recipient_count=4),
              {'event':'key_cooldown','key_id':921024,'skill_id':10240403,'occurrence':1}],
              cooldowns=[{'skill_id':10240403,'remaining':4}])
    assert r['remaining_points']==6 and r['wasted_gain']==2 and r['cooldowns'][0]['remaining']==2
    assert r['events'][0]['skill_receipt']['points_per_receipt']==2


def test_fixed_and_per_enemy_gains():
    assert _timeline(did=1001,events=[_receipt(10010702)])['remaining_points']==2
    assert _timeline(did=1050,events=[_receipt(10500502,recipient_count=3)])['remaining_points']==3


def test_transferable_key_origin_not_owner():
    kid=next(i for i,v in KEY_CATALOG.items() if v[0]==2 and v[3] not in (0,1024))
    assert _timeline(keys=[kid])['remaining_points']==0
    with pytest.raises(ValueError,match='전용'):
        _timeline(keys=[200103])


@pytest.mark.parametrize('case',['wrong_rank','wrong_doll','extra_count','missing_count','bool_count','zero_count','dup','wrong_cd','bad_rank','bad_id','bool_id'])
def test_invalid_doll_receipts(case):
    kw={'events':[_receipt(10240403,recipient_count=2)]}
    if case=='wrong_rank': kw['rank']=0
    elif case=='wrong_doll': kw['events']=[_receipt(10010702)]
    elif case=='extra_count': kw.update(did=1001,events=[_receipt(10010702,recipient_count=2)])
    elif case=='missing_count': kw['events']=[_receipt(10240403)]
    elif case=='bool_count': kw['events']=[_receipt(10240403,recipient_count=True)]
    elif case=='zero_count': kw['events']=[_receipt(10240403,recipient_count=0)]
    elif case=='dup': kw['events']*=2
    elif case=='wrong_cd': kw['cooldowns']=[{'skill_id':10240401,'remaining':0}]
    elif case=='bad_rank': kw['rank']=None
    elif case=='bad_id': kw['did']=9999
    elif case=='bool_id': kw['did']=True
    with pytest.raises(ValueError):
        _timeline(**kw)


@pytest.mark.parametrize('kid,predicates',list(registry.HIT_GUARDS.items()))
def test_migrated_guards_reject_same_states(kid,predicates):
    rules=registry.KEY_EFFECTS[kid]
    confirmations={f'{kid}:{bid}':cap if cap>1 else True for bid,_,_,_,cap,_ in rules}
    for field,op,val,default in predicates:
        if op=='not_in': invalid='__invalid__'
        elif op=='ne': invalid=999
        else: invalid=val
        with pytest.raises(ValueError,match='타격 상태 불일치'):
            resolve_key_effects(revision=REVISION,key_ids=[kid],confirmations=confirmations,hit_state={field:invalid})
