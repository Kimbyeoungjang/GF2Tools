from __future__ import annotations

import argparse
import ast
from collections import Counter
import io
import os
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import sys
import tomllib
import tokenize
import zipfile

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED_DIRS = {
    ".git", ".venv", ".gfl2_build", ".gfl2_runtime", ".gfl2_update", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "build", "dist", "release", "htmlcov", "data", "archive_tools", "internal",
}
EXCLUDED_FILES = {".coverage", "coverage.xml", "release-source.json"}
FORBIDDEN_ACTIVE = (
    "legacy_gui",
    "gfl2gui-tk",
    "gui-tk",
    "start_gfl2_tools_legacy",
    "--legacy-gui",
    "launch_legacy",
    "logger_compat",
    "extract_owned_dolls",
    "set_recording",
    "unity_asset_index.json",
    "rp" + "fv",
)
SOURCE_MANIFEST_SCHEMA = 2

PROHIBITED_RUNTIME_IMPORT_ROOTS = {
    "mitmproxy", "UnityPy", "scapy", "pyshark", "socket", "psutil",
    "pymem", "frida", "win32process", "win32api",
}
PROHIBITED_RUNTIME_TOKENS = (
    "AssetBundles_Windows", "GF2_Exilium_Data", "StreamingAssets",
    "ReadProcessMemory", "OpenProcess", "CreateToolhelp32Snapshot",
    "Npcap", "WinPcap", "protobuf_wire",
)
APPROVED_CTYPES_MODULES = {"src/gfl2tool/qtui/overlay_runtime.py"}

ACTIVE_TEXT_FILES = (
    "bootstrap.py",
    "launcher.ps1",
    "pyproject.toml",
    "start_gfl2_tools.bat",
    "repair_ocr.bat",
    "reset_environment.bat",
)

REQUIRED_RELEASE_DOCS = (
    "README.md",
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
)
BUNDLED_FONT_FILES = ("PretendardVariable.ttf",)


