# Code Atlas language support

The bundled catalog includes **166 languages and file formats**. Every entry supports **Syntax**, which shows containment in the parsed source. **Flow** traces recognized statements, decisions and loops in 47 entries. **Data Flow** maps variable reads and writes in 45. These counts include separate grammars for formats such as TypeScript and TSX.

The table below comes from `atlas/catalog.py`. **Yes** means an analyzer is available for that view. A dash means the app opens Syntax instead. Even with an analyzer, support varies by construct. Choose a complete function or method to try Flow. Project and Architecture may show a file, sections, declarations or resolved dependencies according to its grammar. See the [guide to relationships and limits](README.md#how-to-read-the-maps).

## Choose the parser

- Click the language name in the bottom bar to search the catalog in the app. Use **Import → Paste code** and choose a language explicitly to override a suggestion or inspect source with an unusual filename.
- A leading dot in the table usually indicates a file extension. Names such as `Makefile` and dotfiles such as `.bashrc` match the full filename. `Dockerfile.*` and `Containerfile.*` also use the Dockerfile grammar.
- Imported filenames are generally case-insensitive. Uppercase `.C` and `.H` select C++. A lowercase `.h` normally uses C, with recognition for C++ and Objective-C syntax.
- The detector checks `.m` for Objective-C before defaulting to MATLAB, `.v` for V before Verilog and `.pp` for Puppet before Pascal. Check the detected language for short or ambiguous files.
- Use complete fixed-format COBOL programs with an identification division. Standalone fragments and copybooks may be skipped even with a recognized extension.
- A filename can map to a related grammar. For example, `.ipynb` opens the notebook's JSON structure and `.mdx` uses Markdown. Embedded code and dialect-specific syntax may be incomplete. Source is never executed.

## Supported entries

| Language or format | File extensions and names | Flow | Data Flow |
| --- | --- | :---: | :---: |
| 1C Enterprise | `.bsl` `.os` | - | - |
| ActionScript | `.as` | Yes | Yes |
| Ada | `.adb` `.ads` `.ada` | Yes | - |
| Agda | `.agda` | - | - |
| Apex | `.cls` `.trigger` | Yes | Yes |
| Arduino | `.ino` `.pde` | Yes | Yes |
| Assembly | `.asm` `.s` `.nasm` | - | - |
| Astro | `.astro` | - | - |
| Bash / Shell | `.sh` `.bash` `.zsh` `.ksh` `.bashrc` `.zshrc` `.bash_profile` | Yes | Yes |
| Beancount | `.bean` `.beancount` | - | - |
| BibTeX | `.bib` | - | - |
| Bicep | `.bicep` | - | - |
| BitBake | `.bb` `.bbappend` `.bbclass` | - | - |
| C | `.c` `.h` | Yes | Yes |
| C# | `.cs` `.csx` | Yes | Yes |
| C++ | `.cpp` `.cc` `.cxx` `.c++` `.hh` `.hpp` `.hxx` `.h++` `.tpp` `.ipp` `.cppm` `.ixx` | Yes | Yes |
| Cairo | `.cairo` | - | - |
| Cap'n Proto | `.capnp` | - | - |
| Chatito | `.chatito` | - | - |
| Clarity | `.clar` | - | - |
| Clojure | `.clj` `.cljc` `.cljs` `.edn` | - | - |
| CMake | `.cmake` `CMakeLists.txt` | - | - |
| COBOL | `.cob` `.cbl` `.cobol` `.cpy` | - | - |
| Common Lisp | `.lisp` `.lsp` `.cl` `.asd` | - | - |
| CPON | `.cpon` | - | - |
| CSS | `.css` | - | - |
| CSV | `.csv` | - | - |
| CUDA | `.cu` `.cuh` | Yes | Yes |
| D | `.d` `.di` | Yes | Yes |
| Dart | `.dart` | Yes | Yes |
| Dockerfile | `Dockerfile` `Containerfile` `.dockerfile` | - | - |
| Doxygen | `.dox` | - | - |
| DTD | `.dtd` | - | - |
| Elixir | `.ex` `.exs` | - | - |
| Elm | `.elm` | - | - |
| Emacs Lisp | `.el` | - | - |
| Embedded templates | `.erb` `.ejs` | - | - |
| Erlang | `.erl` `.hrl` `.escript` | - | - |
| F# | `.fs` `.fsx` | - | - |
| F# signature | `.fsi` | - | - |
| Fennel | `.fnl` | - | - |
| FIRRTL | `.fir` | - | - |
| Fish | `.fish` | - | - |
| Fortran | `.f90` `.f` `.f77` `.f95` `.f03` `.f08` `.f18` `.for` `.fpp` | Yes | Yes |
| FunC | `.fc` `.func` | - | - |
| GDScript | `.gd` | Yes | Yes |
| Gettext | `.po` `.pot` | - | - |
| Git attributes | `.gitattributes` | - | - |
| Git ignore | `.gitignore` `.ignore` | - | - |
| Gleam | `.gleam` | - | Yes |
| GLSL | `.glsl` `.vert` `.frag` `.geom` `.tesc` `.tese` `.comp` | Yes | Yes |
| GN | `.gn` `.gni` | - | - |
| Go | `.go` | Yes | Yes |
| Go checksums | `go.sum` | - | - |
| Go module | `go.mod` | - | - |
| GraphQL | `.graphql` `.gql` `.graphqls` | - | - |
| Groovy | `.groovy` `.gradle` `.gvy` `Jenkinsfile` | - | - |
| GStreamer | `.gstlaunch` | - | - |
| Hack | `.hack` `.hhvm` | Yes | Yes |
| Hare | `.ha` | - | - |
| Haskell | `.hs` `.lhs` | - | - |
| Haxe | `.hx` | - | - |
| HCL | `.hcl` | - | - |
| HEEx | `.heex` | - | - |
| HLSL | `.hlsl` `.fx` `.fxh` | Yes | Yes |
| HTML | `.html` `.htm` `.xhtml` | - | - |
| Hyprlang | `.hyprlang` `hyprland.conf` | - | - |
| INI | `.ini` `.cfg` `.editorconfig` `.editorconfig` | - | - |
| ISPC | `.ispc` `.isph` | Yes | Yes |
| Janet | `.janet` | - | - |
| Java | `.java` | Yes | Yes |
| JavaScript / JSX | `.js` `.jsx` `.mjs` `.cjs` | Yes | Yes |
| JSDoc | `.jsdoc` | - | - |
| JSON | `.json` `.jsonc` `.ipynb` `.geojson` `.webmanifest` | - | - |
| Jsonnet | `.jsonnet` `.libsonnet` | - | - |
| Julia | `.jl` | Yes | Yes |
| Kconfig | `Kconfig` | - | - |
| KDL | `.kdl` | - | - |
| Kotlin | `.kt` `.kts` | Yes | Yes |
| LaTeX | `.tex` `.latex` `.sty` | - | - |
| Linker script | `.ld` `.lds` | - | - |
| LLVM IR | `.ll` | - | - |
| Lua | `.lua` | Yes | Yes |
| LuaDoc | `.luadoc` | - | - |
| Luau | `.luau` | Yes | Yes |
| Magik | `.magik` | - | - |
| Makefile | `Makefile` `GNUmakefile` `.mk` `.mak` | - | - |
| Markdown | `.md` `.mdx` `.markdown` `.mdown` | - | - |
| MATLAB | `.m` `.matlab` | Yes | Yes |
| Mermaid | `.mmd` `.mermaid` | - | - |
| Meson | `meson.build` `meson_options.txt` | - | - |
| NetLinx | `.axs` `.axi` | - | - |
| Nim | `.nim` `.nims` `.nimble` | Yes | Yes |
| Ninja | `.ninja` | - | - |
| Nix | `.nix` | - | - |
| NQC | `.nqc` | Yes | Yes |
| Objective-C | `.mm` `.objc` | Yes | Yes |
| OCaml | `.ml` | - | - |
| OCaml interface | `.mli` | - | - |
| Odin | `.odin` | - | - |
| Org | `.org` | - | - |
| Pascal | `.pas` `.pp` `.dpr` `.lpr` | Yes | - |
| Perl | `.pl` `.pm` `.perl` `.t` | Yes | Yes |
| PGN | `.pgn` | - | - |
| PHP | `.php` `.php3` `.php4` `.php5` `.php7` `.php8` `.phtml` | Yes | Yes |
| Pipe-separated values | `.psv` | - | - |
| Pony | `.pony` | - | - |
| PowerShell | `.ps1` `.psm1` `.psd1` | Yes | Yes |
| Prisma | `.prisma` | - | - |
| Properties | `.properties` | - | - |
| Protocol Buffers | `.proto` | - | - |
| Puppet | `.puppet` | - | - |
| PureScript | `.purs` | - | - |
| Python | `.py` `.pyw` `.pyi` | Yes | Yes |
| Python manifest | `MANIFEST.in` | - | - |
| Python requirements | `requirements.txt` `constraints.txt` | - | - |
| QML | `.qml` | Yes | Yes |
| QML directory | `qmldir` | - | - |
| R | `.r` `.rprofile` `.Rprofile` | Yes | Yes |
| Racket | `.rkt` `.rktl` | - | - |
| re2c | `.re` `.re2c` | - | - |
| Readline | `.inputrc` | - | - |
| Rego | `.rego` | - | - |
| reStructuredText | `.rst` | - | - |
| RON | `.ron` | - | - |
| Ruby | `.rb` `.rbw` `.rbs` `.rake` `.gemspec` `.ru` `Gemfile` `Rakefile` `Vagrantfile` `Podfile` | Yes | Yes |
| Rust | `.rs` | Yes | Yes |
| Scala | `.scala` `.sc` `.sbt` | Yes | Yes |
| Scheme | `.scm` `.ss` `.sld` | - | - |
| SCSS | `.scss` | - | - |
| Smali | `.smali` | - | - |
| Smithy | `.smithy` | - | - |
| Solidity | `.sol` | Yes | Yes |
| SPARQL | `.sparql` `.rq` | - | - |
| SQL | `.sql` `.ddl` `.dml` | - | - |
| Squirrel | `.nut` | Yes | Yes |
| Starlark | `.bzl` `.star` `BUILD` `BUILD.bazel` `WORKSPACE` | Yes | Yes |
| Svelte | `.svelte` | - | - |
| Swift | `.swift` | Yes | Yes |
| TableGen | `.td` | - | - |
| Tcl | `.tcl` `.tk` | Yes | - |
| Terraform | `.tf` `.tfvars` | - | - |
| Thrift | `.thrift` | - | - |
| TOML | `.toml` | - | - |
| Tree-sitter query | `.tsquery` | - | - |
| TSV | `.tsv` | - | - |
| TSX | `.tsx` | Yes | Yes |
| Twig | `.twig` | - | - |
| TypeScript | `.ts` `.mts` `.cts` | Yes | Yes |
| Typst | `.typ` | - | - |
| udev rules | `.rules` | - | - |
| Ungrammar | `.ungram` | - | - |
| Uxntal | `.tal` | - | - |
| V | `.vlang` | Yes | Yes |
| Verilog / SystemVerilog | `.v` `.sv` `.vh` `.svh` | - | - |
| VHDL | `.vhd` `.vhdl` | - | - |
| Vim script | `.vim` `.vimrc` | - | - |
| Vue | `.vue` | - | - |
| WebAssembly script | `.wast` | - | - |
| WebAssembly text | `.wat` | - | - |
| WGSL | `.wgsl` | - | - |
| XCompose | `.XCompose` | - | - |
| XML | `.xml` `.svg` `.xsd` `.xsl` `.xslt` `.resx` `.csproj` `.vbproj` `.fsproj` `.plist` `.axml` `.xaml` | - | - |
| YAML | `.yaml` `.yml` | - | - |
| Yuck | `.yuck` | - | - |
| Zig | `.zig` `.zon` | Yes | Yes |
