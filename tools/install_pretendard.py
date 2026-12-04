"""Prepare the locally cached Pretendard Variable font for Windows builds.

The source release carries the acquisition recipe and OFL notice, not font bytes.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import struct
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DESTINATION = ROOT / 'src/gfl2tool/resources/fonts/PretendardVariable.ttf'
# Fixed upstream release; archive digest independently published by Homebrew:
# https://formulae.brew.sh/api/cask/font-pretendard.json (1.3.9)
RELEASE_URL = 'https://github.com/orioncactus/pretendard/releases/download/v1.3.9/Pretendard-1.3.9.zip'
RELEASE_SHA256 = '04be351a74d6bf7d60c480a3087e51d185485d35a52023142af1df19eb8c428a'
FONT_MEMBER = 'public/variable/PretendardVariable.ttf'
MAX_ARCHIVE_BYTES = 256 * 1024 * 1024
MAX_FONT_BYTES = 30 * 1024 * 1024



class FontValidationError(ValueError):
    """The supplied file is not the expected OFL-licensed variable font."""


def _u16(data: bytes, offset: int) -> int:
    return struct.unpack_from('>H', data, offset)[0]


def validate_font(data: bytes) -> dict[str, str]:
    """Verify SFNT structure, name/license metadata, and a weight variation axis.

    This is a lightweight integrity/identity check, not a full font sandbox or
    proof of copyright ownership. Windows/Qt still need a real loading test.
    """
    if len(data) < 100_000 or len(data) > 30 * 1024 * 1024:
        raise FontValidationError('폰트 파일 크기가 올바르지 않습니다.')
    if data[:4] not in (b'\x00\x01\x00\x00', b'OTTO'):
        raise FontValidationError('TrueType/OpenType 폰트 헤더가 아닙니다.')
    count = _u16(data, 4)
    if not 1 <= count <= 128 or 12 + 16 * count > len(data):
        raise FontValidationError('폰트 테이블 목록이 손상됐습니다.')
    tables: dict[bytes, tuple[int, int]] = {}
    for index in range(count):
        tag, _checksum, start, size = struct.unpack_from('>4sIII', data, 12 + 16 * index)
        if tag in tables or start > len(data) or size > len(data) - start:
            raise FontValidationError('폰트 테이블이 손상됐습니다.')
        tables[tag] = (start, size)
    if b'name' not in tables or b'fvar' not in tables:
        raise FontValidationError('가변 Pretendard에 필요한 name/fvar 정보가 없습니다.')
    pos, size = tables[b'name']
    if size < 6:
        raise FontValidationError('폰트 이름 테이블이 비정상입니다.')
    record_count, string_offset = _u16(data, pos + 2), _u16(data, pos + 4)
    if 6 + record_count * 12 > size:
        raise FontValidationError('폰트 이름 레코드가 손상됐습니다.')
    names: dict[int, set[str]] = {}
    for index in range(record_count):
        platform, _encoding, _language, name_id, length, offset = struct.unpack_from('>6H', data, pos + 6 + index * 12)
        start = string_offset + offset
        if start > size or length > size - start:
            raise FontValidationError('폰트 이름 문자열이 범위를 벗어났습니다.')
        payload = data[pos + start:pos + start + length]
        try:
            value = payload.decode('utf-16-be' if platform in (0, 3) else 'mac_roman')
        except UnicodeError:
            continue
        names.setdefault(name_id, set()).add(value)
    family = names.get(1, set()) | names.get(4, set())
    licenses = names.get(13, set())
    if not any('Pretendard' in value for value in family):
        raise FontValidationError('Pretendard 폰트가 아닙니다.')
    if not any('SIL Open Font License' in value and '1.1' in value for value in licenses):
        raise FontValidationError('폰트에서 SIL OFL 1.1 고지를 확인할 수 없습니다.')
    fvar, fvar_size = tables[b'fvar']
    if fvar_size < 16:
        raise FontValidationError('가변 폰트 축 정보가 손상됐습니다.')
    axes_offset, axis_count, axis_size = (_u16(data, fvar + 4), _u16(data, fvar + 8), _u16(data, fvar + 10))
    if axis_count < 1 or axis_size < 20 or axes_offset + axis_count * axis_size > fvar_size:
        raise FontValidationError('가변 폰트 축 정보가 비정상입니다.')
    if not any(data[fvar + axes_offset + index * axis_size:fvar + axes_offset + index * axis_size + 4] == b'wght'
               for index in range(axis_count)):
        raise FontValidationError('글자 굵기(wght) 가변축이 없습니다.')
    return {
        'family': sorted(family)[0],
        'version': sorted(names.get(5, {"unknown"}))[0],
        'sha256': hashlib.sha256(data).hexdigest(),
    }


def install(source: Path, *, destination: Path = DESTINATION, replace: bool = False) -> dict[str, str]:
    if source.resolve() == destination.resolve():
        return validate_font(source.read_bytes())
    data = source.read_bytes()
    metadata = validate_font(data)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and not replace:
        existing = destination.read_bytes()
        if existing == data:
            return metadata
        raise FileExistsError('다른 폰트가 이미 설치됐습니다. 교체하려면 --replace를 지정하세요.')
    fd, temporary = tempfile.mkstemp(prefix='.pretendard-', suffix='.tmp', dir=destination.parent)
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, destination)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return metadata


def ensure_font(*, destination: Path = DESTINATION) -> dict[str, str]:
    """Reuse a valid local font or acquire the fixed, checksummed OFL release.

    Download only for a missing/invalid resource. Never extract arbitrary ZIP
    members or replace the local resource before validation succeeds.
    """
    try:
        with destination.open('rb') as stream:
            info = validate_font(stream.read(MAX_FONT_BYTES + 1))
    except (FileNotFoundError, FontValidationError, struct.error):
        pass
    else:
        print('[font] Valid local Pretendard reused.', flush=True)
        return info

    print('[font] Downloading official Pretendard v1.3.9 release...', flush=True)
    with tempfile.TemporaryDirectory(prefix='gf2-pretendard-') as work:
        archive = Path(work) / 'release.zip'
        digest = hashlib.sha256()
        count = 0
        request = urllib.request.Request(RELEASE_URL, headers={'User-Agent': 'GF2Tools-build'})
        with urllib.request.urlopen(request, timeout=45) as response, archive.open('wb') as out:
            while chunk := response.read(1024 * 1024):
                count += len(chunk)
                if count > MAX_ARCHIVE_BYTES:
                    raise FontValidationError('공식 폰트 압축 파일의 크기 제한을 초과했습니다.')
                digest.update(chunk)
                out.write(chunk)
        if digest.hexdigest() != RELEASE_SHA256:
            raise FontValidationError('공식 폰트 압축 파일의 SHA-256이 일치하지 않습니다.')
        print('[font] Release SHA-256 verified.', flush=True)
        with zipfile.ZipFile(archive) as zf:
            matches = [member for member in zf.infolist()
                       if member.filename == FONT_MEMBER and not member.is_dir()]
            if len(matches) != 1 or not 100_000 <= matches[0].file_size <= MAX_FONT_BYTES:
                raise FontValidationError('공식 압축 파일에서 가변 폰트를 확인할 수 없습니다.')
            with zf.open(matches[0]) as member:
                data = member.read(MAX_FONT_BYTES + 1)
            validate_font(data)
        source = Path(work) / 'PretendardVariable.ttf'
        source.write_bytes(data)
        return install(source, destination=destination, replace=True)


def main() -> int:
    parser = argparse.ArgumentParser(description='Automatically prepare or validate PretendardVariable.ttf')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--from-file', type=Path, help='Path to an original PretendardVariable.ttf')
    mode.add_argument('--check', action='store_true', help='Validate the locally installed font without copying')
    mode.add_argument('--ensure', action='store_true', help='Reuse a valid font or download the fixed official release')
    parser.add_argument('--replace', action='store_true', help='Replace a different already installed Pretendard file with --from-file')
    args = parser.parse_args()
    if args.replace and not args.from_file:
        parser.error('--replace requires --from-file')
    try:
        if args.ensure:
            metadata = ensure_font()
        elif args.check:
            metadata = validate_font(DESTINATION.read_bytes())
        else:
            metadata = install(args.from_file, replace=args.replace)
    except (OSError, ValueError, struct.error, zipfile.BadZipFile) as exc:
        print(f'[font] 준비 실패: {exc}', flush=True)
        print('[font] 공식 배포 서버 연결 및 파일 무결성을 확인한 뒤 빌드를 다시 실행하세요.', flush=True)
        return 2
    print(f"Pretendard 확인 완료: {metadata['version']} / SHA-256 {metadata['sha256']}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
