"""Per-song settings override dialog."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QScrollArea,
    QVBoxLayout,
)

from .config import _DEFAULTS
from .models import LLMProvider
from .settings_tab import ConversionSettingsForm

# The settings that only a song has (see QueueManager._run_next)
PER_SONG_ONLY = ("lyrics_text", "song_artist", "song_title", "streaming_url", "title_note")


def _show_whole_width(dialog: QDialog, scroll: QScrollArea) -> None:
    """Open the dialog wide enough for the form in ``scroll``, and let it get no
    narrower: the reset buttons are at the right edge of the form. (On a screen
    that is too narrow for it, the form has a scroll bar to the side.)"""
    needed = scroll.widget().minimumSizeHint().width() + scroll.verticalScrollBar().sizeHint().width()
    needed = min(needed, dialog.screen().availableGeometry().width())
    dialog.setMinimumSize(max(700, needed), 600)
    dialog.resize(max(800, needed), 700)


class PerSongSettingsDialog(QDialog):
    """Dialog for overriding conversion settings for a single queue item.

    Shows the full ``ConversionSettingsForm`` pre-populated with the
    global config merged with any existing per-song overrides.  On
    accept, the caller can retrieve the *overrides-only* dict: the values
    that differ from the global config, and the language once it was set by
    hand for the song, also when it equals the global one.
    """

    def __init__(
        self,
        global_config: dict,
        overrides: dict,
        llm_providers: list[LLMProvider],
        title: str = "",
        parent=None,
        *,
        keeps_chart_name: bool = False,
        named_by_link: bool = False,
    ):
        super().__init__(parent)
        self.setWindowTitle(f"Settings: {title}" if title else "Per-Song Settings")

        self._global_config = global_config
        # What an earlier visit stored of the language stays stored
        self._stored_language = [key for key in ("language_mode", "language") if key in overrides]

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Scroll area wrapping the form
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)

        # Merge global + overrides for initial display
        merged = {**global_config, **overrides}
        # (a setting of one song has no global value: a conversion never uses one)
        for key in PER_SONG_ONLY:
            merged[key] = overrides.get(key, _DEFAULTS[key])

        self._form = ConversionSettingsForm(merged, per_song=True, keeps_chart_name=keeps_chart_name,
                                            named_by_link=named_by_link)
        self._form.set_llm_providers(
            llm_providers,
            selected_id=merged.get("llm_provider_id", ""),
        )

        scroll.setWidget(self._form)
        _show_whole_width(self, scroll)
        layout.addWidget(scroll, 1)

        # Dialog buttons — styled consistently with app theme
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.RestoreDefaults
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn:
            ok_btn.setObjectName("primaryButton")
            ok_btn.setText("Save")

        cancel_btn = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        if cancel_btn:
            cancel_btn.setObjectName("ghostButton")

        restore_btn = buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults)
        if restore_btn:
            restore_btn.setToolTip("Clear all per-song overrides (use global defaults)")
            restore_btn.clicked.connect(self._restore_defaults)

        layout.addWidget(buttons)

        self._cleared = False

    def get_overrides(self) -> dict:
        """Return the settings of the song: those that differ from the global
        config, and a language set by hand (mode and language).

        If the user clicked "Restore Defaults", returns an empty dict.
        """
        if self._cleared:
            return {}

        form_values = self._form.collect_config()
        overrides = {}
        for key, value in form_values.items():
            global_value = _DEFAULTS[key] if key in PER_SONG_ONLY else self._global_config.get(key)
            if value != global_value:
                overrides[key] = value
        # Set by hand now: mode and language, which are one choice
        keys = ("language_mode", "language") if self._form.language_set_by_hand else self._stored_language
        for key in keys:
            overrides[key] = form_values[key]
        return overrides

    def _restore_defaults(self):
        """Mark all overrides as cleared and accept."""
        self._cleared = True
        self.accept()


class ReadOnlySettingsDialog(QDialog):
    """Read-only dialog showing the resolved settings used for a conversion.

    Reuses the same ConversionSettingsForm but disables all inputs.
    """

    def __init__(
        self,
        resolved_config: dict,
        llm_providers: list[LLMProvider],
        title: str = "",
        parent=None,
        *,
        keeps_chart_name: bool = False,
        named_by_link: bool = False,
    ):
        super().__init__(parent)
        self.setWindowTitle(
            f"Settings (read-only): {title}" if title else "Settings (read-only)"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)

        form = ConversionSettingsForm(resolved_config, per_song=True, keeps_chart_name=keeps_chart_name,
                                      named_by_link=named_by_link)
        form.set_llm_providers(
            llm_providers,
            selected_id=resolved_config.get("llm_provider_id", ""),
        )
        form.set_read_only()  # (its help buttons stay usable)

        scroll.setWidget(form)
        _show_whole_width(self, scroll)
        layout.addWidget(scroll, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        close_btn = buttons.button(QDialogButtonBox.StandardButton.Close)
        if close_btn:
            close_btn.setObjectName("ghostButton")
        layout.addWidget(buttons)
