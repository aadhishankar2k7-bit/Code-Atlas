const vscode = require("vscode");
const path = require("node:path");
const fs = require("node:fs");
const { spawn } = require("node:child_process");
function installed() {
  if (process.platform === "win32" && process.env.LOCALAPPDATA)
    return path.join(process.env.LOCALAPPDATA, "Programs", "Code Atlas", "Code Atlas.exe");
  if (process.platform === "darwin")
    return "/Applications/Code Atlas.app/Contents/MacOS/Code Atlas";
  return "/usr/bin/code-atlas";
}
async function launch() {
  const editor = vscode.window.activeTextEditor;
  if (
    !vscode.workspace.isTrusted ||
    !editor ||
    editor.document.uri.scheme !== "file" ||
    vscode.env.remoteName
  )
    return vscode.window.showWarningMessage("Open a local file in a trusted workspace.");
  const folder = vscode.workspace.getWorkspaceFolder(editor.document.uri);
  if (!folder) return vscode.window.showWarningMessage("Open the containing project folder first.");
  const config = vscode.workspace.getConfiguration("codeAtlas");
  let exe = config.get("executable") || installed();
  if (!path.isAbsolute(exe) || !fs.existsSync(exe)) {
    const picked = await vscode.window.showOpenDialog({
      title: "Choose the trusted Code Atlas executable",
      canSelectMany: false,
      canSelectFiles: true,
      canSelectFolders: false,
      openLabel: "Use Code Atlas",
    });
    if (!picked?.length) return;
    exe = picked[0].fsPath;
    if (
      !path.isAbsolute(exe) ||
      (process.platform === "win32" && !exe.toLowerCase().endsWith(".exe"))
    )
      throw Error("Choose the Code Atlas app executable.");
    await config.update("executable", exe, vscode.ConfigurationTarget.Global);
  }
  const root = folder.uri.fsPath;
  const rel = path.relative(root, editor.document.uri.fsPath);
  const args = [
    "--watch",
    root,
    "--select=" + rel,
    "--line",
    String(editor.selection.active.line + 1),
    "--editor",
    vscode.env.uriScheme === "vscode-insiders" ? "vscode-insiders" : "vscode",
  ];
  if (editor.document.isDirty)
    vscode.window.showInformationMessage("Code Atlas uses the last saved file on disk.");
  const app = spawn(exe, args, {
    cwd: path.dirname(exe),
    shell: false,
    detached: true,
    stdio: "ignore",
    windowsHide: true,
  });
  app.on("error", (err) =>
    vscode.window.showErrorMessage("Code Atlas could not start. " + err.message),
  );
  app.unref();
}
exports.activate = (context) => {
  context.subscriptions.push(
    vscode.commands.registerCommand("codeAtlas.open", () =>
      launch().catch((e) => vscode.window.showErrorMessage(e.message)),
    ),
  );
};
