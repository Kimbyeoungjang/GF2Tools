"""RC23: bounded metadata classification; never rejects successful old import."""
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from gfl2tool.services.exporter_version import inspect_exporter_bundle


def _bundle(path: Path, version=None, with_csv=False, *, schema="gfl2-user-csv-backup"):
    manifest = {"schema_id": schema, "schema_version": 1}
    if version is not None:
        manifest["exporter_version"] = version
    with ZipFile(path, "w") as archive:
        for name in ("dolls.csv", "remoldings.csv", "formations.csv"):
            archive.writestr(name, "")
        if with_csv:
            archive.writestr("account_status.csv", "format_version,section,status\n")
        archive.writestr("manifest.json", json.dumps(manifest))
    return path


@pytest.mark.parametrize("version,expected", [(None, True),("1.5.0", True),("1.5.2", True),("1.6.0", False),("v1.6.1",False),("2.0.0",False)])
def test_versioned_legacy_detection(tmp_path,version,expected):
    info=inspect_exporter_bundle(_bundle(tmp_path/"b.zip",version=version))
    assert info.is_exporter and info.legacy is expected


def test_new_optional_csv_without_exporter_version_is_current(tmp_path):
    info=inspect_exporter_bundle(_bundle(tmp_path/"b.zip",with_csv=True))
    assert info.is_exporter and not info.legacy


def test_version_takes_precedence_over_missing_optional_packets(tmp_path):
    info=inspect_exporter_bundle(_bundle(tmp_path/"b.zip",version="1.6.0"))
    assert not info.legacy


def test_unrelated_backup_is_not_exporter(tmp_path):
    info=inspect_exporter_bundle(_bundle(tmp_path/"b.zip",schema="custom"))
    assert not info.is_exporter


def test_manifest_bomb_rejected(tmp_path):
    p=tmp_path/"bad.zip"
    with ZipFile(p,"w") as z:
        for name in ("dolls.csv","remoldings.csv","formations.csv"):
            z.writestr(name,"")
        z.writestr("manifest.json","X"*1_048_577)
    with pytest.raises(ValueError,match="크기"):
        inspect_exporter_bundle(p)


def test_legacy_notice_opens_release_only_if_user_clicks(tmp_path, monkeypatch):
    """UI copy is actionable, not an automatic external navigation."""
    pytest.importorskip("PySide6", reason="Qt UI test requires PySide6 installed")
    from gfl2tool.qtui.pages import data_sync
    archive = _bundle(tmp_path / "old.zip")
    opened=[]
    dialog_instances=[]

    class FakeMessage:
        class Icon:
            Information=1
        class ButtonRole:
            AcceptRole=1
            RejectRole=2
        def __init__(self,*_args):
            self.accept=object()
            self.selected=None
            dialog_instances.append(self)
        def setWindowTitle(self,*a):pass
        def setIcon(self,*a):pass
        def setText(self,*a):pass
        def setInformativeText(self,*a):pass
        def addButton(self,label,role):
            if role==1:return self.accept
            return object()
        def exec(self):self.selected=self.accept
        def clickedButton(self):return self.selected

    monkeypatch.setattr(data_sync,"QMessageBox",FakeMessage)
    monkeypatch.setattr(data_sync.QDesktopServices,"openUrl",lambda url:opened.append(url.toString()))
    data_sync.DataSyncPage._suggest_exporter_update(None,archive)
    assert opened == ["https://github.com/Kimbyeoungjang/GF2-csv_exporter/releases"]
    assert len(dialog_instances)==1
    data_sync.DataSyncPage._suggest_exporter_update(None,_bundle(tmp_path/"new.zip",with_csv=True))
    assert len(dialog_instances)==1