def _bundled_font_files() -> list[str]:
    font_dir = ROOT / "src/gfl2tool/resources/fonts"
    if not font_dir.is_dir():
        return []
    return sorted(
        path.name
        for path in font_dir.iterdir()
        if path.is_file() and path.suffix.casefold() in {".ttf", ".otf", ".ttc"}
    )


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def ignored(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    # The user-supplied font is local build input, never part of a source ZIP.
    if rel.as_posix() == "src/gfl2tool/resources/fonts/PretendardVariable.ttf":
        return True
    return path.name in EXCLUDED_FILES or any(
        part in EXCLUDED_DIRS or part.endswith((".egg-info", ".dist-info"))
        for part in rel.parts
    )


def release_files() -> list[Path]:
    """Only explicitly reviewed source files enter a release, never local extras."""
    inventory = ROOT / "tools/source_release_files.json"
    if inventory.is_symlink():
        raise RuntimeError("Source inventory must not be a symbolic link")
    names = json.loads(inventory.read_text(encoding="utf-8"))
    if not isinstance(names, list) or not names or any(not isinstance(n, str) for n in names):
        raise RuntimeError("Invalid source release inventory")
    if len({n.casefold() for n in names}) != len(names):
        raise RuntimeError("Duplicate source release inventory path")
    files = []
    for name in names:
        rel = Path(name)
        if (rel.is_absolute() or rel.as_posix() != name or ".." in rel.parts
                or "\\" in name or ":" in name or not rel.parts):
            raise RuntimeError("Invalid source release inventory path")
        path = ROOT / rel
        if ignored(path) or any((ROOT.joinpath(*rel.parts[:i])).is_symlink()
                                for i in range(1, len(rel.parts) + 1)):
            raise RuntimeError(f"Unsafe approved source path: {name}")
        if not path.is_file():
            raise RuntimeError(f"Missing approved source file: {name}")
        if path.suffix.casefold() == ".zip":
            # Only the reviewed public static reference is allowed as a nested archive.
            ref = ROOT / "src/gfl2tool/reference_data/approved_reference"
            meta = json.loads((ref / "reference_data.json").read_text(encoding="utf-8"))
            if path.parent != ref or path.name != meta["file"] or sha256(path) != meta["sha256"]:
                raise RuntimeError("Unapproved nested source archive")
        files.append(path)
    if inventory not in files:
        raise RuntimeError("Source release inventory must include itself")
    # The allowlist remains explicit: never add local files automatically.
    # Fail closed when an active Python module or regression test was forgotten.
    approved = set(files)
    missing_python = sorted(
        path.relative_to(ROOT).as_posix()
        for directory in (ROOT / "src", ROOT / "tests")
        for path in directory.rglob("*.py")
        if not ignored(path) and path not in approved
    )
    if missing_python:
        raise RuntimeError(f"Unreviewed Python source or test: {missing_python}")
    return files


def package_version() -> str:
    path = ROOT / "src/gfl2tool/_version.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in tree.body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if not any(isinstance(target, ast.Name) and target.id == "__version__" for target in targets):
            continue
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            return node.value.value
    raise RuntimeError("src/gfl2tool/_version.py does not contain a literal __version__")


def version_state() -> dict[str, str]:
    version = package_version()
    with (ROOT / "pyproject.toml").open("rb") as fh:
        project = tomllib.load(fh)
    dynamic = project.get("project", {}).get("dynamic") or []
    dynamic_version = project.get("tool", {}).get("setuptools", {}).get("dynamic", {}).get("version", {})
    attr = dynamic_version.get("attr") if isinstance(dynamic_version, dict) else None
    init_text = (ROOT / "src/gfl2tool/__init__.py").read_text(encoding="utf-8")
    bootstrap_text = (ROOT / "bootstrap.py").read_text(encoding="utf-8")
    if "version" not in dynamic or attr != "gfl2tool._version.__version__":
        raise RuntimeError("pyproject must derive its version from gfl2tool._version.__version__")
    if "from ._version import __version__" not in init_text:
        raise RuntimeError("gfl2tool.__init__ must re-export _version.__version__")
    if "APP_VERSION = _source_version()" not in bootstrap_text:
        raise RuntimeError("bootstrap must derive APP_VERSION from src/gfl2tool/_version.py")
    return {"package": version, "pyproject": version, "bootstrap": version}


def _source_manifest_files(files: list[Path]) -> list[Path]:
    tracked: list[Path] = []
    root_scripts = {
        "bootstrap.py",
        "build_release.bat",
        "diagnose_python.bat",
        "launcher.ps1",
        "start_gfl2_tools.bat",
        "repair_ocr.bat",
        "reset_environment.bat",
        "pyproject.toml",
        "tools/apply_program_update.py",
        "tools/package_release.py",
        "tools/build_executable.py",
        "tools/verify_release_artifacts.py",
        "tools/check_windows_release_env.py",
        "tools/audit_account_loadouts.py",
        "tools/install_pretendard.py",
        "tools/frozen_main.py",
        "tools/source_release_files.json",
    }
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        if rel in root_scripts or rel.startswith(("src/gfl2tool/", "src/gf2_account_import/")):
            tracked.append(path)
    return tracked


def source_manifest(version: str, files: list[Path]) -> bytes:
    hashes = {
        path.relative_to(ROOT).as_posix(): sha256(path)
        for path in sorted(_source_manifest_files(files), key=lambda item: item.relative_to(ROOT).as_posix())
    }
    owned_roots = ("src/gfl2tool/", "src/gf2_account_import/", "tests/", "docs/", "schemas/", "tools/")
    owned = [
        path.relative_to(ROOT).as_posix()
        for path in sorted(files, key=lambda item: item.relative_to(ROOT).as_posix())
        if path.relative_to(ROOT).as_posix().startswith(owned_roots)
    ]
    # Source overlays never redistribute a font binary. Keep the expected
    # local font path in owned so bootstrap will not quarantine one that
    # the user installed separately. Windows EXE builds bundle that local font.
    for font_name in BUNDLED_FONT_FILES:
        retained_font = f"src/gfl2tool/resources/fonts/{font_name}"
        if retained_font not in owned:
            owned.append(retained_font)
    owned.sort()
    payload = {
        "schema": SOURCE_MANIFEST_SCHEMA,
        "version": version,
        "files": hashes,
        "owned": owned,
    }
    return (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def audit(expected_version: str, *, require_font: bool = False) -> dict[str, object]:
    failures: list[str] = []
    for rel in REQUIRED_RELEASE_DOCS:
        if not (ROOT / rel).is_file():
            failures.append(f"required release document missing: {rel}")
    versions = version_state()
    if set(versions.values()) != {expected_version}:
        failures.append(f"version mismatch: {versions!r}, expected={expected_version}")

    bundled_fonts = _bundled_font_files()
    if bundled_fonts not in ([], list(BUNDLED_FONT_FILES)) or (require_font and bundled_fonts != list(BUNDLED_FONT_FILES)):
        failures.append(f"unexpected or missing bundled font resources: {bundled_fonts}")
    if not (ROOT / "licenses/Pretendard-OFL-1.1.txt").is_file():
        failures.append("Pretendard OFL license missing")
    stale_noto_license = ROOT / "licenses/NotoSansKR-OFL-1.1.txt"
    if stale_noto_license.exists():
        failures.append("unused Noto Sans KR license remains")

    version_literal_duplicates: list[str] = []
    for rel in ACTIVE_TEXT_FILES + ("build_release.bat", "tools/package_release.py"):
        path = ROOT / rel
        if path.is_file() and expected_version in path.read_text(encoding="utf-8"):
            version_literal_duplicates.append(rel)
    if version_literal_duplicates:
        failures.append(f"duplicated application version literal outside _version.py: {version_literal_duplicates}")

    legacy_files = [
        ROOT / "src/gfl2tool/gui.py",
        ROOT / "src/gfl2tool/legacy_gui.py",
        ROOT / "start_gfl2_tools_legacy.bat",
    ]
    for path in legacy_files:
        if path.exists():
            failures.append(f"legacy file remains: {path.relative_to(ROOT)}")
    active_paths = [ROOT / x for x in ACTIVE_TEXT_FILES]
    active_paths += [p for p in (ROOT / "src").rglob("*.py") if not ignored(p)]
    for path in active_paths:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(ROOT)
        for token in FORBIDDEN_ACTIVE:
            if token in text:
                failures.append(f"active legacy token {token!r}: {rel}")
        if path.suffix == ".py" and ("import tkinter" in text or "from tkinter" in text):
            failures.append(f"tkinter import remains: {rel}")

    # Main-runtime trust boundary: no game-installation readers, packet/network
    # capture stacks, or process-memory tooling may enter the application.
    runtime_boundary_violations: list[str] = []
    runtime_root = ROOT / "src/gfl2tool"
    for path in runtime_root.rglob("*.py"):
        rel = path.relative_to(ROOT)
        text = path.read_text(encoding="utf-8")
        for token in PROHIBITED_RUNTIME_TOKENS:
            if token.casefold() in text.casefold():
                runtime_boundary_violations.append(f"forbidden runtime token {token!r}: {rel}")
        try:
            tree = ast.parse(text, filename=str(path))
        except SyntaxError:
            continue
        imported_roots: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported_roots.update(alias.name.split(".", 1)[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_roots.add(node.module.split(".", 1)[0])
        denied = sorted(imported_roots & PROHIBITED_RUNTIME_IMPORT_ROOTS)
        if denied:
            runtime_boundary_violations.append(f"forbidden runtime import {denied}: {rel}")
        if "ctypes" in imported_roots and rel.as_posix() not in APPROVED_CTYPES_MODULES:
            runtime_boundary_violations.append(f"ctypes outside shared overlay runtime: {rel}")
        if "urllib" in imported_roots or "requests" in imported_roots or "httpx" in imported_roots:
            approved_network = {
                "src/gfl2tool/services/remote_catalog.py",
                "src/gfl2tool/services/remote_assets.py",
                "src/gfl2tool/services/asset_bundles.py",
                "src/gfl2tool/services/app_update.py",
            }
            if rel.as_posix() not in approved_network:
                runtime_boundary_violations.append(f"network client outside program-data delivery boundary: {rel}")
    failures.extend(runtime_boundary_violations)

    ast_errors: list[str] = []
    duplicates: list[str] = []
    duplicate_module_definitions: list[str] = []
    py_files = [p for p in ROOT.rglob("*.py") if not ignored(p)]
    for path in py_files:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except Exception as exc:
            ast_errors.append(f"{path.relative_to(ROOT)}: {exc}")
            continue

        module_seen: dict[str, int] = {}
        for item in tree.body:
            if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if item.name in module_seen:
                duplicate_module_definitions.append(
                    f"{path.relative_to(ROOT)}:{item.name} lines {module_seen[item.name]}/{item.lineno}"
                )
            module_seen[item.name] = item.lineno

        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            seen: dict[str, int] = {}
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if item.name in seen:
                        duplicates.append(
                            f"{path.relative_to(ROOT)}:{node.name}.{item.name} lines {seen[item.name]}/{item.lineno}"
                        )
                    seen[item.name] = item.lineno
    duplicate_decorators: list[str] = []
    for path in py_files:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            decorators = [ast.unparse(item) for item in node.decorator_list]
            if len(decorators) != len(set(decorators)):
                duplicate_decorators.append(
                    f"{path.relative_to(ROOT)}:{node.lineno}:{node.name}:{decorators}"
                )
    failures.extend(f"AST: {x}" for x in ast_errors)
    failures.extend(f"duplicate module definition: {x}" for x in duplicate_module_definitions)
    failures.extend(f"duplicate method: {x}" for x in duplicates)
    failures.extend(f"duplicate decorator: {x}" for x in duplicate_decorators)

    qt_raw_sql = []
    qt_resize_columns = []
    for path in (ROOT / "src/gfl2tool/qtui").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "con.execute" in text:
            qt_raw_sql.append(str(path.relative_to(ROOT)))
        if "resizeColumnsToContents" in text:
            qt_resize_columns.append(str(path.relative_to(ROOT)))
    if qt_raw_sql:
        failures.append(f"raw Qt sqlite calls: {qt_raw_sql}")
    if qt_resize_columns:
        failures.append(f"hot auto-size calls: {qt_resize_columns}")

    direct_workers = []
    direct_tables = []
    direct_portraits = []
    worker_pattern = re.compile(r"\b(?:Worker|ProgressWorker)\s*\(")
    table_patterns = ("setSortingEnabled(", "setColumnWidth(", "setColumnHidden(", "setStretchLastSection(")
    for path in (ROOT / "src/gfl2tool/qtui").rglob("*.py"):
        rel = path.relative_to(ROOT)
        text = path.read_text(encoding="utf-8")
        if path.name != "workers.py" and worker_pattern.search(text):
            direct_workers.append(str(rel))
        if path.name != "widgets.py" and any(token in text for token in table_patterns):
            direct_tables.append(str(rel))
        if path.name != "data.py" and "resolve_portrait_path" in text:
            direct_portraits.append(str(rel))
    if direct_workers:
        failures.append(f"direct Worker construction outside workers.py: {direct_workers}")
    if direct_tables:
        failures.append(f"direct QTableView configuration outside widgets.py: {direct_tables}")
    if direct_portraits:
        failures.append(f"direct portrait path resolution outside data.py: {direct_portraits}")

    direct_durable_writes = []
    for path in (ROOT / "src/gfl2tool").rglob("*.py"):
        if path.name == "atomic_io.py":
            continue
        text = path.read_text(encoding="utf-8")
        if re.search(r"\.write_(?:text|bytes)\s*\(", text):
            direct_durable_writes.append(str(path.relative_to(ROOT)))
    if direct_durable_writes:
        failures.append(f"direct durable file writes outside atomic_io: {direct_durable_writes}")

    primary_page_layout_violations = []
    primary_pages = ("dashboard", "inventory", "formation", "remolding_optimizer", "cooking", "affinity", "tactics", "data_sync")
    for name in primary_pages:
        path = ROOT / f"src/gfl2tool/qtui/pages/{name}.py"
        if not path.is_file():
            primary_page_layout_violations.append(f"missing:{name}")
            continue
        text = path.read_text(encoding="utf-8")
        if "page_layout(" not in text:
            primary_page_layout_violations.append(f"missing shared layout:{name}")
        if "setContentsMargins(20,18,20,18)" in text.replace(" ", ""):
            primary_page_layout_violations.append(f"direct root margins:{name}")
    if primary_page_layout_violations:
        failures.append(f"primary page layout contract violations: {primary_page_layout_violations}")

    direct_critical_dialogs = []
    unused_qt_imports = []
    qt_hardcoded_colors = []
    for path in (ROOT / "src/gfl2tool/qtui").rglob("*.py"):
        rel = path.relative_to(ROOT)
        text = path.read_text(encoding="utf-8")
        if path.name != "widgets.py" and "QMessageBox.critical(" in text:
            direct_critical_dialogs.append(str(rel))
        if path.name != "theme.py" and re.search(r"#[0-9A-Fa-f]{6}\b", text):
            qt_hardcoded_colors.append(str(rel))
        if path.name == "__init__.py":
            continue
        try:
            tree = ast.parse(text, filename=str(path))
        except SyntaxError:
            continue
        imported = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    local = alias.asname or alias.name.split(".", 1)[0]
                    imported[local] = node.lineno
            elif isinstance(node, ast.ImportFrom):
                if node.module == "__future__":
                    continue
                for alias in node.names:
                    if alias.name == "*":
                        continue
                    imported[alias.asname or alias.name] = node.lineno
        used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)}
        for name, line in imported.items():
            if name not in used:
                unused_qt_imports.append(f"{rel}:{line}:{name}")
    if direct_critical_dialogs:
        failures.append(f"direct critical dialogs outside widgets.py: {direct_critical_dialogs}")
    if qt_hardcoded_colors:
        failures.append(f"hard-coded Qt colors outside theme.py: {qt_hardcoded_colors}")
    if unused_qt_imports:
        failures.append(f"unused Qt UI imports: {unused_qt_imports}")

    source_statement_semicolons = []
    for path in (ROOT / "src/gfl2tool").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        try:
            tokens = tokenize.generate_tokens(io.StringIO(text).readline)
            lines = sorted({
                token.start[0]
                for token in tokens
                if token.type == tokenize.OP and token.string == ";"
            })
        except (IndentationError, tokenize.TokenError):
            lines = []
        if lines:
            source_statement_semicolons.append(
                f"{path.relative_to(ROOT)}:{','.join(str(line) for line in lines)}"
            )
    if source_statement_semicolons:
        failures.append(
            f"multiple Python statements on one line: {source_statement_semicolons}"
        )

    silent_broad_exception_handlers = []
    for path in (ROOT / "src/gfl2tool").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(text, filename=str(path))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.ExceptHandler) or node.type is None:
                continue
            if ast.unparse(node.type) != "Exception":
                continue
            if len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                silent_broad_exception_handlers.append(
                    f"{path.relative_to(ROOT)}:{node.lineno}"
                )
    if silent_broad_exception_handlers:
        failures.append(
            "silent 'except Exception: pass' handlers: "
            f"{silent_broad_exception_handlers}"
        )

    # A private module/class helper that appears only at its own definition is
    # definitely dead source.  Use a deliberately conservative token-count
    # check: comments/strings may hide a dead helper (false negative), but an
    # active helper will never be removed merely because this audit guesses.
    source_paths = list((ROOT / "src/gfl2tool").rglob("*.py"))
    source_text = "\n".join(path.read_text(encoding="utf-8") for path in source_paths)
    # Count identifier-like words once instead of rescanning the full ~1 MiB
    # source corpus for every private helper. The previous repeated re.findall
    # made release audits scale roughly O(helper_count × source_size). Keeping
    # comments/strings in this count preserves the audit's deliberately
    # conservative false-negative behavior while reducing it to one pass.
    source_word_counts = Counter(re.findall(r"\b\w+\b", source_text))
    unused_private_definitions = []
    for path in source_paths:
        text = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(text, filename=str(path))
        except SyntaxError:
            continue
        candidates: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                candidates.append(node)
            elif isinstance(node, ast.ClassDef):
                candidates.extend(
                    item for item in node.body
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                )
        for node in candidates:
            if not node.name.startswith("_") or node.name.startswith("__"):
                continue
            if source_word_counts[node.name] == 1:
                unused_private_definitions.append(
                    f"{path.relative_to(ROOT)}:{node.lineno}:{node.name}"
                )
    if unused_private_definitions:
        failures.append(f"unused private module/class helpers: {unused_private_definitions}")

    # Public module-level helpers can also become dead after a refactor. Unlike
    # methods, they are not invoked by Qt/proxy frameworks, so require at least
    # one reference outside their own body. Include first-party tools as valid
    # consumers: research CSV readers intentionally live in the service layer
    # and are invoked from tools/*.py rather than application UI sources.
    # Console-script ``main`` functions use pyproject metadata.
    source_references: dict[str, list[tuple[Path, int]]] = {}
    parsed_sources: dict[Path, ast.AST] = {}
    for path in [*source_paths, *(ROOT / "tools").glob("*.py")]:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError:
            continue
        if path in source_paths:
            parsed_sources[path] = tree
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                source_references.setdefault(node.id, []).append((path, node.lineno))
            elif isinstance(node, ast.Attribute):
                source_references.setdefault(node.attr, []).append((path, node.lineno))

    unused_public_module_functions = []
    for path, tree in parsed_sources.items():
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if node.name.startswith("_") or node.name == "main":
                continue
            refs = source_references.get(node.name, [])
            external_refs = [
                (ref_path, line)
                for ref_path, line in refs
                if not (
                    ref_path == path
                    and node.lineno <= line <= getattr(node, "end_lineno", node.lineno)
                )
            ]
            if not external_refs:
                unused_public_module_functions.append(
                    f"{path.relative_to(ROOT)}:{node.lineno}:{node.name}"
                )
    if unused_public_module_functions:
        failures.append(
            f"unused public module helpers: {unused_public_module_functions}"
        )

    unused_source_imports = []
    for path in (ROOT / "src/gfl2tool").rglob("*.py"):
        if path.name == "__init__.py":
            continue
        text = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(text, filename=str(path))
        except SyntaxError:
            continue
        imported = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    local = alias.asname or alias.name.split(".", 1)[0]
                    imported[local] = node.lineno
            elif isinstance(node, ast.ImportFrom):
                if node.module == "__future__":
                    continue
                for alias in node.names:
                    if alias.name != "*":
                        imported[alias.asname or alias.name] = node.lineno
        used = {
            node.id
            for node in ast.walk(tree)
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
        }
        rel = path.relative_to(ROOT)
        for name, line in imported.items():
            if name not in used:
                unused_source_imports.append(f"{rel}:{line}:{name}")
    if unused_source_imports:
        failures.append(f"unused source imports: {unused_source_imports}")

    return {
        "version": expected_version,
        "versions": versions,
        "version_literal_duplicates": version_literal_duplicates,
        "python_files": len(py_files),
        "ast_errors": ast_errors,
        "duplicate_module_definitions": duplicate_module_definitions,
        "duplicate_methods": duplicates,
        "runtime_boundary_violations": runtime_boundary_violations,
        "duplicate_decorators": duplicate_decorators,
        "qt_raw_sql": qt_raw_sql,
        "qt_resize_columns": qt_resize_columns,
        "direct_workers": direct_workers,
        "direct_table_configuration": direct_tables,
        "direct_portrait_resolution": direct_portraits,
        "direct_durable_writes": direct_durable_writes,
        "primary_page_layout_violations": primary_page_layout_violations,
        "direct_critical_dialogs": direct_critical_dialogs,
        "qt_hardcoded_colors": qt_hardcoded_colors,
        "unused_qt_imports": unused_qt_imports,
        "source_statement_semicolons": source_statement_semicolons,
        "silent_broad_exception_handlers": silent_broad_exception_handlers,
        "unused_private_definitions": unused_private_definitions,
        "unused_public_module_functions": unused_public_module_functions,
        "unused_source_imports": unused_source_imports,
        "failures": failures,
    }


def refresh_source_manifest(version: str) -> Path:
    """Write the integrity manifest used by bootstrap/tests from the current source tree."""
    files = release_files()
    target = ROOT / "release-source.json"
    payload = source_manifest(version, files)
    temporary = target.with_name(f".{target.name}.tmp")
    temporary.write_bytes(payload)
    temporary.replace(target)
    return target


def run_build_checks() -> None:
    """Run deterministic stdlib-only checks used by the Windows EXE build.

    Full pytest validation belongs to development/source-release verification.
    Python 3.13 on Windows has shown intermittent native access violations in
    pytest collection itself (including outside assertion rewriting), which can
    abort an otherwise valid PyInstaller release.  The executable build path
    therefore uses compile/import/integrity smoke checks that do not import
    pytest at all.
    """
    subprocess.run(
        [
            sys.executable,
            "-m",
            "compileall",
            "-q",
            "src",
            "bootstrap.py",
            "tools/build_executable.py",
            "tools/install_pretendard.py",
            "tools/package_release.py",
            "tools/apply_program_update.py",
            "tools/frozen_main.py",
        ],
        cwd=ROOT,
        check=True,
    )
    smoke = (
        "import json, pathlib, sys; "
        "sys.path.insert(0, 'src'); "
        "from gfl2tool._version import __version__; "
        "root=pathlib.Path('.'); "
        "manifest=json.loads((root/'release-source.json').read_text(encoding='utf-8')); "
        "assert manifest.get('version') == __version__; "
        "assert (root/'src/gfl2tool/qtui/tactic_widgets.py').is_file(); "
        "assert (root/'tools/build_executable.py').is_file()"
    )
    subprocess.run([sys.executable, "-c", smoke], cwd=ROOT, check=True)


def classified_test_batches(shard_size: int) -> list[tuple[str, list[Path]]]:
    """Validate the explicit test taxonomy and shard by primary suite."""
    if shard_size < 1:
        raise ValueError("shard_size must be positive")
    test_root = ROOT / "tests"
    paths = set(test_root.rglob("test_*.py")) | set(test_root.rglob("*_test.py"))
    if not paths:
        raise RuntimeError("No release tests found")
    groups = json.loads((test_root / "test_groups.json").read_text(encoding="utf-8"))
    if not isinstance(groups, dict) or not groups:
        raise RuntimeError("Invalid test taxonomy")
    batches = []
    seen = set()
    for group, names in sorted(groups.items()):
        if not isinstance(names, list) or not names or not all(isinstance(name, str) for name in names):
            raise RuntimeError("Invalid test suite entries")
        entries = []
        for name in sorted(names):
            path = test_root / name
            if name != path.relative_to(test_root).as_posix() or path not in paths or path in seen:
                raise RuntimeError("Duplicate or unknown test taxonomy entry")
            seen.add(path)
            entries.append(path)
        batches.extend((group, entries[i:i + shard_size]) for i in range(0, len(entries), shard_size))
    if seen != paths:
        raise RuntimeError("Unclassified release test files")
    return batches


def run_tests(*, shard_size: int = 20, coverage_report: Path | None = None) -> None:
    """Run all test files in isolated, deterministic batches.

    Plain assertions and disabled plugin autoload avoid known Windows pytest
    collection crashes. A failing batch must not hide failures in later batches,
    and no release is produced if any batch fails. Warnings are errors.
    """
    if shard_size < 1:
        raise ValueError("shard_size must be positive")
    if coverage_report is not None:
        coverage_report = coverage_report.resolve()
        if coverage_report.exists():
            raise FileExistsError(f"Coverage report already exists: {coverage_report}")
        if coverage_report.suffix.lower() != ".json":
            raise ValueError("Coverage report must be a JSON file")
        if coverage_report.is_relative_to(ROOT):
            raise ValueError("Coverage report must be outside the source tree")
    subprocess.run(
        [sys.executable, "-m", "compileall", "-q", "src", "bootstrap.py", "tests"],
        cwd=ROOT,
        check=True,
    )
    env = os.environ.copy()
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    batches = classified_test_batches(shard_size)
    failures = []
    with tempfile.TemporaryDirectory(prefix="gfl2-coverage-") as temp:
        if coverage_report is not None:
            env["COVERAGE_FILE"] = str(Path(temp) / ".coverage")
        for index, (group, batch) in enumerate(batches, 1):
            print(f"Test batch {index}/{len(batches)} [{group}] ({len(batch)} files)", flush=True)
            command = [sys.executable, "-m"]
            if coverage_report is not None:
                command.extend(["coverage", "run", "--parallel-mode", "--branch", "--source=src", "-m"])
            command.extend(["pytest", "-q", "--assert=plain", "-W", "error"])
            command.extend(path.relative_to(ROOT).as_posix() for path in batch)
            result = subprocess.run(command, cwd=ROOT, check=False, env=env)
            if result.returncode:
                failures.append((index, result.returncode))
        if failures:
            raise RuntimeError(f"Release test batches failed: {failures}")
        if coverage_report is not None:
            coverage_report.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run([sys.executable, "-m", "coverage", "combine"], cwd=ROOT, env=env, check=True)
            subprocess.run([sys.executable, "-m", "coverage", "json", "-o", str(coverage_report)],
                           cwd=ROOT, env=env, check=True)


def _release_zip_datetime(version: str) -> tuple[int, int, int, int, int, int]:
    """Return a reproducible timestamp that changes with the release version.

    A single fixed timestamp across releases can make timestamp/size validated
    Python bytecode from an older overlay look current.  Deriving the timestamp
    from the version preserves byte-for-byte reproducible archives while making
    that cross-release cache collision practically impossible.
    """

    digest = hashlib.sha256(version.encode("utf-8")).digest()
    return (
        2000 + digest[0] % 80,
        1 + digest[1] % 12,
        1 + digest[2] % 28,
        digest[3] % 24,
        digest[4] % 60,
        (digest[5] % 30) * 2,
    )


def _write_zip_entry(
    zf: zipfile.ZipFile,
    name: str,
    payload: bytes,
    *,
    date_time: tuple[int, int, int, int, int, int],
) -> None:
    info = zipfile.ZipInfo(name, date_time=date_time)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = (0o100644 & 0xFFFF) << 16
    info.flag_bits |= 0x800
    zf.writestr(info, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=7)


def _source_release_stem(version: str) -> str:
    # User-facing RC naming: gfl2-tools-vX.Y.Z-source-RC1.zip.
    # Internal version retains the -RC suffix so update comparisons are correct.
    match = re.fullmatch(r"(\d+(?:\.\d+)+)-(RC\d+)", version, flags=re.IGNORECASE)
    if match:
        return f"gfl2-tools-v{match.group(1)}-source-{match.group(2).upper()}"
    return f"gfl2-tools-v{version}-source"


def verify_archive(archive: Path, names: set[str], manifest_name: str,
                   hashes: dict[str, str]) -> None:
    """Check the exact member set, CRC and tracked hashes before publication."""
    with zipfile.ZipFile(archive) as zf:
        entries = zf.namelist()
        if len(entries) != len(names) or set(entries) != names:
            raise RuntimeError("Release archive member set mismatch")
        manifest = json.loads(zf.read(manifest_name))
        if manifest.get("files") != hashes:
            raise RuntimeError("Release archive manifest mismatch")
        for name in entries:
            digest = hashlib.sha256()
            with zf.open(name) as fh:
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    digest.update(chunk)
            if name in hashes and digest.hexdigest() != hashes[name]:
                raise RuntimeError(f"Release archive hash mismatch: {name}")


def stage_release(output: Path, names: tuple[str, ...], prepare) -> tuple[Path, ...]:
    """Prepare a complete release before replacing existing output files.

    Roll back ordinary publication failures; preserve the staging directory if
    rollback itself fails. This is not a crash-atomic multi-file transaction.
    """
    output.mkdir(parents=True, exist_ok=True)
    targets = tuple(output / name for name in names)
    for target in targets:
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise RuntimeError(f"Unsafe release output: {target}")
    stage = Path(tempfile.mkdtemp(prefix=".gfl2-release-", dir=output))
    backup = stage / "previous"
    keep_stage = False
    moved = []
    published = []
    try:
        prepare(stage)
        if any(not (stage / name).is_file() for name in names):
            raise RuntimeError("Incomplete staged release")
        backup.mkdir()
        try:
            for target in targets:
                if target.exists():
                    target.replace(backup / target.name)
                    moved.append(target)
            for target in targets:
                (stage / target.name).replace(target)
                published.append(target)
        except BaseException:
            try:
                for target in reversed(published):
                    target.unlink()
                for target in reversed(moved):
                    (backup / target.name).replace(target)
            except BaseException as exc:
                keep_stage = True
                raise RuntimeError(f"Release rollback failed; preserve {stage}") from exc
            raise
        return targets
    finally:
        if not keep_stage:
            shutil.rmtree(stage, ignore_errors=True)


def package(version: str, output: Path) -> tuple[Path, Path, Path]:
    stem = _source_release_stem(version)
    names = (f"{stem}.zip", f"{stem}.sha256", f"{stem}.release.json")

    def prepare(stage: Path) -> None:
        zip_path, sha_path, manifest_path = (stage / name for name in names)
        # Rootless archives allow existing installations to be overlaid.
        files = release_files()
        source_manifest_bytes = source_manifest(version, files)
        hashes = json.loads(source_manifest_bytes)["files"]
        zip_datetime = _release_zip_datetime(version)
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=7) as zf:
            for path in sorted(files, key=lambda item: item.relative_to(ROOT).as_posix()):
                rel = path.relative_to(ROOT).as_posix()
                _write_zip_entry(zf, rel, path.read_bytes(), date_time=zip_datetime)
            _write_zip_entry(zf, "release-source.json", source_manifest_bytes, date_time=zip_datetime)
        verify_archive(zip_path, {p.relative_to(ROOT).as_posix() for p in files} | {"release-source.json"},
                       "release-source.json", hashes)
        digest = sha256(zip_path)
        sha_path.write_text(f"{digest}  {zip_path.name}\n", encoding="utf-8")
        manifest = {
            "version": version,
            "archive": zip_path.name,
            "sha256": digest,
            "file_count": len(files) + 1,
            "qt_only": True,
            "kind": "source",
            "archive_layout": "overlay-root",
            "source_integrity_manifest": "release-source.json",
        }
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    archive, checksum, manifest = stage_release(output, names, prepare)
    return archive, checksum, manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit and package the GPLv3 GFL2 Tools corresponding source release")
    parser.add_argument(
        "--version",
        help="Optional assertion. The actual version is always read from src/gfl2tool/_version.py.",
    )
    parser.add_argument("--output", type=Path, default=ROOT / "release")
    parser.add_argument("--skip-tests", action="store_true")
    parser.add_argument("--coverage-report", type=Path, help="Optional JSON branch coverage report outside the source tree")
    args = parser.parse_args()
    if args.skip_tests and args.coverage_report is not None:
        parser.error("--coverage-report requires tests")

    version = package_version()
    if args.version and args.version != version:
        print(f"requested version {args.version!r} does not match source version {version!r}", file=sys.stderr)
        return 2

    report = audit(version)
    if report["failures"]:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 2
    refresh_source_manifest(version)
    if not args.skip_tests:
        run_tests(coverage_report=args.coverage_report)
    zip_path, sha_path, manifest_path = package(version, args.output.resolve())
    print(json.dumps({
        "audit": report,
        "zip": str(zip_path),
        "sha256_file": str(sha_path),
        "manifest": str(manifest_path),
        "sha256": sha256(zip_path),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
