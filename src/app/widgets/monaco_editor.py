from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QObject, Property, QUrl, Signal, Slot
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView


class MonacoBridge(QObject):
    initialized = Signal()
    send_data = Signal(str, str)
    valueChanged = Signal(str)
    languageChanged = Signal(str)
    themeChanged = Signal(str)
    textChanged = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._active = False
        self._queue: list[tuple[str, object]] = []
        self._value = ""
        self._language = "python"
        self._theme = "vs-dark"

    def _send(self, name: str, value: object) -> None:
        if self._active:
            self.send_data.emit(name, json.dumps(value))
        else:
            self._queue.append((name, value))

    @Property(str, notify=valueChanged)
    def value(self) -> str:
        return self._value

    @value.setter
    def value(self, value: str) -> None:
        if self._value == value:
            return
        self._value = value
        self.valueChanged.emit(value)
        self.textChanged.emit(value)

    @Property(str, notify=languageChanged)
    def language(self) -> str:
        return self._language

    @language.setter
    def language(self, value: str) -> None:
        self._language = value
        self.languageChanged.emit(value)

    @Property(str, notify=themeChanged)
    def theme(self) -> str:
        return self._theme

    @theme.setter
    def theme(self, value: str) -> None:
        self._theme = value
        self.themeChanged.emit(value)

    @Slot()
    def init(self) -> None:
        self._active = True
        self.initialized.emit()
        for name, value in self._queue:
            self.send_data.emit(name, json.dumps(value))
        self._queue.clear()

    @Slot(str, str)
    def receive_from_js(self, name: str, payload: str) -> None:
        value = json.loads(payload)
        if name == "value":
            self.value = value
        elif name == "language":
            self.language = value
        elif name == "theme":
            self.theme = value

    def set_text(self, text: str) -> None:
        self._send("value", text)

    def set_language(self, language: str) -> None:
        self.language = language
        self._send("language", language)

    def set_theme(self, theme: str) -> None:
        self.theme = theme
        self._send("theme", theme)

    def send_options(self, options: dict[str, object]) -> None:
        self._send("options", options)


class MonacoPage(QWebEnginePage):
    def javaScriptConsoleMessage(self, level, message, line_number, source_id):  # pragma: no cover
        return


class MonacoEditor(QWebEngineView):
    initialized = Signal()
    textChanged = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._bridge = MonacoBridge(self)
        self._bridge.initialized.connect(self.initialized)
        self._bridge.textChanged.connect(self.textChanged)

        page = MonacoPage(self)
        self.setPage(page)
        self._channel = QWebChannel(page)
        self._channel.registerObject("bridge", self._bridge)
        page.setWebChannel(self._channel)

        html_path = Path(__file__).resolve().parents[1] / "resources" / "monaco_editor.html"
        self.setUrl(QUrl.fromLocalFile(str(html_path)))

    def text(self) -> str:
        return self._bridge.value

    def setText(self, text: str) -> None:
        self._bridge.set_text(text)

    def setLanguage(self, language: str) -> None:
        self._bridge.set_language(language)

    def setTheme(self, theme: str) -> None:
        self._bridge.set_theme(theme)

    def updateOptions(self, options: dict[str, object]) -> None:
        self._bridge.send_options(options)
