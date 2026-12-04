"""RC5: Table-backed OCR identity, bounded screenshots and review safety."""
from pathlib import Path
from types import SimpleNamespace
from PIL import Image
import pytest

from gfl2tool import reference
from gfl2tool.services import ocr_import
from gfl2tool.tactic_image_import import _known_unit_initials, _ocr_unit_cell, DetectedBoard


@pytest.mark.parametrize("text,expected,excluded", [
    ("네메시스·연광 Lv.60", 1075, 1008),
    ("모신나강 Lv.60", 1033, 1026),
    ("페리티아 Lv.60", 1021, 1053),
    ("네메시스 Lv.60", 1008, 1075),
    ("페리 Lv.60", 1053, 1021),
    ("OTs-14 Lv.60", 1074, 1075),
])
def test_longest_doll_names_win_over_prefixes(text, expected, excluded):
    dolls, _ = ocr_import.parse_inventory_ocr(text)
    assert expected in {x.doll_id for x in dolls}
    assert excluded not in {x.doll_id for x in dolls}


def test_doll_names_dedupe_multi_pass_but_keep_independent_names():
    dolls, _ = ocr_import.parse_inventory_ocr(
        "콜레다 Lv.60\n페일린 Lv.60\n--- OCR 보조 패스 ---\n페일린 Lv.60\n콜레다 Lv.60"
    )
    assert {x.doll_id for x in dolls} == {1078, 1079}
    assert len(dolls) == 2


def test_doll_names_never_fabricated_across_lines():
    # The original parser stripped all line boundaries, inventing a long name.
    dolls, _ = ocr_import.parse_inventory_ocr("네메시스\n연광")
    assert {x.doll_id for x in dolls} == {1008}


def test_ambiguous_catalog_alias_not_assigned_to_one_doll(monkeypatch):
    monkeypatch.setattr(reference, 'bundled_doll_display_names', lambda: {9001: '테스트인형', 9002: '테스트인형'})
    monkeypatch.setattr(reference, 'bundled_dolls', lambda: {})
    monkeypatch.setattr(reference, 'program_dolls', lambda: {})
    dolls, _ = ocr_import.parse_inventory_ocr('테스트인형')
    assert dolls == []


def test_live_updated_table_supplies_names_and_initials(monkeypatch):
    monkeypatch.setattr(reference, 'bundled_doll_display_names', lambda: {9001: '출시후인형'})
    monkeypatch.setattr(reference, 'bundled_dolls', lambda: {9001: '출시후인형'})
    monkeypatch.setattr(reference, 'program_dolls', lambda: {9001: {'name_ko': '출시후인형'}})
    dolls, _ = ocr_import.parse_inventory_ocr('출시후인형 Lv.60')
    assert [x.doll_id for x in dolls] == [9001]
    assert '출' in _known_unit_initials()


def test_ocr_preprocess_avoids_oversized_upscaled_image(tmp_path):
    image = tmp_path / 'full.png'
    Image.new('RGB', (3900, 2100), 'white').save(image)
    variants = ocr_import._prepared_variants(image)
    assert len(variants) == 3
    assert variants[0][0].width * variants[0][0].height <= ocr_import.MAX_OCR_WORK_PIXELS + 5000


def test_ocr_preprocess_rejects_oversized_header_without_decoding(tmp_path):
    image = tmp_path / 'full.png'
    Image.new('RGB', (32, 32), 'white').save(image)
    # Small synthetic image is enough to validate the image-size gate with a
    # temporarily tighter ceiling, no enormous test allocation.
    old = ocr_import.MAX_OCR_SOURCE_PIXELS
    ocr_import.MAX_OCR_SOURCE_PIXELS = 900
    try:
        with pytest.raises(ValueError, match='크기'):
            ocr_import._prepared_variants(image)
    finally:
        ocr_import.MAX_OCR_SOURCE_PIXELS = old


def test_ocr_wordlist_is_passed_as_tesseract_option(monkeypatch):
    seen = []
    def fake_run(argv, **kwargs):
        seen.append(list(argv))
        idx = argv.index('--user-words')
        words = Path(argv[idx+1]).read_text(encoding='utf-8')
        assert '네메시스' in words
        return SimpleNamespace(returncode=0, stdout='네메시스', stderr='')
    monkeypatch.setattr(ocr_import.subprocess, 'run', fake_run)
    image = Image.new('L', (32, 32), 'white')
    assert ocr_import._run_ocr_variant('tesseract', image, language='kor+eng', psm=6,
                      user_words=ocr_import._doll_ocr_vocabulary()) == '네메시스'
    assert '--user-words' in seen[0]


def test_one_syllable_unit_names_are_only_a_hint(monkeypatch):
    # Same initial syllable can belong to many Dolls. The board's one-character
    # label must not be replaced by a fabricated full Doll identity.
    from gfl2tool import tactic_image_import as tactic
    assert '네' in tactic._known_unit_initials()
    assert 'O' in tactic._known_unit_initials()
    assert not hasattr(tactic.TacticMarker, 'doll_id')


def test_optimizer_does_not_silently_drop_unknown_or_duplicate_dolls(tmp_path):
    from gfl2tool.repository import Repository
    from gfl2tool.services.optimizer import EquipmentOptimizer
    with Repository(tmp_path / 'opt.db') as repo:
        optimizer = EquipmentOptimizer(repo)
        with pytest.raises(ValueError, match='등록되지 않은 인형 규칙'):
            optimizer.allocate_remoldings(['nemesis', 'misspelled_not_a_doll'])
        result = optimizer.allocate_remoldings(['nemesis', 'nemesis'])
        assert [row['character_key'] for row in result['rows']] == ['nemesis']
