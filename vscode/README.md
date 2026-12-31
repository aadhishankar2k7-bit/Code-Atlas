# Code Atlas for VS Code

Install the local VSIX using **Extensions → … → Install from VSIX** in VS Code or VS Code Insiders. Open a saved file in a trusted local folder. Right-click in the editor and choose **Code Atlas: Map current symbol**. On first use, choose the portable executable if the app is outside its standard install location. You can change the path in the user setting `codeAtlas.executable`.

The command launches a fresh local window watching the folder on disk, with the nearest enclosing declaration selected when available. Save edits first if you want the graph to reflect them. Use **Explore → Open in VS Code** in that window to jump back. Remote workspaces and unsaved buffers are excluded.
