from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections import defaultdict
from typing import Any

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

# Upper bounds for screenshot OCR; resizing three huge image variants at once
# previously allocated hundreds of MB on 4K/8K captures.
MAX_OCR_SOURCE_PIXELS = 64_000_000
MAX_OCR_WORK_PIXELS = 18_000_000

from .. import reference
from ..runtime_paths import install_root


@dataclass(frozen=True)
class OcrDollCandidate:
    doll_id: int
    name: str
    level: int = 60
    rank: int = 1


@dataclass(frozen=True)
class OcrOptionCandidate:
    option_key: str
    name: str
    level: int
    factor_type: str
    element_type: str
    source_line: str


@dataclass
class ContinuousOcrGate:
    """Debounce repeated screen captures without getting stuck on UI animation.

    ``observe`` waits for a genuinely changed frame to settle, but forces a
    capture after ``max_settle_seconds`` when tiny animated pixels keep moving.
    The last OCR signature remains the duplicate guard, so the forced settle
    cannot repeatedly OCR the exact same remolding.
    """

    change_threshold: float = 1.25
    settle_threshold: float = 3.2
    stable_seconds: float = 0.45
    max_settle_seconds: float = 2.0
    last_seen: bytes | None = None
    last_ocr: bytes | None = None
    candidate: bytes | None = None
    changed_since: float | None = None
    stable_since: float | None = None

    @staticmethod
    def delta(left: bytes | None, right: bytes | None) -> float:
        if left is None or right is None or len(left) != len(right) or not left:
            return 255.0
        return sum(abs(a - b) for a, b in zip(left, right)) / len(left)

    def reset(self) -> None:
        self.last_seen = None
        self.last_ocr = None
        self.candidate = None
        self.changed_since = None
        self.stable_since = None

    def mark_ocr(self, signature: bytes) -> None:
        self.last_ocr = signature
        self.last_seen = signature
        self.candidate = None
        self.changed_since = None
        self.stable_since = None

    def settling_elapsed(self, now: float) -> float:
        if self.changed_since is None:
            return 0.0
        return max(0.0, float(now) - float(self.changed_since))

    def observe(self, signature: bytes, now: float) -> tuple[str, float]:
        if self.last_seen is None:
            self.last_seen = signature
            self.candidate = signature
            self.changed_since = now
            self.stable_since = now
            return "stabilizing", 255.0

        frame_delta = self.delta(signature, self.last_seen)
        self.last_seen = signature
        from_last_ocr = self.delta(signature, self.last_ocr)

        # Only classify a frame as unchanged while no transition is active.
        # During a real page transition the animation can briefly resemble the
        # previous frame again. The old implementation cancelled the transition
        # at that point, resetting changed_since forever on some GF2 screens.
        # Once a meaningful change has started, keep tracking it until the new
        # page settles or max_settle_seconds forces a capture. This also lets
        # two distinct remoldings with identical visible stats be captured when
        # the navigation animation proves that the user moved to another item.
        if self.candidate is None:
            if self.last_ocr is not None and from_last_ocr < self.change_threshold:
                return "unchanged", from_last_ocr
            self.candidate = signature
            self.changed_since = now
            self.stable_since = now
            return "changed", from_last_ocr

        if frame_delta <= self.settle_threshold:
            if self.stable_since is None:
                self.stable_since = now
        else:
            # The screen is still moving. Keep the original changed_since so a
            # perpetual animation cannot extend stabilization indefinitely.
            self.stable_since = now
        self.candidate = signature

        stable_for = now - (self.stable_since if self.stable_since is not None else now)
        settling_for = self.settling_elapsed(now)
        if stable_for >= self.stable_seconds or settling_for >= self.max_settle_seconds:
            return "ready", from_last_ocr
        return "stabilizing", from_last_ocr


def _project_root() -> Path:
    return install_root()


