r"""Local Real 2D Pet Model + Multi-Photo Fusion + 8-Outfit Wardrobe + Custom Windows .exe Build Server.

Listens on http://127.0.0.1:8765 so the WeChat Mini Program Demo can:
1. POST /api/upload-pet     -> Upload 1-4 multi-angle pet photos -> fuses coat/socks/markings -> returns 20 2D sprites
2. POST /api/restyle-pet    -> Change species/style/remove a photo without re-uploading -> regenerates cleanly
3. POST /api/change-outfit  -> Instantly dress any pet (including Popo sample!) in any of 8 outfits (cached on disk!)
4. POST /api/build-exe      -> Bundles ALL 8 outfits + custom behaviors + multi-pet rules into a REAL Windows Setup .exe
5. GET  /downloads/...      -> Direct downloadable .exe link (also saved in exports/)
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import mimetypes
import re
import shutil
import subprocess
import sys
import time
import uuid
from email.parser import BytesParser
from email.policy import default as email_default_policy
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.pet_model_renderer import (
    OUTFIT_CATALOG,
    VALID_OUTFIT_IDS,
    extract_pet_coat_multi,
    generate_full_sprite_set_from_coat,
    make_popo_coat,
)
from scripts.build_installer import find_iscc

HOST = "127.0.0.1"
PORT = 8765
JOBS_DIR = ROOT / "backend" / "jobs"
PETS_DIR = JOBS_DIR / "pets"
BUILDS_DIR = JOBS_DIR / "builds"
EXPORTS_DIR = ROOT / "exports"
TEMPLATE_APP_DIR = ROOT / "dist" / "PopoDesktopPet"
POPO_SPRITES_DIR = ROOT / "assets" / "sprites"


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "", name).strip()
    return cleaned or "我的桌宠"


def _parse_multipart(content_type: str, body: bytes) -> tuple[dict[str, str], dict[str, tuple[str, bytes]]]:
    """Pure Python 3.12 stdlib multipart/form-data parser (no deprecated cgi module)."""
    header = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
    msg = BytesParser(policy=email_default_policy).parsebytes(header + body)
    fields: dict[str, str] = {}
    files: dict[str, tuple[str, bytes]] = {}
    if msg.is_multipart():
        for part in msg.iter_parts():
            disp = part.get_content_disposition()
            if disp != "form-data":
                continue
            name = part.get_param("name", header="content-disposition")
            filename = part.get_filename()
            payload = part.get_payload(decode=True) or b""
            if not name:
                continue
            if filename is not None:
                files[name] = (filename, payload)
            else:
                fields[name] = payload.decode("utf-8", errors="replace")
    return fields, files


def _load_pet_meta(pet_id: str) -> dict:
    meta_file = PETS_DIR / pet_id / "meta.json"
    if meta_file.exists():
        return json.loads(meta_file.read_text(encoding="utf-8"))
    return {"styleId": "sticker", "species": "auto", "outfitId": "none", "photos": [], "ver": 1}


def _save_pet_meta(pet_id: str, meta: dict) -> None:
    pet_root = PETS_DIR / pet_id
    pet_root.mkdir(parents=True, exist_ok=True)
    (pet_root / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def _list_pet_photos(pet_id: str) -> list[Path]:
    photos_dir = PETS_DIR / pet_id / "photos"
    if photos_dir.is_dir():
        found = sorted(p for p in photos_dir.iterdir() if p.is_file())
        if found:
            return found
    # Backwards compatibility with legacy single photo.*
    pet_root = PETS_DIR / pet_id
    if pet_root.is_dir():
        return sorted(p for p in pet_root.glob("photo.*") if p.is_file())
    return []


def _sprite_urls_for(pet_id: str, outfit_id: str, names: list[str], ver: int) -> dict[str, str]:
    return {
        name: f"http://{HOST}:{PORT}/pet-assets/{pet_id}/{outfit_id}/{name}.png?v={ver}"
        for name in names
    }


def _ensure_pet_outfit(
    pet_id: str,
    outfit_id: str,
    style_id: str | None = None,
    species: str | None = None,
    force_rebuild: bool = False,
) -> tuple[dict[str, str], dict, int]:
    """Ensure all 20 sprites exist for (pet_id, outfit_id), using disk cache when unchanged."""
    oid = outfit_id if outfit_id in VALID_OUTFIT_IDS else "none"

    if pet_id == "sample_popo":
        pet_root = PETS_DIR / "sample_popo"
        out_dir = pet_root / "outfits" / oid
        ver = 1
        if oid == "none":
            # Original hand-painted Popo art when wearing no extra clothes!
            out_dir.mkdir(parents=True, exist_ok=True)
            if not (out_dir / "idle_sit.png").exists():
                for png in POPO_SPRITES_DIR.glob("*.png"):
                    shutil.copy2(png, out_dir / png.name)
        elif force_rebuild or not (out_dir / "idle_sit.png").exists():
            coat = make_popo_coat()
            generate_full_sprite_set_from_coat(coat, "cat", out_dir, outfit_id=oid)
        names = [p.stem for p in sorted(out_dir.glob("*.png"))]
        analysis = {
            "photoCount": 4,
            "detectedSpecies": "cat",
            "speciesLabel": "萌猫体型",
            "pattern": "tabby",
            "patternLabel": "海豹山猫纹·白手套",
            "hasSocks": True,
            "fluffy": True,
            "confidence": 98,
            "tip": "示范猫 Popo · 完整 8 套衣橱已就绪",
        }
        return _sprite_urls_for("sample_popo", oid, names, ver), analysis, ver

    meta = _load_pet_meta(pet_id)
    prev_style = meta.get("styleId", "sticker")
    prev_species = meta.get("species", "auto")
    eff_style = style_id or prev_style
    eff_species = species or prev_species

    outfits_root = PETS_DIR / pet_id / "outfits"
    if force_rebuild or eff_style != prev_style or eff_species != prev_species:
        shutil.rmtree(outfits_root, ignore_errors=True)
        meta["ver"] = int(meta.get("ver", 1)) + 1

    meta["styleId"] = eff_style
    meta["species"] = eff_species
    meta["outfitId"] = oid

    photos = _list_pet_photos(pet_id)
    if not photos:
        raise ValueError("No uploaded photos found for pet")

    out_dir = outfits_root / oid
    if not (out_dir / "idle_sit.png").exists():
        coat, sp, analysis = extract_pet_coat_multi(photos, style_id=eff_style, species=eff_species)
        saved = generate_full_sprite_set_from_coat(coat, sp, out_dir, outfit_id=oid)
        meta["analysis"] = analysis
        names = list(saved.keys())
    else:
        names = [p.stem for p in sorted(out_dir.glob("*.png"))]
        analysis = meta.get("analysis") or {}
        if not analysis:
            _, _, analysis = extract_pet_coat_multi(photos, style_id=eff_style, species=eff_species)
            meta["analysis"] = analysis

    _save_pet_meta(pet_id, meta)
    ver = int(meta.get("ver", 1))
    return _sprite_urls_for(pet_id, oid, names, ver), analysis, ver


def _ensure_all_outfits_for_pet(pet_id: str, style_id: str, species: str) -> Path:
    """Ensure ALL 8 outfits are rendered & cached in pets/<pet_id>/outfits/<oid>/ (parallelized!)."""
    outfits_root = PETS_DIR / pet_id / "outfits"
    outfits_root.mkdir(parents=True, exist_ok=True)

    if pet_id == "sample_popo":
        coat = make_popo_coat()
        sp = "cat"
        none_dir = outfits_root / "none"
        none_dir.mkdir(parents=True, exist_ok=True)
        if not (none_dir / "idle_sit.png").exists():
            for png in POPO_SPRITES_DIR.glob("*.png"):
                shutil.copy2(png, none_dir / png.name)
        missing = [o["id"] for o in OUTFIT_CATALOG if o["id"] != "none" and not (outfits_root / o["id"] / "idle_sit.png").exists()]
    else:
        photos = _list_pet_photos(pet_id)
        if not photos:
            return _ensure_all_outfits_for_pet("sample_popo", style_id, "cat")
        coat, sp, _ = extract_pet_coat_multi(photos, style_id=style_id, species=species)
        missing = [o["id"] for o in OUTFIT_CATALOG if not (outfits_root / o["id"] / "idle_sit.png").exists()]

    if missing:
        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = [
                pool.submit(generate_full_sprite_set_from_coat, coat, sp, outfits_root / oid, oid)
                for oid in missing
            ]
            for f in futs:
                f.result()
    return outfits_root


def _make_custom_installer_art(lead_sprites_dir: Path, out_dir: Path) -> tuple[Path, Path, Path]:
    """Generate personalized .ico & Inno Setup wizard art using THE USER'S OWN PET (wearing chosen outfit!)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    idle_path = lead_sprites_dir / "idle_sit.png"
    src = Image.open(idle_path).convert("RGBA")
    w, h = src.size
    face_crop = src.crop((int(w * 0.14), int(h * 0.04), int(w * 0.86), int(h * 0.76)))

    ico_path = out_dir / "pet.ico"
    face_crop.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )

    small = Image.new("RGBA", (55, 55), (255, 251, 244, 255))
    small.alpha_composite(face_crop.resize((51, 51), Image.Resampling.LANCZOS), (2, 2))
    small_bmp = out_dir / "wizard_small.bmp"
    small.convert("RGB").save(small_bmp, format="BMP")

    side = Image.new("RGBA", (164, 314), (252, 245, 234, 255))
    draw = ImageDraw.Draw(side)
    for y in range(314):
        t = y / 313.0
        draw.line([(0, y), (163, y)], fill=(int(253 - 14 * t), int(246 - 18 * t), int(235 - 20 * t), 255))
    draw.rectangle([0, 294, 163, 313], fill=(224, 196, 168, 255))

    desk_p = lead_sprites_dir / "work_desk_idle.png"
    desk_img = Image.open(desk_p if desk_p.exists() else idle_path).convert("RGBA")
    side.alpha_composite(desk_img.resize((152, 152), Image.Resampling.LANCZOS), (6, 126))

    sw_p = lead_sprites_dir / "winter_sweater.png"
    sw_img = Image.open(sw_p if sw_p.exists() else idle_path).convert("RGBA")
    side.alpha_composite(sw_img.resize((96, 96), Image.Resampling.LANCZOS), (34, 18))

    side_bmp = out_dir / "wizard_side.bmp"
    side.convert("RGB").save(side_bmp, format="BMP")
    return ico_path, small_bmp, side_bmp


