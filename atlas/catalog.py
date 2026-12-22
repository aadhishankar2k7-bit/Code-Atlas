"""One allow-list shared by the browser file picker and the parser.

The third column contains suffixes or exact file names prefixed with '='.
Only the stable keys below may reach the native parser loader.
"""

import re
from pathlib import PurePosixPath

from .polydata import DATA_LANGUAGES
from .polyflow import FLOW_LANGUAGES

_TABLE = """
actionscript|ActionScript|as
ada|Ada|adb ads ada
agda|Agda|agda
apex|Apex|cls trigger
arduino|Arduino|ino pde
asm|Assembly|asm s nasm
astro|Astro|astro
bash|Bash / Shell|sh bash zsh ksh =.bashrc =.zshrc =.bash_profile
beancount|Beancount|bean beancount
bibtex|BibTeX|bib
bicep|Bicep|bicep
bitbake|BitBake|bb bbappend bbclass
bsl|1C Enterprise|bsl os
c|C|c h
cairo|Cairo|cairo
capnp|Cap'n Proto|capnp
chatito|Chatito|chatito
clarity|Clarity|clar
clojure|Clojure|clj cljc cljs edn
cmake|CMake|cmake =CMakeLists.txt
cobol|COBOL|cob cbl cobol cpy
commonlisp|Common Lisp|lisp lsp cl asd
cpon|CPON|cpon
cpp|C++|cpp cc cxx c++ hh hpp hxx h++ tpp ipp cppm ixx
csharp|C#|cs csx
css|CSS|css
csv|CSV|csv
cuda|CUDA|cu cuh
d|D|d di
dart|Dart|dart
dockerfile|Dockerfile|=Dockerfile =Containerfile dockerfile
doxygen|Doxygen|dox
dtd|DTD|dtd
elisp|Emacs Lisp|el
elixir|Elixir|ex exs
elm|Elm|elm
embeddedtemplate|Embedded templates|erb ejs
erlang|Erlang|erl hrl escript
fennel|Fennel|fnl
firrtl|FIRRTL|fir
fish|Fish|fish
fortran|Fortran|f90 f f77 f95 f03 f08 f18 for fpp
fsharp|F#|fs fsx
fsharp_signature|F# signature|fsi
func|FunC|fc func
gdscript|GDScript|gd
gitattributes|Git attributes|=.gitattributes
gitignore|Git ignore|=.gitignore =.ignore
gleam|Gleam|gleam
glsl|GLSL|glsl vert frag geom tesc tese comp
gn|GN|gn gni
go|Go|go
gomod|Go module|=go.mod
gosum|Go checksums|=go.sum
graphql|GraphQL|graphql gql graphqls
groovy|Groovy|groovy gradle gvy =Jenkinsfile
gstlaunch|GStreamer|gstlaunch
hack|Hack|hack hhvm
hare|Hare|ha
haskell|Haskell|hs lhs
haxe|Haxe|hx
hcl|HCL|hcl
heex|HEEx|heex
hlsl|HLSL|hlsl fx fxh
html|HTML|html htm xhtml
hyprlang|Hyprlang|hyprlang =hyprland.conf
ini|INI|ini cfg editorconfig =.editorconfig
ispc|ISPC|ispc isph
janet|Janet|janet
java|Java|java
javascript|JavaScript / JSX|js jsx mjs cjs
jsdoc|JSDoc|jsdoc
json|JSON|json jsonc ipynb geojson webmanifest
jsonnet|Jsonnet|jsonnet libsonnet
julia|Julia|jl
kconfig|Kconfig|=Kconfig
kdl|KDL|kdl
kotlin|Kotlin|kt kts
latex|LaTeX|tex latex sty
linkerscript|Linker script|ld lds
llvm|LLVM IR|ll
lua|Lua|lua
luadoc|LuaDoc|luadoc
luau|Luau|luau
make|Makefile|=Makefile =GNUmakefile mk mak
markdown|Markdown|md mdx markdown mdown
matlab|MATLAB|m matlab
mermaid|Mermaid|mmd mermaid
meson|Meson|=meson.build =meson_options.txt
netlinx|NetLinx|axs axi
nim|Nim|nim nims nimble
ninja|Ninja|ninja
nix|Nix|nix
nqc|NQC|nqc
objc|Objective-C|mm objc
ocaml|OCaml|ml
ocaml_interface|OCaml interface|mli
odin|Odin|odin
org|Org|org
pascal|Pascal|pas pp dpr lpr
perl|Perl|pl pm perl t
pgn|PGN|pgn
php|PHP|php php3 php4 php5 php7 php8 phtml
po|Gettext|po pot
pony|Pony|pony
powershell|PowerShell|ps1 psm1 psd1
prisma|Prisma|prisma
properties|Properties|properties
proto|Protocol Buffers|proto
psv|Pipe-separated values|psv
puppet|Puppet|puppet
purescript|PureScript|purs
pymanifest|Python manifest|=MANIFEST.in
python|Python|py pyw pyi
qmldir|QML directory|=qmldir
qmljs|QML|qml
query|Tree-sitter query|tsquery
r|R|r rprofile =.Rprofile
racket|Racket|rkt rktl
re2c|re2c|re re2c
readline|Readline|=.inputrc
rego|Rego|rego
requirements|Python requirements|=requirements.txt =constraints.txt
ron|RON|ron
rst|reStructuredText|rst
ruby|Ruby|rb rbw rbs rake gemspec ru =Gemfile =Rakefile =Vagrantfile =Podfile
rust|Rust|rs
scala|Scala|scala sc sbt
scheme|Scheme|scm ss sld
scss|SCSS|scss
smali|Smali|smali
smithy|Smithy|smithy
solidity|Solidity|sol
sparql|SPARQL|sparql rq
swift|Swift|swift
sql|SQL|sql ddl dml
squirrel|Squirrel|nut
starlark|Starlark|bzl star =BUILD =BUILD.bazel =WORKSPACE
svelte|Svelte|svelte
tablegen|TableGen|td
tcl|Tcl|tcl tk
terraform|Terraform|tf tfvars
thrift|Thrift|thrift
toml|TOML|toml
tsv|TSV|tsv
tsx|TSX|tsx
twig|Twig|twig
typescript|TypeScript|ts mts cts
typst|Typst|typ
udev|udev rules|rules
ungrammar|Ungrammar|ungram
uxntal|Uxntal|tal
v|V|vlang
verilog|Verilog / SystemVerilog|v sv vh svh
vhdl|VHDL|vhd vhdl
vim|Vim script|vim =.vimrc
vue|Vue|vue
wast|WebAssembly script|wast
wat|WebAssembly text|wat
wgsl|WGSL|wgsl
xcompose|XCompose|=.XCompose
xml|XML|xml svg xsd xsl xslt resx csproj vbproj fsproj plist axml xaml
yaml|YAML|yaml yml
yuck|Yuck|yuck
zig|Zig|zig zon
magik|Magik|magik
"""

