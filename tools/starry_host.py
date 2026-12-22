"""Create a self-contained WebView2 front end from the two locked dependencies."""
from pathlib import Path
import hashlib
import os
import shutil
import subprocess
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SDK = "1.0.4402.50"
DIGEST = "ce932a5fc2e49a050839434eec3d31f8ff0b7cb8e2ffcc79cb541b256f4b1f2b"


def build(target):
    src = ROOT / "starry"
    target = Path(target).resolve()
    web = target / "web"
    web.mkdir(parents=True, exist_ok=True)
    sdk = ROOT / ".tmp" / "starry-sdk.zip"
    sdk.parent.mkdir(exist_ok=True)
    if not sdk.exists():
        url = f"https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/{SDK}/microsoft.web.webview2.{SDK}.nupkg"
        urllib.request.urlretrieve(url, sdk)
    if hashlib.sha256(sdk.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("WebView2 SDK 校验失败")
    refs = []
    with zipfile.ZipFile(sdk) as pack:
        for name in ("lib/net462/Microsoft.Web.WebView2.Core.dll", "lib/net462/Microsoft.Web.WebView2.WinForms.dll",
                     "runtimes/win-x64/native/WebView2Loader.dll", "LICENSE.txt"):
            file = target / Path(name).name
            file.write_bytes(pack.read(name))
            if name.startswith("lib/"):
                refs.append("/reference:" + str(file))
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    refs.extend("/reference:" + str(csc.parent / name) for name in (
        "System.Runtime.dll", "System.Runtime.InteropServices.WindowsRuntime.dll", "System.Threading.Tasks.dll", "System.Runtime.WindowsRuntime.dll"))
    refs.extend("/reference:" + str(Path(os.environ["WINDIR"]) / "System32/WinMetadata" / ("Windows." + name + ".winmd"))
                for name in ("Foundation", "Data", "Media", "Graphics", "Storage", "Globalization"))
    subprocess.run([str(csc), "/nologo", "/target:winexe", "/platform:x64", "/codepage:65001",
                    "/win32icon:" + str(src / "starry.ico"), "/out:" + str(target / "Station.exe"),
                    *refs, str(src / "Station.cs"), str(src / "Media.cs")], check=True)
    subprocess.run(["npm.cmd", "ci", "--ignore-scripts", "--no-fund", "--no-audit", "--prefer-offline"],
                   cwd=src, check=True)
    three = src / "node_modules/three"
    shutil.copyfile(three / "LICENSE", target / "THREE-LICENSE.txt")
    for name in ("three.module.js", "three.core.js"):
        shutil.copyfile(three / "build" / name, web / name)
    for name in ("loaders/GLTFLoader.js", "utils/BufferGeometryUtils.js", "utils/SkeletonUtils.js"):
        src_module = three / "examples/jsm" / name
        module = src_module.read_text("utf8").replace("from 'three'", "from './three.module.js'")
        (web / src_module.name).write_text(module.replace("../utils/", "./"), "utf8")
    for name in ("iss.glb", "NOTICE.txt"):
        shutil.copyfile(src / name, web / name)
    for file in ("inter.ttf", "inter-OFL.txt", "spacegrotesk.ttf", "spacegrotesk-OFL.txt", "jetbrainsmono.ttf", "jetbrainsmono-OFL.txt"):
        shutil.copyfile(ROOT / "assets/fonts" / file, web / file)
    for file in ("index.html", "style.css", "main.js", "scene.js", "studio.js", "studio.css", "navigation.js", "media.js", "media.css"):
        shutil.copyfile(src / "web" / file, web / file)


if __name__ == "__main__":
    build(ROOT / ".tmp/starry-preview/StarryUI")
