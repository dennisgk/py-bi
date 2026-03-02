let bridge = null;
let editor = null;
let suppressValueChange = false;

function sendToPython(name, value) {
  if (!bridge) {
    return;
  }
  bridge.receive_from_js(name, JSON.stringify(value));
}

function applyPythonUpdate(name, payload) {
  if (!editor) {
    return;
  }

  const value = JSON.parse(payload);
  switch (name) {
    case "value":
      suppressValueChange = true;
      editor.setValue(value);
      suppressValueChange = false;
      sendToPython("value", editor.getValue());
      break;
    case "language":
      monaco.editor.setModelLanguage(editor.getModel(), value);
      sendToPython("language", value);
      break;
    case "theme":
      monaco.editor.setTheme(value);
      sendToPython("theme", value);
      break;
    case "options":
      editor.updateOptions(value || {});
      break;
  }
}

require.config({ paths: { vs: "../../monaco_runtime/node_modules/monaco-editor/min/vs" } });
require(["vs/editor/editor.main"], function () {
  editor = monaco.editor.create(document.getElementById("container"), {
    value: "",
    language: "python",
    theme: "vs-dark",
    automaticLayout: true,
    minimap: { enabled: false },
    fontFamily: "Cascadia Code, Consolas, monospace",
    fontSize: 13,
    lineNumbers: "on",
    renderLineHighlight: "line",
    scrollBeyondLastLine: false,
    wordWrap: "off",
    tabSize: 4,
    insertSpaces: true,
    readOnly: true,
  });

  editor.onDidChangeModelContent(function () {
    if (!suppressValueChange) {
      sendToPython("value", editor.getValue());
    }
  });
});

window.addEventListener("load", function () {
  new QWebChannel(qt.webChannelTransport, function (channel) {
    bridge = channel.objects.bridge;
    bridge.send_data.connect(applyPythonUpdate);
    bridge.init();
  });
});
