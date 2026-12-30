"""Build a self-contained extension from its local manifest and source."""

import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parents[1]
src = root / "vscode"
pkg = json.loads((src / "package.json").read_text("utf8"))
out = root / "dist"
out.mkdir(exist_ok=True)
manifest = f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
<Metadata>
<Identity Language="en-US" Id="{pkg["name"]}" Version="{pkg["version"]}" Publisher="{pkg["publisher"]}"/>
<DisplayName>Code Atlas</DisplayName>
<Description xml:space="preserve">{pkg["description"]}</Description>
<Categories>Visualization,Other</Categories>
<Properties><Property Id="Microsoft.VisualStudio.Code.Engine" Value="{pkg["engines"]["vscode"]}"/></Properties>
<Icon>extension/icon.png</Icon>
</Metadata>
<Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation>
<Dependencies/>
<Assets>
<Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/>
<Asset Type="Microsoft.VisualStudio.Services.Content.Details" Path="extension/README.md" Addressable="true"/>
<Asset Type="Microsoft.VisualStudio.Services.Icons.Default" Path="extension/icon.png" Addressable="true"/>
</Assets></PackageManifest>"""
types = {
    "vsixmanifest": "text/xml",
    "js": "application/javascript",
    "json": "application/json",
    "md": "text/markdown",
    "png": "image/png",
}
with ZipFile(out / "Code-Atlas.vsix", "w", ZIP_DEFLATED) as z:
    z.writestr("extension.vsixmanifest", manifest)
    z.writestr(
        "[Content_Types].xml",
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        + "".join(f'<Default Extension="{k}" ContentType="{v}"/>' for k, v in types.items())
        + "</Types>",
    )
    for name in ("README.md", "package.json", "extension.js", "icon.png"):
        z.write(src / name, "extension/" + name)