def compile_custom_exe(payload: dict) -> dict:
    """Assemble custom sprites + ALL 8 outfits + pet_profile.json onto pre-built runtime and compile real Setup .exe!"""
    if not (TEMPLATE_APP_DIR / "PopoDesktopPet.exe").exists():
        raise RuntimeError("Universal runtime template dist/PopoDesktopPet not found.")

    iscc = find_iscc()
    if iscc is None:
        raise RuntimeError("Inno Setup (ISCC.exe) not found on this machine.")

    job_id = uuid.uuid4().hex[:10]
    job_dir = BUILDS_DIR / job_id
    stage_app = job_dir / "app"
    art_dir = job_dir / "art"
    out_dir = job_dir / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)

    shutil.copytree(TEMPLATE_APP_DIR, stage_app)
    internal_assets = stage_app / "_internal" / "assets"
    pets_assets_root = internal_assets / "pets"
    pets_assets_root.mkdir(parents=True, exist_ok=True)

    pets_in = payload.get("pets") or []
    if not pets_in:
        raise ValueError("At least 1 pet is required")

    profile_pets: list[dict] = []
    lead_sprites_dir: Path | None = None

    for idx, p in enumerate(pets_in):
        folder_name = f"pet_{idx}"
        dst_pet_dir = pets_assets_root / folder_name
        dst_pet_dir.mkdir(parents=True, exist_ok=True)

        pet_id = str(p.get("serverPetId") or "").strip() or "sample_popo"
        style_id = str(p.get("art_style") or p.get("styleId") or "sticker")
        species = str(p.get("species") or "auto")
        default_outfit = str(p.get("outfit_id") or p.get("outfitId") or "none")
        if default_outfit not in VALID_OUTFIT_IDS:
            default_outfit = "none"

        # Ensure ALL 8 outfits are generated & bundled inside this pet's folder!
        src_outfits_root = _ensure_all_outfits_for_pet(pet_id, style_id=style_id, species=species)
        shutil.copytree(src_outfits_root, dst_pet_dir / "outfits", dirs_exist_ok=True)

        # Copy the chosen default outfit into pet root as immediate fallback too
        chosen_dir = dst_pet_dir / "outfits" / default_outfit
        if not chosen_dir.exists():
            chosen_dir = dst_pet_dir / "outfits" / "none"
        for png in chosen_dir.glob("*.png"):
            shutil.copy2(png, dst_pet_dir / png.name)

        if lead_sprites_dir is None:
            lead_sprites_dir = chosen_dir

        profile_pets.append(
            {
                "slot": idx + 1,
                "name": str(p.get("name") or f"毛孩子{idx + 1}号").strip(),
                "age": str(p.get("age") or "2岁").strip(),
                "sprites_folder": folder_name,
                "default_outfit": default_outfit,
                "custom_behaviors": p.get("custom_behaviors") or [],
                "dialogues": p.get("dialogues") or {},
            }
        )

    assert lead_sprites_dir is not None
    shutil.copytree(lead_sprites_dir, internal_assets / "sprites", dirs_exist_ok=True)

    lead_name = _safe_filename(profile_pets[0]["name"])
    app_display = f"{lead_name}等{len(profile_pets)}只桌面宠物" if len(profile_pets) > 1 else f"{lead_name} 桌面宠物"
    base_filename = (
        f"{lead_name}等{len(profile_pets)}只桌宠_一键安装"
        if len(profile_pets) > 1
        else f"{lead_name}桌宠_一键安装"
    )
    safe_dir_slug = "Pet_" + hashlib.md5(app_display.encode("utf-8")).hexdigest()[:8]
    app_guid = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"tablepopo.custom.{app_display}")).upper()

    pet_profile = {
        "schema_version": "2.1",
        "multi_pet": payload.get("multi_pet") or {"count": len(profile_pets), "mode": "single", "shift_minutes": 60},
        "pets": profile_pets,
    }
    (internal_assets / "pet_profile.json").write_text(
        json.dumps(pet_profile, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    ico_path, small_bmp, side_bmp = _make_custom_installer_art(lead_sprites_dir, art_dir)
    shutil.copy2(ico_path, stage_app / "pet.ico")

    iss_text = f"""#define MyAppName "{app_display}"
#define MyAppVersion "1.1.0"
#define MyAppExeName "PopoDesktopPet.exe"

[Setup]
AppId={{{{{app_guid}}}}}
AppName={{#MyAppName}}
AppVersion={{#MyAppVersion}}
AppVerName={{#MyAppName}} {{#MyAppVersion}}
AppPublisher=猫咪桌宠工坊
DefaultDirName={{localappdata}}\\{safe_dir_slug}
DefaultGroupName={{#MyAppName}}
DisableWelcomePage=no
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
PrivilegesRequired=lowest
OutputDir={out_dir}
OutputBaseFilename={base_filename}
SetupIconFile={ico_path}
UninstallDisplayIcon={{app}}\\pet.ico
UninstallDisplayName={{#MyAppName}}
WizardStyle=modern
WizardImageFile={side_bmp}
WizardSmallImageFile={small_bmp}
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=force
CloseApplicationsFilter=*.exe

[Languages]
Name: "default"; MessagesFile: "compiler:Default.isl"

[Messages]
SetupAppTitle=安装 {{#MyAppName}}
SetupWindowTitle=安装 {{#MyAppName}}
ButtonNext=下一步 >
ButtonInstall=一键安装
ButtonFinish=完成
ButtonCancel=取消
ButtonBack=< 上一步
WelcomeLabel1=欢迎领养 {app_display}！
WelcomeLabel2=你亲手定制的专属桌面宠物即将住进你的电脑：%n%n  • 完整 2D 可动全身模型，陪你实时敲键盘、动鼠标%n  • 内置 8 套专属换装衣橱，右键随时换衣服%n  • 已内置你设定的性格、多宠模式与自定义行为%n%n点击「下一步」即可一键安装。
WizardSelectTasks=选择快捷方式与启动项
SelectTasksDesc=按需勾选以下选项，点「一键安装」即可完成：
SelectTasksLabel2=将安装到当前用户目录，可随时在系统设置中干净卸载：
WizardInstalling=正在把 {lead_name} 和专属衣橱请到你的桌面...
InstallingLabel=请稍候，正在快速安装...
FinishedHeadingLabel={app_display} 安装完成！
FinishedLabelNoIcons=安装已完成，随时可启动。
FinishedLabel=安装已完成！点击桌面的「{{#MyAppName}}」图标即可唤醒。
ClickFinish=点击「完成」关闭向导。

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式（推荐）"; GroupDescription: "快捷方式："
Name: "autostart"; Description: "开机自动启动 {app_display}"; GroupDescription: "开机启动："; Flags: unchecked

[Files]
Source: "{stage_app}\\*"; DestDir: "{{app}}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{{autoprograms}}\\{{#MyAppName}}"; Filename: "{{app}}\\{{#MyAppExeName}}"; IconFilename: "{{app}}\\pet.ico"
Name: "{{autodesktop}}\\{{#MyAppName}}"; Filename: "{{app}}\\{{#MyAppExeName}}"; IconFilename: "{{app}}\\pet.ico"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\\Microsoft\\Windows\\CurrentVersion\\Run"; ValueType: string; ValueName: "{safe_dir_slug}"; ValueData: \"\"\"{{app}}\\{{#MyAppExeName}}\"\"\"; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{{app}}\\{{#MyAppExeName}}"; Description: "立即启动 {app_display}"; Flags: nowait postinstall skipifsilent
"""

    iss_path = job_dir / "custom_setup.iss"
    iss_path.write_text(iss_text, encoding="utf-8-sig")

    proc = subprocess.run(
        [str(iscc), "/Q", str(iss_path)],
        cwd=str(job_dir),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ISCC compile failed: {proc.stdout}\n{proc.stderr}")

    built_exe = out_dir / f"{base_filename}.exe"
    if not built_exe.exists():
        raise RuntimeError("Built installer exe not found after ISCC compile")

    export_copy = EXPORTS_DIR / built_exe.name
    shutil.copy2(built_exe, export_copy)
    shutil.rmtree(stage_app, ignore_errors=True)

    size_mb = round(built_exe.stat().st_size / (1024 * 1024), 1)
    dl_url = f"http://{HOST}:{PORT}/downloads/{job_id}/{quote(built_exe.name)}"
    return {
        "ok": True,
        "jobId": job_id,
        "filename": built_exe.name,
        "sizeMB": size_mb,
        "outfitCount": len(OUTFIT_CATALOG),
        "downloadUrl": dl_url,
        "localPath": str(export_copy),
    }


class PetBuilderHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        print(f"[PetWorkshopServer] {self.address_string()} - {fmt % args}", flush=True)

    def _send_cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _send_json(self, code: int, obj: dict) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self._send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_cors_headers()
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)

        if path == "/api/health":
            self._send_json(
                200,
                {
                    "ok": True,
                    "hasRuntime": (TEMPLATE_APP_DIR / "PopoDesktopPet.exe").exists(),
                    "hasIscc": find_iscc() is not None,
                    "outfits": OUTFIT_CATALOG,
                },
            )
            return

        if path.startswith("/pet-assets/"):
            parts = path[len("/pet-assets/") :].split("/")
            target: Path | None = None
            if len(parts) == 3:
                pet_id, outfit_id, fname = parts
                target = (PETS_DIR / pet_id / "outfits" / outfit_id / fname).resolve()
            elif len(parts) == 2:
                pet_id, fname = parts
                cand1 = (PETS_DIR / pet_id / "outfits" / "none" / fname).resolve()
                cand2 = (PETS_DIR / pet_id / "sprites" / fname).resolve()
                target = cand1 if cand1.is_file() else cand2

            if target is not None and str(target).startswith(str(PETS_DIR.resolve())) and target.is_file():
                data = target.read_bytes()
                ctype = mimetypes.guess_type(target.name)[0] or "image/png"
                self.send_response(200)
                self._send_cors_headers()
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            self._send_json(404, {"ok": False, "error": "Asset not found"})
            return

        if path.startswith("/downloads/"):
            parts = path[len("/downloads/") :].split("/")
            if len(parts) == 2:
                job_id, fname = parts
                target = (BUILDS_DIR / job_id / "out" / fname).resolve()
                if str(target).startswith(str(BUILDS_DIR.resolve())) and target.is_file():
                    size = target.stat().st_size
                    self.send_response(200)
                    self._send_cors_headers()
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header(
                        "Content-Disposition",
                        f"attachment; filename*=UTF-8''{quote(target.name)}",
                    )
                    self.send_header("Content-Length", str(size))
                    self.end_headers()
                    with target.open("rb") as f:
                        shutil.copyfileobj(f, self.wfile, length=256 * 1024)
                    return
            self._send_json(404, {"ok": False, "error": "Installer not found"})
            return

        self._send_json(404, {"ok": False, "error": "Unknown route"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length > 0 else b""

        try:
            if parsed.path == "/api/upload-pet":
                ctype = self.headers.get("Content-Type", "")
                fields, files = _parse_multipart(ctype, body)
                if "file" not in files:
                    self._send_json(400, {"ok": False, "error": "Missing file field"})
                    return
                orig_name, file_bytes = files["file"]
                style_id = fields.get("styleId", "sticker")
                species = fields.get("species", "auto")
                outfit_id = fields.get("outfitId", "none")
                req_pet_id = fields.get("petId", "").strip()
                reset_photos = fields.get("reset", "0") == "1"

                if req_pet_id and req_pet_id != "sample_popo" and re.match(r"^p_[a-f0-9]+$", req_pet_id):
                    pet_id = req_pet_id
                else:
                    pet_id = "p_" + uuid.uuid4().hex[:10]

                photos_dir = PETS_DIR / pet_id / "photos"
                if reset_photos:
                    shutil.rmtree(photos_dir, ignore_errors=True)
                photos_dir.mkdir(parents=True, exist_ok=True)

                existing = sorted(p for p in photos_dir.iterdir() if p.is_file())
                # Keep at most 4 reference photos
                while len(existing) >= 4:
                    existing.pop(0).unlink(missing_ok=True)

                ext = Path(orig_name).suffix or ".jpg"
                photo_path = photos_dir / f"photo_{int(time.time() * 1000)}_{uuid.uuid4().hex[:4]}{ext}"
                photo_path.write_bytes(file_bytes)

                sprite_urls, analysis, ver = _ensure_pet_outfit(
                    pet_id,
                    outfit_id=outfit_id,
                    style_id=style_id,
                    species=species,
                    force_rebuild=True,
                )
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "petId": pet_id,
                        "outfitId": outfit_id if outfit_id in VALID_OUTFIT_IDS else "none",
                        "photoCount": len(_list_pet_photos(pet_id)),
                        "analysis": analysis,
                        "ver": ver,
                        "sprites": sprite_urls,
                    },
                )
                return

            if parsed.path == "/api/change-outfit":
                payload = json.loads(body.decode("utf-8"))
                pet_id = str(payload.get("petId") or "").strip() or "sample_popo"
                outfit_id = str(payload.get("outfitId") or "none").strip()
                style_id = payload.get("styleId")
                species = payload.get("species")
                sprite_urls, analysis, ver = _ensure_pet_outfit(
                    pet_id,
                    outfit_id=outfit_id,
                    style_id=style_id,
                    species=species,
                    force_rebuild=False,
                )
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "petId": pet_id,
                        "outfitId": outfit_id if outfit_id in VALID_OUTFIT_IDS else "none",
                        "analysis": analysis,
                        "ver": ver,
                        "sprites": sprite_urls,
                    },
                )
                return

            if parsed.path == "/api/restyle-pet":
                payload = json.loads(body.decode("utf-8"))
                pet_id = str(payload.get("petId") or "").strip()
                if not pet_id or pet_id == "sample_popo":
                    outfit_id = str(payload.get("outfitId") or "none")
                    sprite_urls, analysis, ver = _ensure_pet_outfit("sample_popo", outfit_id=outfit_id)
                    self._send_json(200, {"ok": True, "petId": "sample_popo", "outfitId": outfit_id, "analysis": analysis, "ver": ver, "sprites": sprite_urls})
                    return

                remove_idx = payload.get("removeIndex")
                if remove_idx is not None:
                    photos = _list_pet_photos(pet_id)
                    ri = int(remove_idx)
                    if 0 <= ri < len(photos) and len(photos) > 1:
                        photos[ri].unlink(missing_ok=True)

                style_id = str(payload.get("styleId") or "sticker")
                species = str(payload.get("species") or "auto")
                outfit_id = str(payload.get("outfitId") or "none")
                sprite_urls, analysis, ver = _ensure_pet_outfit(
                    pet_id,
                    outfit_id=outfit_id,
                    style_id=style_id,
                    species=species,
                    force_rebuild=True,
                )
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "petId": pet_id,
                        "outfitId": outfit_id if outfit_id in VALID_OUTFIT_IDS else "none",
                        "photoCount": len(_list_pet_photos(pet_id)),
                        "analysis": analysis,
                        "ver": ver,
                        "sprites": sprite_urls,
                    },
                )
                return

            if parsed.path == "/api/build-exe":
                payload = json.loads(body.decode("utf-8"))
                result = compile_custom_exe(payload)
                self._send_json(200, result)
                return

            self._send_json(404, {"ok": False, "error": "Unknown POST route"})
        except Exception as exc:
            self._send_json(500, {"ok": False, "error": str(exc)})


def main() -> None:
    PETS_DIR.mkdir(parents=True, exist_ok=True)
    BUILDS_DIR.mkdir(parents=True, exist_ok=True)
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((HOST, PORT), PetBuilderHandler)
    print(f"[PetWorkshopServer] Listening on http://{HOST}:{PORT}", flush=True)
    print(f"[PetWorkshopServer] Runtime template ready: {(TEMPLATE_APP_DIR / 'PopoDesktopPet.exe').exists()}", flush=True)
    print(f"[PetWorkshopServer] ISCC compiler: {find_iscc()}", flush=True)
    print(f"[PetWorkshopServer] Wardrobe outfits ready: {len(OUTFIT_CATALOG)}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
