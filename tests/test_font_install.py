"""RC35 user-owned font installation and source-package safety checks."""
import importlib.util
import json
from pathlib import Path
import zipfile

import pytest

from tools.install_pretendard import FontValidationError, install, validate_font

ROOT = Path(__file__).resolve().parents[1]
FONT_PATH = ROOT / 'src/gfl2tool/resources/fonts/PretendardVariable.ttf'


def _packager():
    spec = importlib.util.spec_from_file_location('gf2_packager_rc35', ROOT / 'tools/package_release.py')
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_source_package_ignores_locally_installed_font_and_owns_its_path(tmp_path):
    packager = _packager()
    font = Path('src/gfl2tool/resources/fonts/PretendardVariable.ttf')
    assert packager.ignored(ROOT / font)
    files = [p for p in ROOT.rglob('*') if p.is_file() and not packager.ignored(p)]
    manifest = json.loads(packager.source_manifest(packager.package_version(), files))
    assert font.as_posix() in manifest['owned']
    assert font.as_posix() not in manifest['files']
    zipped, *_ = packager.package(packager.package_version(), tmp_path)
    with zipfile.ZipFile(zipped) as archive:
        assert not any(name.lower().endswith(('.ttf', '.otf', '.ttc')) for name in archive.namelist())
        assert 'tools/install_pretendard.py' in archive.namelist()
        assert 'licenses/Pretendard-OFL-1.1.txt' in archive.namelist()
        content = json.loads(archive.read('release-source.json'))
        assert font.as_posix() in content['owned']
        assert font.as_posix() not in content['files']


def test_source_audit_does_not_require_local_font(monkeypatch):
    packager = _packager()
    monkeypatch.setattr(packager, '_bundled_font_files', lambda: [])
    release = packager.audit(packager.package_version())
    binary = packager.audit(packager.package_version(), require_font=True)
    assert not release['failures']
    assert any('font' in x for x in binary['failures'])


def test_reject_invalid_binary_and_other_font(tmp_path):
    with pytest.raises(FontValidationError):
        validate_font(b'not a font')
    source = tmp_path / 'other.ttf'
    source.write_bytes(b'x' * 120_000)
    with pytest.raises(FontValidationError):
        install(source, destination=tmp_path / 'target.ttf')
    assert not (tmp_path / 'target.ttf').exists()


def test_install_from_supplied_font_refuses_overwrite(tmp_path):
    if not FONT_PATH.is_file():
        pytest.skip('Actual font is local-only, not part of source release')
    destination = tmp_path / 'PretendardVariable.ttf'
    meta = install(FONT_PATH, destination=destination)
    assert destination.read_bytes() == FONT_PATH.read_bytes()
    assert meta['sha256'] == validate_font(destination.read_bytes())['sha256']
    assert install(FONT_PATH, destination=destination) == meta
    destination.write_text('different', encoding='utf-8')
    with pytest.raises(FileExistsError):
        install(FONT_PATH, destination=destination)
    install(FONT_PATH, destination=destination, replace=True)
    assert destination.read_bytes() == FONT_PATH.read_bytes()


def _mock_release(monkeypatch, *, member=None, payload=None):
    import hashlib
    import io
    from tools import install_pretendard as font

    # Synthetic bytes, not a usable font. Exercise the acquisition pipeline
    # separately from SFNT validation, which has its own tests above.
    data = b'synthetic-font-data' * 7000 if payload is None else payload
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(member or font.FONT_MEMBER, data)
        zf.writestr('../must-not-extract.txt', b'ignored')
    archive = buf.getvalue()
    monkeypatch.setattr(font, 'RELEASE_SHA256', hashlib.sha256(archive).hexdigest())
    calls = []

    def download(request, **kwargs):
        calls.append(request.full_url)
        assert kwargs['timeout'] > 0
        return io.BytesIO(archive)

    def validate(raw):
        if raw != data or raw == b'invalid':
            raise FontValidationError('invalid synthetic fixture')
        return {'family': 'Pretendard Variable', 'version': 'synthetic',
                'sha256': hashlib.sha256(raw).hexdigest()}

    monkeypatch.setattr(font.urllib.request, 'urlopen', download)
    monkeypatch.setattr(font, 'validate_font', validate)
    return font, data, calls


def test_ensure_downloads_once_and_reuses(tmp_path, monkeypatch):
    font, data, calls = _mock_release(monkeypatch)
    path = tmp_path / 'fonts' / 'PretendardVariable.ttf'
    first = font.ensure_font(destination=path)
    assert path.read_bytes() == data
    assert font.ensure_font(destination=path) == first
    assert calls == [font.RELEASE_URL]
    assert list(tmp_path.rglob('*')) == [path.parent, path]


def test_ensure_replaces_invalid_only_after_verification(tmp_path, monkeypatch):
    font, data, _ = _mock_release(monkeypatch)
    path = tmp_path / 'PretendardVariable.ttf'
    path.write_bytes(b'invalid')
    font.ensure_font(destination=path)
    assert path.read_bytes() == data


def test_ensure_wrong_checksum_preserves_existing_file(tmp_path, monkeypatch):
    font, _, _ = _mock_release(monkeypatch)
    monkeypatch.setattr(font, 'RELEASE_SHA256', '0' * 64)
    path = tmp_path / 'PretendardVariable.ttf'
    path.write_bytes(b'invalid')
    with pytest.raises(FontValidationError, match='SHA-256'):
        font.ensure_font(destination=path)
    assert path.read_bytes() == b'invalid'


def test_ensure_missing_member_never_creates_font(tmp_path, monkeypatch):
    font, _, _ = _mock_release(monkeypatch, member='other/PretendardVariable.ttf')
    path = tmp_path / 'PretendardVariable.ttf'
    with pytest.raises(FontValidationError):
        font.ensure_font(destination=path)
    assert not path.exists()


def test_ensure_network_failure_never_creates_font(tmp_path, monkeypatch):
    from tools import install_pretendard as font
    def unavailable(*args, **kwargs):
        raise OSError('network unavailable')
    monkeypatch.setattr(font.urllib.request, 'urlopen', unavailable)
    path = tmp_path / 'PretendardVariable.ttf'
    with pytest.raises(OSError):
        font.ensure_font(destination=path)
    assert not path.exists()


def test_ensure_oversized_download_rejected(tmp_path, monkeypatch):
    font, _, _ = _mock_release(monkeypatch)
    monkeypatch.setattr(font, 'MAX_ARCHIVE_BYTES', 1)
    path = tmp_path / 'PretendardVariable.ttf'
    with pytest.raises(FontValidationError):
        font.ensure_font(destination=path)
    assert not path.exists()


def test_auto_prepare_before_preflight_and_direct_build():
    batch = (ROOT / 'build_release.bat').read_text()
    assert batch.index('tools\\install_pretendard.py --ensure') < batch.index('tools\\check_windows_release_env.py')
    assert 'tools\\install_pretendard.py --ensure\nif errorlevel 1 goto :fail' in batch
    builder = (ROOT / 'tools/build_executable.py').read_text()
    assert builder.index('    ensure_font()') < builder.index('audit(version, require_font=True)')