def find_tesseract() -> str | None:
    configured = str(os.environ.get("GFL2_TESSERACT_EXE") or "").strip()
    bundled_root = _project_root() / "ocr" / "engine"
    local_root = _project_root() / ".gfl2_runtime" / "ocr" / "engine"
    candidates = [configured]
    for name in ("tesseract.exe", "tesseract"):
        bundled = bundled_root / name
        if bundled.is_file():
            candidates.append(str(bundled))
    for name in ("tesseract.exe", "tesseract"):
        direct = local_root / name
        if direct.is_file():
            candidates.append(str(direct))
    if local_root.is_dir():
        try:
            candidates.extend(str(path) for path in local_root.rglob("tesseract.exe"))
        except OSError:
            pass
    candidates.append(shutil.which("tesseract") or "")
    if os.name == "nt":
        candidates.extend(
            [
                r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
                str(Path.home() / "AppData/Local/Programs/Tesseract-OCR/tesseract.exe"),
            ]
        )
    for raw in candidates:
        if raw and Path(raw).is_file():
            return str(Path(raw))
    return None




def ocr_subprocess_kwargs() -> dict[str, object]:
    """Keep Tesseract subprocesses invisible in Windows GUI builds."""
    if os.name != "nt":
        return {}
    kwargs: dict[str, object] = {
        "creationflags": int(getattr(subprocess, "CREATE_NO_WINDOW", 0)),
    }
    startup_cls = getattr(subprocess, "STARTUPINFO", None)
    if startup_cls is not None:
        startup = startup_cls()
        startup.dwFlags |= int(getattr(subprocess, "STARTF_USESHOWWINDOW", 0))
        startup.wShowWindow = 0
        kwargs["startupinfo"] = startup
    return kwargs

_engine_status_cache: tuple[str, float, dict[str, Any]] | None = None


