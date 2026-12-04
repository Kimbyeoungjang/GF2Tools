from __future__ import annotations

from PySide6.QtCore import QSettings

from ..settings import (
    DEFAULT_HOTKEYS,
    DEFAULT_OVERLAY_MIN_FONT_PT,
    DEFAULT_OVERLAY_APPEARANCE,
    DEFAULT_TACTIC_VISUALS,
    DEFAULT_THEME,
    OverlayAppearance,
    OverlayHotkeys,
    TacticVisualSettings,
    normalize_overlay_min_font_pt,
    validate_overlay_hotkeys,
)

ORGANIZATION = "GFL2 Tools"
APPLICATION = "GFL2 Tools"
DEFAULT_PROGRAM_UPDATE_RELEASE_URL = "https://github.com/Kimbyeoungjang/GF2Tools/releases"


class AppSettings:
    """Typed QSettings adapter for user-facing application preferences."""

    DEFAULT_THEME = DEFAULT_THEME
    DEFAULT_HOTKEYS = DEFAULT_HOTKEYS
    DEFAULT_OVERLAY_APPEARANCE = DEFAULT_OVERLAY_APPEARANCE
    DEFAULT_TACTIC_VISUALS = DEFAULT_TACTIC_VISUALS
    DEFAULT_PROGRAM_UPDATE_RELEASE_URL = DEFAULT_PROGRAM_UPDATE_RELEASE_URL

    _KEY_THEME = "appearance/theme"
    _KEY_APP_UPDATE_RELEASE_URL = "updates/program_release_url"
    _KEY_APP_UPDATE_AUTO_CHECK = "updates/program_auto_check"
    _KEY_AUTO_BACKUP_ENABLED = "backup/automatic_enabled"
    _KEY_AUTO_BACKUP_INTERVAL_DAYS = "backup/automatic_interval_days"
    _KEY_HOTKEY_PREVIOUS = "overlay/hotkey_previous"
    _KEY_HOTKEY_NEXT = "overlay/hotkey_next"
    _KEY_HOTKEY_LOCK = "overlay/hotkey_toggle_lock"
    _KEY_OVERLAY_WIDTH = "overlay/width"
    _KEY_OVERLAY_HEIGHT = "overlay/height"
    _KEY_OVERLAY_BACKGROUND = "overlay/background"
    _KEY_OVERLAY_TEXT = "overlay/text"
    _KEY_OVERLAY_ACCENT = "overlay/accent"
    _KEY_OVERLAY_MIN_FONT_PT = "overlay/minimum_font_pt"
    _KEY_FORMATION_CYCLE_MIN_FONT_PT = "formation_cycle_overlay/minimum_font_pt"
    _TACTIC_COLOR_KEYS = {
        "background": "tactic/background",
        "grid": "tactic/grid",
        "boss": "tactic/boss",
        "blocked": "tactic/blocked",
        "cover": "tactic/cover",
        "arrow": "tactic/arrow",
        "unit": "tactic/unit",
        "summon": "tactic/summon",
        "text": "tactic/text",
    }

    def __init__(self, settings: QSettings | None = None):
        self._settings = settings or QSettings(ORGANIZATION, APPLICATION)

    def developer_mode(self) -> bool:
        value = self._settings.value("appearance/developer_mode", False)
        return value is True or str(value).strip().lower() in {"1", "true", "yes", "on"}

    def set_developer_mode(self, enabled: bool) -> None:
        self._settings.setValue("appearance/developer_mode", bool(enabled))

    def theme(self) -> str:
        return str(self._settings.value(self._KEY_THEME, self.DEFAULT_THEME) or self.DEFAULT_THEME)

    def set_theme(self, value: str) -> None:
        self._settings.setValue(self._KEY_THEME, str(value or self.DEFAULT_THEME))


    def program_update_release_url(self) -> str:
        return str(
            self._settings.value(
                self._KEY_APP_UPDATE_RELEASE_URL,
                self.DEFAULT_PROGRAM_UPDATE_RELEASE_URL,
            )
            or self.DEFAULT_PROGRAM_UPDATE_RELEASE_URL
        ).strip()

    def set_program_update_release_url(self, value: str) -> None:
        self._settings.setValue(self._KEY_APP_UPDATE_RELEASE_URL, str(value or "").strip())

    def program_update_auto_check(self) -> bool:
        value = self._settings.value(self._KEY_APP_UPDATE_AUTO_CHECK, True)
        if isinstance(value, bool):
            return value
        return str(value or "").strip().lower() not in {"0", "false", "no", "off"}

    def set_program_update_auto_check(self, enabled: bool) -> None:
        self._settings.setValue(self._KEY_APP_UPDATE_AUTO_CHECK, bool(enabled))


    def automatic_backup_enabled(self) -> bool:
        value = self._settings.value(self._KEY_AUTO_BACKUP_ENABLED, True)
        if isinstance(value, bool):
            return value
        return str(value or "").strip().lower() not in {"0", "false", "no", "off"}

    def set_automatic_backup_enabled(self, enabled: bool) -> None:
        self._settings.setValue(self._KEY_AUTO_BACKUP_ENABLED, bool(enabled))

    def automatic_backup_interval_days(self) -> int:
        try:
            value = int(self._settings.value(self._KEY_AUTO_BACKUP_INTERVAL_DAYS, 14))
        except (TypeError, ValueError, OverflowError):
            value = 14
        return max(1, min(365, value))

    def set_automatic_backup_interval_days(self, days: int) -> None:
        self._settings.setValue(self._KEY_AUTO_BACKUP_INTERVAL_DAYS, max(1, min(365, int(days))))

    def overlay_hotkeys(self) -> OverlayHotkeys:
        hotkeys = OverlayHotkeys(
            previous=str(
                self._settings.value(self._KEY_HOTKEY_PREVIOUS, self.DEFAULT_HOTKEYS.previous)
                or self.DEFAULT_HOTKEYS.previous
            ),
            next=str(
                self._settings.value(self._KEY_HOTKEY_NEXT, self.DEFAULT_HOTKEYS.next)
                or self.DEFAULT_HOTKEYS.next
            ),
            toggle_lock=str(
                self._settings.value(self._KEY_HOTKEY_LOCK, self.DEFAULT_HOTKEYS.toggle_lock)
                or self.DEFAULT_HOTKEYS.toggle_lock
            ),
        )
        try:
            return validate_overlay_hotkeys(hotkeys)
        except ValueError:
            return self.DEFAULT_HOTKEYS

    def set_overlay_hotkeys(self, hotkeys: OverlayHotkeys) -> None:
        validated = validate_overlay_hotkeys(hotkeys)
        self._settings.setValue(self._KEY_HOTKEY_PREVIOUS, validated.previous)
        self._settings.setValue(self._KEY_HOTKEY_NEXT, validated.next)
        self._settings.setValue(self._KEY_HOTKEY_LOCK, validated.toggle_lock)

    def overlay_appearance(self) -> OverlayAppearance:
        defaults = self.DEFAULT_OVERLAY_APPEARANCE
        try:
            value = OverlayAppearance(
                width=int(self._settings.value(self._KEY_OVERLAY_WIDTH, defaults.width)),
                height=int(self._settings.value(self._KEY_OVERLAY_HEIGHT, defaults.height)),
                background=str(self._settings.value(self._KEY_OVERLAY_BACKGROUND, "") or ""),
                text=str(self._settings.value(self._KEY_OVERLAY_TEXT, "") or ""),
                accent=str(self._settings.value(self._KEY_OVERLAY_ACCENT, "") or ""),
                minimum_font_pt=normalize_overlay_min_font_pt(
                    self._settings.value(self._KEY_OVERLAY_MIN_FONT_PT, defaults.minimum_font_pt)
                ),
            )
            return value.normalized()
        except (TypeError, ValueError, OverflowError):
            return defaults

    def set_overlay_appearance(self, appearance: OverlayAppearance) -> None:
        value = appearance.normalized()
        self._settings.setValue(self._KEY_OVERLAY_WIDTH, value.width)
        self._settings.setValue(self._KEY_OVERLAY_HEIGHT, value.height)
        self._settings.setValue(self._KEY_OVERLAY_BACKGROUND, value.background)
        self._settings.setValue(self._KEY_OVERLAY_TEXT, value.text)
        self._settings.setValue(self._KEY_OVERLAY_ACCENT, value.accent)
        self._settings.setValue(self._KEY_OVERLAY_MIN_FONT_PT, value.minimum_font_pt)

    def formation_cycle_minimum_font_pt(self) -> int:
        return normalize_overlay_min_font_pt(
            self._settings.value(self._KEY_FORMATION_CYCLE_MIN_FONT_PT, DEFAULT_OVERLAY_MIN_FONT_PT)
        )

    def set_formation_cycle_minimum_font_pt(self, point_size: int) -> None:
        self._settings.setValue(
            self._KEY_FORMATION_CYCLE_MIN_FONT_PT, normalize_overlay_min_font_pt(point_size)
        )

    def tactic_visuals(self) -> TacticVisualSettings:
        payload = {
            key: str(self._settings.value(setting_key, "") or "")
            for key, setting_key in self._TACTIC_COLOR_KEYS.items()
        }
        try:
            return TacticVisualSettings(**payload).normalized()
        except ValueError:
            return self.DEFAULT_TACTIC_VISUALS

    def set_tactic_visuals(self, visuals: TacticVisualSettings) -> None:
        value = visuals.normalized()
        for key, setting_key in self._TACTIC_COLOR_KEYS.items():
            self._settings.setValue(setting_key, getattr(value, key))

    def reset(self) -> None:
        self.set_developer_mode(False)
        self.set_theme(self.DEFAULT_THEME)
        self.set_program_update_release_url(self.DEFAULT_PROGRAM_UPDATE_RELEASE_URL)
        self.set_program_update_auto_check(True)
        self.set_automatic_backup_enabled(True)
        self.set_automatic_backup_interval_days(14)
        self.set_overlay_hotkeys(self.DEFAULT_HOTKEYS)
        self.set_overlay_appearance(self.DEFAULT_OVERLAY_APPEARANCE)
        self.set_formation_cycle_minimum_font_pt(DEFAULT_OVERLAY_MIN_FONT_PT)
        self.set_tactic_visuals(self.DEFAULT_TACTIC_VISUALS)
        self.sync()

    def snapshot(self) -> dict[str, object]:
        return {
            "schema": 1,
            "theme": self.theme(),
            "developer_mode": self.developer_mode(),
            "program_update_release_url": self.program_update_release_url(),
            "program_update_auto_check": self.program_update_auto_check(),
            "automatic_backup_enabled": self.automatic_backup_enabled(),
            "automatic_backup_interval_days": self.automatic_backup_interval_days(),
            "overlay_hotkeys": self.overlay_hotkeys().as_dict(),
            "overlay_appearance": self.overlay_appearance().as_dict(),
            "formation_cycle_minimum_font_pt": self.formation_cycle_minimum_font_pt(),
            "tactic_visuals": self.tactic_visuals().as_dict(),
        }

    def apply_snapshot(self, payload: object) -> None:
        if not isinstance(payload, dict):
            return
        if type(payload.get("developer_mode")) is bool:
            self.set_developer_mode(payload["developer_mode"])
        theme_value = payload.get("theme")
        if theme_value:
            self.set_theme(str(theme_value))
        if "program_update_release_url" in payload:
            self.set_program_update_release_url(str(payload.get("program_update_release_url") or ""))
        # JSON snapshots write actual booleans. Do not interpret strings such
        # as "false" or arbitrary objects as enabled settings.
        if type(payload.get("program_update_auto_check")) is bool:
            self.set_program_update_auto_check(payload["program_update_auto_check"])
        if type(payload.get("automatic_backup_enabled")) is bool:
            self.set_automatic_backup_enabled(payload["automatic_backup_enabled"])
        if "automatic_backup_interval_days" in payload:
            try:
                self.set_automatic_backup_interval_days(int(payload.get("automatic_backup_interval_days") or 14))
            except (TypeError, ValueError, OverflowError):
                self.set_automatic_backup_interval_days(14)
        # ``worker_count`` existed in older snapshots.  Runtime concurrency is
        # now derived automatically from the CPU, so legacy values are accepted
        # by simply ignoring them instead of re-introducing a dead preference.
        hotkey_payload = payload.get("overlay_hotkeys")
        if isinstance(hotkey_payload, dict):
            defaults = self.DEFAULT_HOTKEYS
            restored = OverlayHotkeys(
                previous=str(hotkey_payload.get("previous") or defaults.previous),
                next=str(hotkey_payload.get("next") or defaults.next),
                toggle_lock=str(hotkey_payload.get("toggle_lock") or defaults.toggle_lock),
            )
            try:
                self.set_overlay_hotkeys(restored)
            except ValueError:
                self.set_overlay_hotkeys(defaults)
        appearance_payload = payload.get("overlay_appearance")
        if isinstance(appearance_payload, dict):
            defaults = self.DEFAULT_OVERLAY_APPEARANCE
            try:
                self.set_overlay_appearance(
                    OverlayAppearance(
                        width=int(appearance_payload.get("width", defaults.width)),
                        height=int(appearance_payload.get("height", defaults.height)),
                        background=str(appearance_payload.get("background") or ""),
                        text=str(appearance_payload.get("text") or ""),
                        accent=str(appearance_payload.get("accent") or ""),
                        minimum_font_pt=normalize_overlay_min_font_pt(
                            appearance_payload.get("minimum_font_pt", defaults.minimum_font_pt)
                        ),
                    )
                )
            except (TypeError, ValueError, OverflowError):
                self.set_overlay_appearance(defaults)
        if "formation_cycle_minimum_font_pt" in payload:
            self.set_formation_cycle_minimum_font_pt(
                normalize_overlay_min_font_pt(payload.get("formation_cycle_minimum_font_pt"))
            )
        visual_payload = payload.get("tactic_visuals")
        if isinstance(visual_payload, dict):
            try:
                self.set_tactic_visuals(
                    TacticVisualSettings(
                        **{
                            key: str(visual_payload.get(key) or "")
                            for key in self._TACTIC_COLOR_KEYS
                        }
                    )
                )
            except ValueError:
                self.set_tactic_visuals(self.DEFAULT_TACTIC_VISUALS)
        self.sync()

    def sync(self) -> None:
        self._settings.sync()




__all__ = [
    "AppSettings",
    "OverlayAppearance",
    "OverlayHotkeys",
    "TacticVisualSettings",
]
