# <img src="docs/icon.png" width="31" alt=""> Code Atlas

Code Atlas turns a folder, file or pasted snippet into an interactive map. All analysis runs on your computer. The [language catalog](LANGUAGES.md) lists **166 languages and formats** with syntax trees, **47** with control flow and **45** with data flow. Import and call resolution vary by language.

[Run from source](#run-from-source) · [Explore the examples](#try-the-examples) · [Compare changes](#compare-changes) · [Keyboard shortcuts](#navigate-the-graph) · [Contribute](CONTRIBUTING.md)

![Browse callers, step through an order, and rotate its dependency graph](docs/walkthrough.gif)

Download [the interactive sample](docs/Storefront.html) and open it in a browser to try panning, zooming and tracing connections offline. Still images show the [architecture](docs/architecture.png), [Python walkthrough](docs/flow.png), [multilingual project](docs/multilingual.png) and [API explorer](docs/api.png).

## Launch on Windows

Download the [latest release](https://github.com/aadhishankar2k7-bit/Code-Atlas/releases/latest). Choose **Code-Atlas-Windows-x64.exe** for portable use or **Code-Atlas-Setup-Windows-x64.exe** for installation.

Double-click **Code Atlas.exe** for portable use on 64-bit Windows. The unsigned executable includes Python, the parsers, examples and interface assets. It opens a desktop-style window in Microsoft Edge or Chrome, or tries your default browser. No installation or internet connection is needed.

For a Start menu shortcut, run **Code Atlas Setup.exe** and select **Install**. It installs a per-user copy in `%LOCALAPPDATA%\Programs\Code Atlas`. Close Code Atlas and run Setup again to update or uninstall. Both Windows files are unsigned.

For a source checkout, follow the [Python setup](#run-from-source). The executable is excluded from version control. The Windows wheels are included for offline installs.

The app uses an available port on `127.0.0.1`. It exits after about 150 seconds without contact from the window. If your browser suspended the tab and the app reports a lost connection, launch it again. **Save each project you want to keep with Ctrl+S before closing or reloading.** Tabs and edits are held in memory.

## Try the examples

**Python example** opens automatically. In **Architecture**, select `process_order` from `checkout.py`. Follow the two incoming calls from `main.py`, then click an outgoing connection in the inspector to jump to its source. Press **1** for **Project** to see the five imports between the six files.

Select `process_order` again in **Architecture** and press **3** for **Flow**. Inside the loop, the **True** branch of `if not in_stock(item)` returns `None`. **False** adds to the total and loops back. **Done** leads to the receipt. Press **4** for **Data Flow** and select `total` to see its definition, update and reads.

To follow one order, select `process_order` and choose **Walk through → Start walkthrough**. Step forward, back or play the 12 steps. The prefilled order produces a $14.00 receipt. Try again with the following input. The store has only two units, so the path takes the early return. Python's `None` appears as JSON `null`.

```json
{"items": [{"qty": 10, "stock": 2, "price": 100}]}
```

**Import → Multilingual example** opens six files in Python, TypeScript, JavaScript and Rust. Select `cartTotal` in `client/cart.ts`. It calls `lineTotal` in `pricing.ts` and `money` in `format.js`. In **Flow**, follow the `continue` path for nonpositive prices. Press **5** for **Syntax**, then double-click the statement block to inspect its children. Use **Up** to return.

**Import → API example** opens a pair of source snippets. Choose **Explore → API explorer** and follow the dashed connection from a TypeScript request to the Python route. The solid arrow leads to a SQL call inside the handler. Select a site and choose **Inspect in project** to see it in context. Open **Explore → Duplicate bodies** to compare two pricing functions.

The examples are parsed each time you load them. The source includes `example/`, `poly-example/` and the small API fixture in `web/io.js`. Use **Import → Python example** to reopen the first project.

## Explore a codebase

Open **Explore** or press **Ctrl+P** to find a tool. The path in the footer takes you back to a file, class or enclosing function.

| Tool | How to use it |
| --- | --- |
| Codebase tour | Follow the architecture in breadth-first order. The tour starts at declarations with no incoming links where possible. A starting point is a reading suggestion. Runtime entry points can differ. |
| Presentation | Start on the selected node in the visible graph. Use the arrow keys between stops or click a neighbor. Esc closes the presentation. |
| 3D view | Drag to orbit, Shift-drag to pan, scroll to zoom and click a node to select it. **Inspect** returns to the original map. Depth groups files or separates nodes in one file. |
| Diagram board | Pan and zoom across multiple maps. Add snapshots from open project tabs. Drag a frame to move its group, add notes or blocks and connect them manually. Double-click to rename. Dashed links are your annotations. Close the board and save the workspace to keep it. Snapshots retain their original labels when code changes. |
| API explorer | Inspect literal fetch, axios, requests and httpx calls, common Python route decorators, Express-style routes and direct SQL calls. A dashed line indicates a unique literal path and HTTP method match. Hosts, middleware, dynamic destinations and route prefixes can change the runtime result. SQL containment is limited to recognized enclosing handlers. |
| Duplicate bodies | Review nontrivial functions with matching normalized syntax. Identifier names and comments can differ. A match can still have distinct behavior. Python and Tree-sitter declarations with recognizable bodies are supported. |

### Compare changes

1. Select a function and open **Change simulator**. Edit a temporary file for any supported language. For recognized Python declarations you can also preview renaming or removal. Removal inserts `pass` to keep the surrounding block valid. Callers stay unchanged so missing links are visible.
2. Choose **Compare**. Select a change to read its source on both sides. Green indicates additions, red removals and amber edited declarations. These are static differences. They cannot predict every runtime failure. **Open as tab** preserves the proposed copy alongside your original.
3. To compare two projects, import them in separate tabs and use **Compare projects or functions**. Switch between files, architecture and individual functions. Matching uses file path, enclosing names, kind and occurrence order. Moves, overloads and renames can appear as removal and addition. Review the source for ambiguous cases.

For history, choose **Import → Watch folder with Git** at a local repository root. **Time Machine** browses up to 80 commits reachable from HEAD. Scrub, play, or open a read-only Git snapshot as a new in-memory project. **Architecture diff** compares those revisions, local branch tips (up to 200), and the current map. The left side supplies **Open snapshot**. Code Atlas reads local Git objects without checkout, staging or fetching. Parsing limits also apply to revisions.

### Import measurements

**Test coverage** reads LCOV, coverage.py JSON and Istanbul `coverage-final.json`. The percentage is the share of measured lines hit at least once. Multiple statements on one line count together. **Performance heatmap** reads Chrome or Node `.cpuprofile` self samples, or timing observations in milliseconds with one-based line numbers. The example below illustrates the import format.

```json
{"entries": [{"file": "checkout.py", "line": 7, "ms": 12.4}]}
```

Reports stay in the tab. Review file matches and use the same revision as your report. Gray means no matching measurement. Red indicates lower coverage or higher cost. Function ranges can overlap, so avoid summing nested results. Report import never executes profiling or test code.

### Local tools

Install [the VS Code extension](vscode/README.md) from **Code-Atlas.vsix** for VS Code or Insiders. In a trusted local folder, right-click a saved file and choose **Code Atlas: Map current symbol**. The extension passes the folder, file and line to the application. Select **Explore → Open in VS Code** in that watched tab to jump back to disk.

**Ask about this project** searches symbols and displays source excerpts with links between declarations. It works with no model. For generated explanations, start a trusted local Ollama installation with a downloaded model, choose **Local model**, review the evidence, then select **Ask locally**. The local service sends the question and up to 14,000 characters of evidence to `127.0.0.1:11434`. It skips models advertised as remote. No model is bundled or automatically downloaded. Check the model's answer against source. Use plain search for sensitive projects if you do not control the local model service.

## Explore your code

- **Open folder** preserves subfolder paths. Choose the root containing your packages, including `go.mod` for Go or the project root above `src/` for Python. A browser may call this an upload. Only the local Code Atlas service receives the selected source and relative paths.
- **Import files** opens one or more files by name. Select a single text file with an unfamiliar extension to pick its language manually. Use folder import when two files share a name or imports depend on subdirectories.
- **Paste code** suggests a language from the snippet. Check the selector, especially for short samples and ambiguous file types. You can change the language or type a recognized filename. Choose **Analyze code** or press **Ctrl+Enter**.
- Each import opens in its own tab. The regular folder and file pickers capture a snapshot. Choose **Watch folder with Git** to follow changes on disk.
- Open **Analysis notices** for parsing issues and limitations. A partial parse may still expose useful declarations and syntax. Select a failed file in the explorer to inspect its reported line if the text decoded.
- Click the language name in the bottom bar to search supported languages and extensions. The list puts languages used in this project first. If a selected language lacks Flow or Data Flow, Code Atlas opens Syntax and explains why.

### Navigate the graph

Click a node to highlight its neighbors and inspect the matching source. Use **Show full file** to see the selection in context or **Copy source** to copy its lines. Click a connection to follow it. In Flow, Data Flow and Syntax, use the upper-left scope picker to switch functions, methods or files. Some grammars only support control flow inside functions.

Drag a node to move it, drag the canvas to pan and scroll to zoom. Click or drag the minimap to navigate. Drag a panel divider to resize it. Hover a node and use **−** or **+** to collapse or expand its outgoing branches. A dependency with another visible caller may stay on screen.

**Group** combines related nodes. Expand a group to see internal connections. **Filters** and the explorer legend toggle node types. Individual nodes retain their original connections in the inspector even when filtered. Following a hidden connection reveals it.

The **layers** button beside the zoom controls enables semantic zoom. In Project, group by folder, then zoom into a group or file to reveal its contents. Zoom into a function to see its flow where supported. Zoom out to step back. You can also select a node and press **]** to go deeper. Hover a node and use its code button to preview a few lines inside the graph.

| Shortcut | Action |
| --- | --- |
| Ctrl+O / Ctrl+V | Open folder / paste code |
| Ctrl+K | Find files, declarations and current graph nodes, then use arrows and Enter |
| Ctrl+P | Search commands |
| Ctrl+S | Download the active tab as a workspace |
| E / B | Edit a local copy / bookmark or annotate the selected node |
| ] / [ | Go deeper / go back |
| Alt+Left | Go back |
| 1 / 2 / 3 / 4 / 5 | Project / Architecture / Flow / Data Flow / Syntax |
| + / − | Zoom in / out |
| F | Fit the current layout in view |
| L | Reapply automatic layout |
| M | Toggle the minimap |
| ? | Show help |

## Investigate a change

**Impact** follows incoming paths to the selected node. For example, select `process_order` in Architecture to find both callers. **Focus** also includes outgoing paths. Both work on the active graph, so a file import, class membership and a call can mean different things. Unresolved targets cannot be followed. Use Back to restore the previous map.

**Dependencies** groups recognized external and unresolved imports by ecosystem. Select a dependency and a use site to see the original line. Some references are standard library modules or names the resolver could not match locally. Code Atlas does not install packages, check versions or contact a registry.

**Health** links to import cycles, functions with at least five recognized decisions and possibly unused declarations. A name mentioned only once could still be an external entry point, callback or framework hook. Review each suggestion against the source.

**Walk through** lets you explore paths in Flow. The Python model reads JSON arguments, tracks values, and can follow simple local helpers across files. It supports a limited set of AST operations and stops on unsupported behavior or a resource limit. It never runs the imported program. Choose **Manual path** to make your own decisions. The other languages with Flow use manual steps and branch choices. Walkthroughs are capped at 400 steps.

### Watch a local project

Use **Import → Watch folder with Git** and select the local root. The active, visible tab checks file metadata about every three seconds while idle. Use **Live** to refresh immediately or pause. If a read fails, check the folder and resume. The native picker requires Tk when running from source. You can also start with a path from PowerShell.

```powershell
& ".\Code Atlas.exe" --watch "C:\projects\storefront"
```

Watching works without Git. **Changes** requires Git on PATH and a repository root containing a real `.git` directory and a readable HEAD commit. It compares supported working-tree files to HEAD, including staged and unstaged changes together. Select a changed file to inspect it. Large comparisons may omit some diffs. Renames appear as additions and deletions. Git comparisons use disk contents, so in-app drafts do not appear in the diff.

### Edit, save and share

- Select a node and press **E**. Type in the editor to preview changes to the graph. If a draft fails to parse, the previous map can stay visible until you fix it. **Save copy** downloads a file. **Revert** discards that file's draft and reloads the latest imported version. If the watched file also changes on disk, the draft stays active.
- Press **B** to mark a node or add a note. Use the bookmark icon on the tab bar to return. Source changes can move a bookmark. Under **Appearance**, choose Graphite, Midnight or Paper and adjust individual node colors.
- **Ctrl+S** downloads one `.atlas` workspace with the active project's source, current drafts in place of the imported text, notes, node positions, appearance and map state. Use **Import → Open workspace** to reanalyze the snapshot. It opens independently of any watched folder. Workspace files contain **unencrypted source code and notes**. Keep them private.
- **Export** saves the graph as SVG, PNG, a single-page raster PDF or self-contained interactive HTML. Open the HTML in a browser to pan, zoom and highlight connections without Code Atlas. These exports omit the full source panel and note text. Labels can still contain filenames, identifiers and literal code. Check them before sharing.

## How to read the maps

**Project** points from an importing file to a matching file in the selection. Conditional imports can appear. **Architecture** shows recognized functions, classes, methods, types and sections. Arrows can indicate calls, construction, inheritance or ownership. Repeated calls between two nodes can share an arrow. A call site in source does not guarantee execution.

Resolution uses declarations and imports in the selected project. Examples of supported cases include the following.

| Source | Relationships Code Atlas can resolve |
| --- | --- |
| Python | Local package and module imports, relative paths, aliases, function and class references, selected method calls |
| JavaScript, TypeScript and TSX | Relative imports, named and default exports, namespace aliases and common literal CommonJS patterns |
| Java and Kotlin | Explicit package imports within each language, including selected static members and aliases |
| Go | Unique same-package declarations and local imports with a matching `go.mod` and a unique target source file |
| Rust and Dart | Simple Rust `mod` and `use` forms, local Dart imports and prefixes |
| C and C++, PHP, Ruby, HTML and CSS | File links such as quoted includes, literal relative paths, `require_relative`, local script and stylesheet references |

An amber dot flags other references. Check **Other references** in the inspector for detected dynamic, ambiguous, external or unresolved names. For example, the type of `order` in the Python example's `receipt(order)` is unknown, so `order.item_count()` is dynamic. Different languages in a folder can form separate graphs. Code Atlas does not infer connections through web APIs, native interfaces, build systems or shared names. Some grammars expose only files and syntax. An absent arrow is not proof that there is no dependency.

**Flow** traces statements, decisions, loops and explicit returns for supported constructs. Expressions are generally atomic. Unsupported transfers can end a path with a notice. Runtime exception matching, implicit exceptions, generator suspension, macros and dynamic dispatch can change behavior.

**Data Flow** maps names to statements that read them. Arrows from statements to names show definitions, writes, modifications or deletions. These edges describe lexical accesses. They cannot tell which assignment supplied a runtime value, follow every object alias or infer side effects inside called functions.

**Syntax** displays source-located Python AST nodes or named Tree-sitter nodes, connected by containment. Select a branch and choose **Inspect children** or double-click it. The arrows beside the scope picker page through up to 12 children at a time. Small branches also show grandchildren.

## Privacy and limits

- Python uses the interpreter’s built-in `ast` parser. Other languages use bundled Tree-sitter grammars. The service parses uploaded text in a separate process with timeouts. It never executes imported programs, installs their dependencies or writes to their paths. The app has no telemetry, cloud service, paid API or AI dependency.
- Folder imports skip unknown file types, common dependency, cache and build folders such as `.venv`, `.git`, `node_modules`, `vendor`, `target` and `dist`, plus minified JavaScript and CSS and selected lock files. You can select supported files individually.
- Each selection can contain up to 1,000 recognized files and 16 MiB of source. Files over 2 MiB and excessively deep trees are skipped with a notice. The overall budget is 800,000 syntax nodes. If analysis times out or exceeds a limit, open a smaller folder.
- Graphs above 60 nodes start grouped. The canvas displays up to 900 nodes at a time. Use search, grouping or filters to navigate the rest.
- Python respects declared source encodings. Other files should be UTF-8 or UTF-16 with a byte-order mark. Grammar versions determine supported syntax. See [language detection and limitations](LANGUAGES.md) for ambiguous filenames and special cases.

## Run from source

Open a terminal in the project directory containing `launch.py`. Extract the archive first if you downloaded a ZIP. The interface requires the local service. Opening `web/index.html` directly will not start it.

### Offline setup on 64-bit Windows

Use **64-bit CPython 3.12** with pip. The included `windows-wheels/` contains the matching dependencies. Run these commands in PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-index --find-links windows-wheels -r requirements.txt
.\.venv\Scripts\python.exe launch.py
```

For subsequent launches, only the last command is needed. To run the server in a terminal and open the browser yourself, use `.\.venv\Scripts\python.exe launch.py --serve --port 8765` and visit [Code Atlas on this computer](http://127.0.0.1:8765/). Stop it with **Ctrl+C**. Omit `--port 8765` if the port is busy and use the printed address.

### Other environments

Use a Python environment with compatible native wheels for the versions in `requirements.txt`. The following macOS or Linux example assumes Python 3.12. Installing dependencies this way needs internet access once, unless you already have the matching wheels. Normal operation is offline.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python launch.py
```

### Verification and development

Run the tests from the source root after installing the dependencies. On macOS or Linux substitute `.venv/bin/python` for the Windows interpreter path.

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -v
```

The tests cover import targets, aliases, ambiguous and dynamic references, branches, loop back-edges, early returns, read/write direction, source encoding, malformed files, non-execution and same-origin access. They also check walkthrough limits, helper calls, health findings, folder refresh and Git comparisons in temporary repositories. The multilingual tests exercise real source samples for each grammar advertised with Flow or Data Flow.

| Path | Role |
| --- | --- |
| `launch.py`, `atlas/worker.py` | Local server, examples, window launcher and analysis process |
| `atlas/catalog.py`, `atlas/engine.py` | Language detection, input limits and analysis dispatch |
| `atlas/symbols.py`, `atlas/flow.py`, `atlas/dataflow.py` | Python declaration, dependency, control-flow and variable analysis |
| `atlas/polyglot.py`, `atlas/polyrefs.py` | Tree-sitter parsing, declarations, file links and call resolution |
| `atlas/polyflow.py`, `atlas/polydata.py`, `atlas/syntax.py` | Additional flow and data adapters, syntax navigation and token colors |
| `atlas/walk.py`, `atlas/insights.py`, `atlas/live.py` | Bounded Python modeling, code health, dependency inventory, watched folders and Git |
| `atlas/history.py`, `atlas/review.py`, `atlas/assistant.py` | Git snapshot reads, API sites, structural comparisons and optional loopback model access |
| `web/surface.js`, `web/compare.js`, `web/reports.js` | Diagram views, change previews, project comparisons, imported measurements and evidence search |
| `web/explore.js`, `web/board.js` | Tours, presentation, 3D navigation and editable diagrams |
| `web/app.js`, `web/io.js`, `web/languages.js` | View state, imports and language picker |
| `web/desk.js`, `web/studio.js` | Tabs, editor, refresh, workspaces, bookmarks, impact and focus |
| `web/walkthrough.js`, `web/themes.js`, `web/export.js` | Path playback, appearance and diagram exports |
| `web/model.js`, `web/layout.js`, `web/graph.js` | Grouping, layout, navigation and rendering |
| `web/explorer.js`, `web/inspector.js`, `web/ui.js` | File tree, source highlighting and shared controls |
| `web/vendor/` | D3, Dagre, Prism, Lucide, Geist, JetBrains Mono and license notices |

To add a bundled grammar, register its key, title and file patterns in `atlas/catalog.py`. Add declaration or link rules only where the grammar supplies evidence. Enable each extra view after adding a matching sample and regression tests.

### Third-party notices

The project includes notices for [interface libraries and fonts](web/vendor/LICENSES.txt), [parser packages](web/vendor/PARSER-LICENSES.txt) and [Python](web/vendor/PYTHON-LICENSE.txt).

### Build packages

Install PyInstaller 6 in the development environment. Build on the target operating system. On Windows, use a 64-bit Python and the .NET Framework 4 C# compiler. On macOS the script uses `ditto` and `hdiutil`. On Debian or Ubuntu it uses `dpkg-deb`.

```powershell
python -m pip install "pyinstaller>=6.11,<7"
python release/build.py
```

Outputs go to `dist/`. Windows produces a portable executable and per-user Setup. macOS targets a drag-to-Applications DMG. Linux targets a Debian package that installs `/usr/bin/code-atlas`. To build only the editor extension, run `python release/vsix.py`. These packages are unsigned.

The [build workflow](.github/workflows/build.yml) runs tests on Windows, macOS and Ubuntu and saves build artifacts. It runs on pull requests, manual dispatch, pushes to main or develop, and version tags. The `v1.1.0` tag publishes the [release packages](release/1.1.0.md) with SHA-256 checksums after all three builds pass.