# Explicit allow-list for statement/data analysis. Other grammars still get
# their real syntax tree, source navigation and any recognized declarations.
EXECUTABLE = FLOW_LANGUAGES | {"python"}

CATALOG = {}
NAMES = {}
EXTENSIONS = {}
for record in _TABLE.strip().splitlines():
    key, title, patterns = record.split("|")
    CATALOG[key] = {
        "name": title,
        "patterns": patterns.split(),
        "flow": key in EXECUTABLE,
        "data": key == "python" or key in DATA_LANGUAGES,
    }
    for pattern in patterns.split():
        if pattern.startswith("="):
            NAMES[pattern[1:].lower()] = key
        else:
            EXTENSIONS[pattern] = key


def language_for(path, text="", explicit=None):
    if explicit:
        if explicit not in CATALOG:
            raise ValueError("Unknown language selection.")
        return explicit
    file = PurePosixPath(path)
    name, ext = file.name.lower(), file.suffix[1:].lower()
    if name in NAMES:
        return NAMES[name]
    if name.startswith(("dockerfile.", "containerfile.")):
        return "dockerfile"
    if file.suffix in (".C", ".H"):
        return "cpp"
    if ext in ("m", "h") and re.search(
        r"(?m)^\s*(?:@(?:implementation|interface|protocol)|#import)\b", text
    ):
        return "objc"
    if ext == "h" and re.search(r"\b(?:namespace|class|template)\s+[\w<]", text):
        return "cpp"
    if ext == "v" and re.search(r"(?m)^\s*(?:pub\s+)?fn\s+", text):
        return "v"
    if ext == "pp" and re.search(r"(?m)^\s*(?:class|define|node)\s+", text):
        return "puppet"
    if ext not in EXTENSIONS:
        raise ValueError(f"Unsupported source format: {file.name}")
    return EXTENSIONS[ext]
