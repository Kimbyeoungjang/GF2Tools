
from gf2_account_import import weapon_property_catalog as wp
from gf2_account_import.reference_data import current
from gf2_account_import.weapon_growth_catalog import limits
from gfl2tool.services.formation_loadouts import FormationLoadouts


def test_weapon_correction_same_normal_loadout_all_legal_ranks():
    engine = FormationLoadouts.__new__(FormationLoadouts)
    engine.snapshot = current()
    model, (level_cap, cap) = next((m, c) for m, c in limits().items() if c[1] >= 6)
    engine.weapons = {'w': dict(item_id=str(model), level=str(level_cap), rank='1',
        level_reference_status='within_observed_positive_range', rank_reference_status='within_observed_positive_range')}
    row = {'weapon':'w', 'parts':{}, 'keys':[]}
    before = engine.contributions(row)['weapon']
    assert all(v is not None for v in before.values())
    for rank in range(1, cap+1):
        engine.weapons['w']['rank'] = str(rank)
        assert engine.contributions(row)['weapon'] == before
    assert not wp.direct_panel_rank_known(engine.weapons['w'], skill_only=False)
    engine.weapons['w'].update(rank='', rank_reference_status='field_absent')
    assert engine.contributions(row)['weapon'] == before
    assert not wp.direct_panel_rank_known(engine.weapons['w'], skill_only=False)
    for rank, status in [(str(cap+1),'within_observed_positive_range'), ('0','within_observed_positive_range'),
                         ('','within_observed_positive_range'), ('1','field_absent')]:
        engine.weapons['w'].update(rank=rank, rank_reference_status=status)
        assert all(v is None for v in engine.contributions(row)['weapon'].values())


def test_copy_and_original_use_own_enhancements_and_explicit_zero():
    engine = FormationLoadouts.__new__(FormationLoadouts)
    engine.snapshot = current()
    engine.keys = {'original': dict(key_id='901070', key_type='2', evolution_observation_status='structure_candidate',
        evolution_option_count_candidate='3', evolution_stat_code_1='29', evolution_stage_candidate_1='10',
        evolution_stat_code_2='10', evolution_stage_candidate_2='10', evolution_stat_code_3='9', evolution_stage_candidate_3='10'),
        'copy': dict(key_id='901070', key_type='2', evolution_observation_status='field_absent', evolution_option_count_candidate='')}
    original = engine.key_contributions('original')
    assert (original[29],original[10],original[9]) == (5,5,5)
    base = engine.key_contributions('copy')
    assert (base[29],base[10],base[9]) == (5,0,0)
    engine.keys['copy']['evolution_observation_status'] = 'explicit_zero'
    assert engine.key_contributions('copy') == base
    assert engine.key_contributions('original') == original
    engine.keys['copy']['evolution_observation_status'] = 'withheld_unrecognized'
    assert all(v is None for v in engine.key_contributions('copy').values())


def test_partial_slot_observations_preserve_known_and_protect_unknown():
    engine = FormationLoadouts.__new__(FormationLoadouts)
    engine.catalog = {'dolls':{'d':1}, 'types':{'1':[1,1,'A'],'2':[1,2,'B'],'3':[1,3,'C'],'4':[1,4,'D']},
                      'parts':{'p1':[1,'P1'],'p2':[2,'P2']}}
    engine.parts = {'a':{'part_id':'p1'}, 'b':{'part_id':'p2'}}
    engine.members = {'1':'d'}
    engine.dolls = {'d':{'weapon_uid':'w'}}
    engine.weapons = {'w':{'owner_reference_status':'verified','equipped_doll_id':'d'}}
    engine.key_slots = {'d':[]}
    engine.weapon_slots = {'w':[dict(attachment_uid=u,wire_position=str(i)) for i,u in enumerate(('a','','b','0'),1)]}
    assert engine.current()['1']['parts'] == {'1':'a','2':'b','3':None,'4':None}
    engine.weapon_slots['w'][1]['attachment_uid']='0'
    assert engine.current()['1']['parts'] == {'1':'a','2':'b','3':'','4':''}
    engine.weapon_slots['w'].pop()
    assert engine.current()['1']['parts'] == {'1':'a','2':'b','3':None,'4':None}
    engine.weapon_slots['w'][1]['attachment_uid']='a'
    assert engine.current()['1']['parts'] == dict.fromkeys(('1','2','3','4'))


def test_current_loadout_single_empty_evidence():
    engine = FormationLoadouts.__new__(FormationLoadouts)
    engine.catalog = {'dolls':{'1008':1}, 'types':{str(i):[1,i,str(i)] for i in range(1,5)},
                      'parts':{str(i):[i,str(i)] for i in range(1,4)}}
    # Catalog type identifiers are strings.
    engine.parts = {str(i):{'part_id':str(i)} for i in range(1,4)}
    engine.members = {'1':'1008'}
    engine.dolls = {'1008':{'weapon_uid':'w'}}
    engine.weapons = {'w':{'owner_reference_status':'verified','equipped_doll_id':'1008'}}
    engine.key_slots = {'1008':[]}
    engine.weapon_slots = {'w':[dict(attachment_uid=u,wire_position=str(i)) for i,u in enumerate(('1','2','3',''),1)]}
    assert engine.current()['1']['parts']['4'] is None
    engine.panel_slot_evidence = {1008:{'weapon_slot_context':{'single_empty_corroborated':True}}}
    assert engine.current()['1']['parts'] == {'1':'1','2':'2','3':'3','4':''}
    engine.weapon_slots['w'].pop()
    assert engine.current()['1']['parts']['4'] is None
