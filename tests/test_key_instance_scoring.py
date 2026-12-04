from decimal import Decimal
from gfl2tool.services.account_reference import empty_reference, instance_key_properties, common_key_contribution
from gfl2tool.services.key_allocation import ATTACK_RATIO, CRIT_INDEX, allocate_keys, instance_score_properties, score_uids
from gfl2tool.services.formation_loadouts import FormationLoadouts
from gf2_account_import.reference_data import current


def key(model=901070, stage=10, status='structure_candidate'):
    return dict(key_id=model, key_type='2', evolution_observation_status=status,
                evolution_option_count_candidate='3', evolution_stat_code_1='29', evolution_stage_candidate_1='10',
                evolution_stat_code_2='10', evolution_stage_candidate_2='10',
                evolution_stat_code_3='9', evolution_stage_candidate_3=str(stage))


def test_screen_corroborated_overlay_and_copy():
    static = {'id':901070, 'property_raw':{'29':50}}
    original = key()
    copy = dict(key_id=901070,key_type='2',evolution_observation_status='field_absent')
    assert instance_score_properties(static, original, CRIT_INDEX)=={'2':0,'29':5,'9':5,'10':5}
    assert instance_score_properties(static, copy, CRIT_INDEX)=={'2':0,'29':5,'9':0,'10':0}
    e=FormationLoadouts.__new__(FormationLoadouts); e.snapshot=current()
    e.keys={'original':{**original,'key_id':'901070'},'copy':{**copy,'key_id':'901070'}}
    for uid,row in [('original',original),('copy',copy)]:
        assert all(v==e.key_contributions(uid)[int(f)] for f,v in instance_key_properties(static,row).items())
    p=empty_reference(); p.update(source_table_version='1212770',common_key_properties=[static])
    imported={'dolls':{'1':{'common_key_uids':[1,2]}},'common_keys_by_uid':{'1':original,'2':copy}}
    assert common_key_contribution(p,imported,1)['9']==5
    assert common_key_contribution(p,imported,1)['29']==10


def test_unknown_enhancement_blocks_only_relevant_objective():
    static={'id':901070,'property_raw':{'29':50}}
    row=key(stage=2)
    assert instance_score_properties(static,row,ATTACK_RATIO) is None
    assert instance_score_properties(static,row,CRIT_INDEX) is None
    row.update(evolution_option_count_candidate='1',evolution_stat_code_1='9',evolution_stage_candidate_1='2')
    assert instance_score_properties(static,row,ATTACK_RATIO)=={'29':5}
    assert instance_score_properties(static,row,CRIT_INDEX) is None
    row.update(evolution_stat_code_1='30')
    assert instance_score_properties(static,row,CRIT_INDEX)=={'2':0,'29':5,'9':0,'10':0}
    row.update(evolution_stat_code_1='1')
    assert instance_key_properties(static,row) is None


def test_attack_allocation_excludes_unverified_attack_enhancement():
    p=empty_reference(); p.update(source_table_version='1212770',common_key_properties=[{'id':901070,'property_raw':{'29':50}},{'id':91001,'property_raw':{'29':40}}])
    imported={'dolls':{'1':{'common_key_uids':[1]}},'common_keys_by_uid':{'1':{'key_id':91001},'2':key(stage=2)}}
    assert allocate_keys(p,imported,[(1,60)])['rows'][0]['new_uids']==['1']
    imported['common_keys_by_uid']['2']=key()
    assert allocate_keys(p,imported,[(1,60)])['rows'][0]['new_uids']==['2']
    imported['common_keys_by_uid']['2']=key(stage=2)
    assert score_uids(p,imported['common_keys_by_uid'],['2'],base={},objective=ATTACK_RATIO) is None