def ocr_engine_status(*, refresh: bool = False) -> dict[str, Any]:
    """Avoid synchronous --list-langs on every OCR completion in the GUI."""
    global _engine_status_cache
    executable = find_tesseract()
    now = time.monotonic()
    def snapshot(value: dict[str, Any]) -> dict[str, Any]:
        return {**value, "languages": list(value.get("languages") or [])}

    if not refresh and _engine_status_cache is not None:
        path, checked_at, value = _engine_status_cache
        if path == (executable or "") and now - checked_at < 30:
            return snapshot(value)
    if not executable:
        value = {"available": False, "executable": "", "languages": []}
        _engine_status_cache = ("", now, value)
        return snapshot(value)
    try:
        result = subprocess.run(
            [executable, "--list-langs"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            check=False,
            env=os.environ.copy(),
            **ocr_subprocess_kwargs(),
        )
    except (OSError, subprocess.SubprocessError):
        value = {"available": False, "executable": executable, "languages": []}
        _engine_status_cache = (executable, now, value)
        return snapshot(value)
    stdout = result.stdout or ""
    languages = [line.strip() for line in stdout.splitlines()[1:] if line.strip()]
    value = {
        "available": result.returncode == 0,
        "executable": executable,
        "languages": languages,
        "korean": "kor" in languages or "Hangul" in languages,
        "english": "eng" in languages,
    }
    _engine_status_cache = (executable, now, value)
    return snapshot(value)


def _prepared_variants(path: str | Path) -> list[tuple[Image.Image, int]]:
    with Image.open(path) as source:
        width, height = source.size
        if width <= 0 or height <= 0 or width * height > MAX_OCR_SOURCE_PIXELS:
            raise ValueError("OCR 이미지의 크기가 너무 큽니다.")
        gray = ImageOps.exif_transpose(source).convert("L")
    pixels = gray.width * gray.height
    desired_scale = min(5.0, max(2.0, 2200 / max(1, max(gray.size))))
    # The image may already be large enough; the pixel budget overrides the
    # preferred upscaling factor rather than allocating unbounded intermediates.
    scale = min(desired_scale, (MAX_OCR_WORK_PIXELS / max(1, pixels)) ** 0.5)
    if abs(scale - 1.0) > 0.01:
        gray = gray.resize(
            (max(1, round(gray.width * scale)), max(1, round(gray.height * scale))),
            Image.Resampling.LANCZOS,
        )
    normal = ImageEnhance.Contrast(gray).enhance(1.55)
    sharp = normal.filter(ImageFilter.SHARPEN)
    high = ImageEnhance.Contrast(gray).enhance(2.15).filter(ImageFilter.SHARPEN)
    return [(sharp, 6), (normal, 11), (high, 11)]


def _doll_name_aliases() -> dict[str, tuple[int, ...]]:
    """Current installed Table names, not a fixed one-release OCR dictionary.

    Colliding normalized aliases are left ambiguous; OCR must not guess an ID.
    """
    collected: dict[str, set[int]] = defaultdict(set)
    displays = reference.bundled_doll_display_names()
    bundled = reference.bundled_dolls()
    program = reference.program_dolls()
    for did in set(displays) | set(bundled) | set(program):
        meta = program.get(did) or {}
        for value in (displays.get(did), bundled.get(did), meta.get("name_ko")):
            name = str(value or "").strip()
            token = _compact(name)
            if len(token) >= 2:
                collected[token].add(int(did))
    return {token: tuple(sorted(ids)) for token, ids in collected.items()}


def _doll_ocr_vocabulary() -> tuple[str, ...]:
    """Full Korean names and option labels for Tesseract's user dictionary."""
    result: set[str] = set()
    for name in (*reference.bundled_doll_display_names().values(),
                 *(str(meta.get("name_ko") or "") for meta in reference.program_dolls().values())):
        if 2 <= len(str(name).strip()) <= 24:
            result.add(str(name).strip())
    for meta in reference.remolding_options().values():
        name = str(meta.get("nameKR") or "").strip()
        if 2 <= len(name) <= 24:
            result.add(name)
    return tuple(sorted(result))


def _match_doll_names(text: str) -> tuple[int, ...]:
    """Longest non-overlapping full names first; avoid parent/variant false hits.

    Search within each OCR line: concatenating unrelated lines could fabricate
    a Doll name that never appeared on the image. If Table has two IDs for a
    spelling, leave that alias unresolved rather than silently selecting one.
    """
    aliases = _doll_name_aliases()
    tokens = sorted(
        ((token, ids[0]) for token, ids in aliases.items() if len(ids) == 1),
        key=lambda item: (-len(item[0]), item[0], item[1]),
    )
    found: list[int] = []
    seen: set[int] = set()
    for line in str(text or "").splitlines():
        if line.startswith("--- OCR"):
            continue
        compact_line = _compact(line)
        if not compact_line:
            continue
        matches: list[tuple[int, int, int, str]] = []
        for token, did in tokens:
            start = compact_line.find(token)
            while start >= 0:
                matches.append((start, start + len(token), did, token))
                start = compact_line.find(token, start + 1)
        # Prefer the longest variant even when a short alias occurs earlier.
        taken: list[tuple[int, int]] = []
        for start, end, did, _token in sorted(matches, key=lambda m: (-(m[1] - m[0]), m[0], m[2])):
            if any(start < other_end and end > other_start for other_start, other_end in taken):
                continue
            taken.append((start, end))
            if did not in seen:
                seen.add(did)
                found.append(did)
    return tuple(found)


def _run_ocr_variant(
    executable: str, image: Image.Image, *, language: str, psm: int,
    user_words: tuple[str, ...] = (),
) -> str:
    with tempfile.TemporaryDirectory(prefix="gfl2-ocr-") as temp_dir:
        temp = Path(temp_dir) / "source.png"
        image.save(temp, "PNG", compress_level=1)
        args = [executable, str(temp), "stdout", "-l", language, "--psm", str(psm)]
        if user_words and ("kor" in language or "Hangul" in language):
            words_path = Path(temp_dir) / "doll-words.txt"
            try:
                # The vocabulary is temporary OCR input, never persistent app data.
                with words_path.open("w", encoding="utf-8") as handle:
                    handle.write("\n".join(user_words) + "\n")
            except OSError:
                pass  # OCR remains usable without the optional word list.
            else:
                args.extend(["--user-words", str(words_path)])
        try:
            result = subprocess.run(
                args,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=90,
                check=False,
                env=os.environ.copy(),
                **ocr_subprocess_kwargs(),
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("OCR 처리 시간이 너무 오래 걸려 중단했습니다.") from exc
        except OSError as exc:
            raise RuntimeError(f"OCR 엔진을 실행하지 못했습니다: {exc}") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "unknown error").strip()[-700:]
        raise RuntimeError(f"OCR 엔진이 오류를 반환했습니다: {detail}")
    return (result.stdout or "").strip()


def ocr_image(path: str | Path) -> str:
    executable = find_tesseract()
    if not executable:
        raise RuntimeError("OCR 엔진(Tesseract)을 찾지 못했습니다. 시작 프로그램에서 자동 설치를 다시 시도해 주세요.")
    status = ocr_engine_status()
    languages = set(status.get("languages") or [])
    if "kor" in languages and "eng" in languages:
        language = "kor+eng"
    elif "kor" in languages:
        language = "kor"
    elif "Hangul" in languages and "eng" in languages:
        language = "Hangul+eng"
    elif "Hangul" in languages:
        language = "Hangul"
    elif "eng" in languages:
        language = "eng"
    else:
        raise RuntimeError("Tesseract 언어 데이터가 없습니다. OCR 자동 설치/복구를 다시 실행해 주세요.")

    outputs: list[str] = []
    seen: set[str] = set()
    vocabulary = _doll_ocr_vocabulary()
    variants = _prepared_variants(path)
    try:
        for image, psm in variants:
            text = _run_ocr_variant(executable, image, language=language, psm=psm, user_words=vocabulary)
            key = re.sub(r"\s+", " ", text).strip()
            if key and key not in seen:
                seen.add(key)
                outputs.append(text)
            # A clean pass that already finds three option rows needs no third
            # subprocess; release unused large image variants immediately.
            if len(parse_inventory_ocr("\n".join(outputs))[1]) >= 3:
                break
    finally:
        # Three enlarged variants can occupy dozens of MB.  Release every
        # image also on early-stop, cancellation and Tesseract failure; a
        # long-running continuous capture must not wait for cyclic GC.
        for image, _psm in variants:
            image.close()
    return "\n--- OCR 보조 패스 ---\n".join(outputs).strip()


def _compact(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z가-힣]+", "", str(text or "")).casefold()


def _explicit_option_level(line: str, *, maximum: int = 6) -> int | None:
    """Return a level only when the OCR line makes the number unambiguous.

    Full-screen GF2 screenshots contain many UI counters near the option rows. The
    old generic nearby-number search could therefore turn ``탁류 저항`` into
    Lv.5 simply because an unrelated 5 was printed on the same noisy OCR line.
    Prefer an explicit Lv token; plain trailing digits are accepted only on a
    short option-like line (needed for manual text such as ``공격 강화 3``).
    """
    match = re.search(r"(?i)(?:lv|[lwvi]{1,3})\s*[\.\)]?\s*([1-6])", line)
    if match:
        value = int(match.group(1))
        return value if 1 <= value <= maximum else None
    numbers = [int(value) for value in re.findall(r"(?<!\d)([1-6])(?!\d)", line)]
    compact_text = re.sub(r"\s+", " ", line).strip()
    if len(compact_text) <= 34 and len(numbers) == 1:
        return numbers[0]
    return None


def parse_inventory_ocr(text: str) -> tuple[list[OcrDollCandidate], list[OcrOptionCandidate]]:
    raw = str(text or "")
    displays = reference.bundled_doll_display_names()
    program = reference.program_dolls()
    dolls: list[OcrDollCandidate] = []
    for doll_id in _match_doll_names(raw):
        name = str(displays.get(doll_id) or (program.get(doll_id) or {}).get("name_ko")
                   or reference.bundled_dolls().get(doll_id) or f"인형 {doll_id}")
        dolls.append(OcrDollCandidate(int(doll_id), name, 60, 1))

    options = reference.remolding_options()
    aliases: list[tuple[str, str]] = []
    for key, meta in options.items():
        for alias in (meta.get("nameKR"), meta.get("nickname")):
            token = _compact(str(alias or ""))
            if len(token) >= 2:
                aliases.append((token, str(key)))
    # Current Korean client wording uses '저항' for the bulwark elemental row
    # in some menus even though older reference data called it '내성'. Keep both
    # aliases mapped to the same verified option key.
    element_prefixes = {
        7: "탁류", 8: "연소", 9: "빙결", 10: "전도", 11: "산성", 12: "물리",
    }
    for index, prefix in element_prefixes.items():
        key = f"bulwark_{index}"
        if key in options:
            aliases.append((_compact(f"{prefix} 저항"), key))
            aliases.append((_compact(f"{prefix} 내성"), key))
    aliases.sort(key=lambda item: len(item[0]), reverse=True)

    best: dict[str, OcrOptionCandidate] = {}
    recent_level: int | None = None
    recent_level_age = 99
    for line in raw.splitlines():
        line_compact = _compact(line)
        if not line_compact or line.startswith("--- OCR"):
            if line.startswith("--- OCR"):
                recent_level = None
                recent_level_age = 99
            continue
        level_match = re.search(r"(?i)(?:lv|[lwvi]{1,3})\s*[\.\)]?\s*([1-6])", line)
        if level_match:
            recent_level = int(level_match.group(1))
            recent_level_age = 0
        else:
            recent_level_age += 1
        matched_option = False
        for token, key in aliases:
            if token not in line_compact:
                continue
            meta = dict(options.get(key) or {})
            level = _explicit_option_level(line, maximum=6)
            # A separate Lv-only OCR line may precede the option text. Carry it
            # forward only until one option consumes it; never leak Lv.2 from
            # the previous option into a following row whose digit was missed.
            if level is None and recent_level is not None and recent_level_age <= 2:
                level = recent_level
            level = level or 1
            row = OcrOptionCandidate(
                option_key=key,
                name=str(meta.get("nameKR") or key),
                level=level,
                factor_type=str(meta.get("factorType") or ""),
                element_type=str(meta.get("elementType") or ""),
                source_line=line.strip(),
            )
            current = best.get(key)
            # Prefer the pass that retained an explicit Lv digit and more Hangul.
            score = (1 if re.search(r"(?i)lv\.?\s*[1-6]", line) else 0, sum("가" <= ch <= "힣" for ch in line), -len(line))
            if current is None:
                best[key] = row
            else:
                old_line = current.source_line
                old_score = (1 if re.search(r"(?i)lv\.?\s*[1-6]", old_line) else 0, sum("가" <= ch <= "힣" for ch in old_line), -len(old_line))
                if score > old_score:
                    best[key] = row
            matched_option = True
            break
        if matched_option:
            recent_level = None
            recent_level_age = 99
    # Recover partially read minor rows (e.g. ``lv1 AA 엘리트``) by using
    # the verified major-option family from the same remolding. This is much
    # safer than globally guessing from a generic word like "엘리트".
    factor_hint = ""
    for row in best.values():
        meta = options.get(row.option_key) or {}
        if bool(meta.get("isMajor")):
            factor_hint = str(meta.get("factorType") or "")
            break
    if not factor_hint and best:
        factors = [row.factor_type for row in best.values() if row.factor_type]
        if factors and len(set(factors)) == 1:
            factor_hint = factors[0]
    if factor_hint:
        generic_tokens = ("엘리트", "마스터", "특화", "태세", "대책", "협동", "휴식")
        factor_rows = [(key, dict(meta)) for key, meta in options.items() if str(meta.get("factorType") or "") == factor_hint]
        for line in raw.splitlines():
            compact_line = _compact(line)
            if not compact_line:
                continue
            for generic in generic_tokens:
                if _compact(generic) not in compact_line:
                    continue
                matches = [(key, meta) for key, meta in factor_rows if generic in str(meta.get("nameKR") or "")]
                if len(matches) != 1:
                    continue
                key, meta = matches[0]
                level = _explicit_option_level(line, maximum=6) or 1
                candidate = OcrOptionCandidate(
                    option_key=key, name=str(meta.get("nameKR") or key), level=level,
                    factor_type=factor_hint, element_type=str(meta.get("elementType") or ""), source_line=line.strip(),
                )
                current = best.get(key)
                if current is None or (level != current.level and re.search(r"\d", line)):
                    best[key] = candidate
                break

    candidates = list(best.values())
    # A single in-game remolding has at most three option rows. OCR of the
    # remolding title can contain an option-like fragment (e.g. "연소방출"
    # being mistaken for "연소 강화"). When more than three candidates are
    # present, prefer rows with an explicit Lv token and then concise
    # option-like lines. This keeps continuous OCR from rejecting a clean
    # three-option panel merely because its title produced one false positive.
    if len(candidates) > 3:
        def candidate_score(row: OcrOptionCandidate) -> tuple[int, int, int]:
            line = row.source_line
            explicit = 1 if re.search(r"(?i)(?:lv|[lwvi]{1,3})\s*[\.\)]?\s*[1-6]", line) else 0
            hangul = sum("가" <= ch <= "힣" for ch in line)
            return explicit, -max(0, len(line) - 24), hangul
        candidates = sorted(candidates, key=candidate_score, reverse=True)[:3]
    candidates.sort(key=lambda row: raw.find(row.source_line) if row.source_line in raw else 10**9)
    return dolls, candidates

