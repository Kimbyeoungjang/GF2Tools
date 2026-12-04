import json
from gfl2tool.services.remote_assets import equipment_icon_path
from gfl2tool.services.calculator_account_state import INGREDIENT_IDS, PERMANENT_DISH_ITEMS
from gfl2tool.cooking import load_permanent_dishes


def test_model_namespaces_and_missing_assets(tmp_path):
    p = tmp_path / 'remote-api-cache/site/api/v1/images.json'
    p.parent.mkdir(parents=True)
    def row(kind, ident, name, category='icons', variant='default'):
        return dict(category=category, entity_type=kind, entity_id=ident,
                    variant=variant, path=f'../../assets/{category}/{name}.webp', sha256='a'*64)
    p.write_text(json.dumps({'items': [row('item', 42, 'item'), row('weapon', 42, 'weapon', 'weapons', 'icon'),
        row('common_key', 42, 'key'), row('combined_key', 43, 'combined'),
        row('common_key', 44, 'one'), row('combined_key', 44, 'two'),
        row('item', 2101201, 'chip'), row('weapon', 45, 'bad', 'weapons', 'skin'),
        row('weapon', 46, 'one', 'weapons', 'icon'), row('weapon', 46, 'two', 'weapons', 'icon')]}))
    assert equipment_icon_path(tmp_path,'weapon','42').name == 'weapon.webp'
    assert equipment_icon_path(tmp_path,'keys',42).name == 'key.webp'
    assert equipment_icon_path(tmp_path,'keys',43).name == 'combined.webp'
    assert equipment_icon_path(tmp_path,'keys',44) is None
    assert equipment_icon_path(tmp_path,'parts',42) is None
    assert equipment_icon_path(tmp_path,'support','2101201').name == 'chip.webp'
    assert equipment_icon_path(tmp_path,'support',999) is None
    assert equipment_icon_path(tmp_path,'weapon',45) is None
    assert equipment_icon_path(tmp_path,'weapon',46) is None
    p.with_name('weapons.json').write_text(json.dumps({'items': [{'id':46,'assets':{'image':'assets/weapons/two.webp'}}]}))
    assert equipment_icon_path(tmp_path,'weapon',46).name == 'two.webp'
    assert equipment_icon_path(tmp_path,'cores',42) is None
    assert equipment_icon_path(tmp_path,'item',True) is None


def test_dishes_use_game_ids_not_external_recipe_ids():
    rows = load_permanent_dishes()
    assert set(PERMANENT_DISH_ITEMS) == {r['effect'] for r in rows}
    assert len({item_id for item_id, _ in PERMANENT_DISH_ITEMS.values()}) == len(rows)
    assert all(1741000 < item_id < 1741100 for item_id, _ in PERMANENT_DISH_ITEMS.values())
    assert len(INGREDIENT_IDS) == 11
    assert PERMANENT_DISH_ITEMS['산성 보너스'] == (1741045, '산초향 고구마 빵')
    assert INGREDIENT_IDS['토마토'] == 1731010


def test_combo_uses_model_data_not_label_and_preserves_selection(monkeypatch):
    import os
    import pytest
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QObject, Signal
    from gfl2tool.qtui.asset_icons import AssetComboBox, ICON_PATH_ROLE
    app = QApplication.instance() or QApplication([])
    class Loader(QObject):
        imageReady = Signal(str, object)
        def __init__(self):
            super().__init__(); self.paths=[]
        def pixmap(self, path, size):
            self.paths.append(path); return None
    loader = Loader(); combo = AssetComboBox(loader)
    combo.add_asset('같은 이름', 'uid1', 'a.webp')
    combo.add_asset('같은 이름', 'uid2', 'b.webp')
    combo.setCurrentIndex(1)
    assert combo.currentData() == 'uid2'
    assert combo.currentData(ICON_PATH_ROLE) == 'b.webp'
    assert loader.paths[-1] == 'b.webp'
    combo.close()


def test_core_icon_uses_explicit_doll_link_not_item_id(tmp_path):
    from gfl2tool.services.remote_assets import doll_core_icon_path
    p=tmp_path/'remote-api-cache/site/api/v1/images.json'; p.parent.mkdir(parents=True)
    def row(kind, name):
        return dict(category='icons',entity_type=kind,entity_id=1,path=f'../../assets/icons/{name}.webp',sha256='a'*64)
    p.write_text(json.dumps({'items':[row('item','item'),row('remolding_core','core')]}))
    ref=p.with_name('account_reference.json'); ref.write_text(json.dumps({'core_links':[{'id':1001,'core_id':1}]}))
    assert doll_core_icon_path(tmp_path,1001).name=='core.webp'
    assert doll_core_icon_path(tmp_path,1) is None
    ref.write_text(json.dumps({'core_links':[{'id':1001,'core_id':1},{'id':1001,'core_id':2}]}))
    assert doll_core_icon_path(tmp_path,1001) is None
