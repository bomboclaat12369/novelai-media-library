"""Assemble a Windows installation ZIP and its externally verifiable manifest."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
from xml.etree.ElementTree import parse

ROOT = Path(__file__).resolve().parent

def sha(data):
    return hashlib.sha256(data).hexdigest()

def runtime_notices():
    assets = json.loads((ROOT / "obj/project.assets.json").read_text(encoding="utf-8-sig"))
    sections = []
    for framework in assets["project"]["frameworks"].values():
        for pack in framework.get("downloadDependencies", []):
            name = pack["name"]
            if not name.lower().endswith(".app.runtime.win-x64"):
                continue
            version = pack["version"].strip("[]").split(",")[0].strip()
            roots = (Path(folder) / name.lower() / version for folder in assets["packageFolders"])
            directory = next(root for root in roots if root.is_dir())
            for path in sorted(directory.iterdir()):
                if path.name.upper() in {"LICENSE", "LICENSE.TXT", "THIRD-PARTY-NOTICES.TXT"}:
                    sections.append(name.encode() + b" / " + path.name.encode() + b"\r\n" + path.read_bytes())
    if not sections:
        raise ValueError("Could not locate the restored Windows runtime notices.")
    return b"\r\n\r\n".join(sections)

def package(build, output):
    version = parse(ROOT / "MediaSuite.csproj").findtext(".//Version")
    files = {"MediaSuite.exe": (build / "MediaSuite.exe").read_bytes()}
    if list(build.glob("*.dll")) or list(build.glob("*.runtimeconfig.json")):
        raise ValueError("Publish the self-contained single-file launcher before packaging.")
    files["Open-MainCodex.ps1"] = (ROOT / "Open-MainCodex.ps1").read_bytes()
    files["companion-session.py"] = (ROOT / "companion-session.py").read_bytes()
    files["story-bridge.py"] = (ROOT / "story-bridge.py").read_bytes()
    files["DotNet-Notices.txt"] = runtime_notices()
    output.mkdir(parents=True, exist_ok=True)
    package_path = output / f"Media-Suite-{version}.zip"
    manifest = {"version": version, "files": [{"name": n, "sha256": sha(b)} for n, b in files.items()]}
    with ZipFile(package_path, "w", ZIP_DEFLATED) as archive:
        def entry(name, data):
            info = ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data, compress_type=ZIP_DEFLATED)
        for name, data in files.items():
            entry("app/" + name, data)
        entry("files.json", json.dumps(manifest, indent=2))
        for name in ("Install.ps1","Install Media Suite.cmd"):
            entry(name, (ROOT / name).read_text(encoding="utf-8").replace("\n", "\r\n").encode("utf-8"))
    data = package_path.read_bytes()
    digest = sha(data)
    report = {"version": version, "file": package_path.name, "bytes": len(data), "sha256": digest}
    release_tag = "media-suite-v" + version
    download = "https://github.com/bomboclaat12369/novelai-media-library/releases/download/" + release_tag + "/" + package_path.name
    # All interpolated values originate in the build. User paths stay PowerShell values.
    script = (ROOT / "download.cmd.in").read_text().replace("@DOWNLOAD@",download).replace("@SHA256@",digest)
    (output / "Install-Media-Suite.cmd").write_bytes(script.replace("\n","\r\n").encode("ascii"))
    report["installer_sha256"] = sha((output / "Install-Media-Suite.cmd").read_bytes())
    (output / "media-suite-manifest.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, default=ROOT / "bin/Release/net8.0-windows/win-x64/publish")
    parser.add_argument("--out", type=Path, default=ROOT / "artifacts")
    args = parser.parse_args()
    package(args.build, args.out)
