"""Custom pet profile loader so every generated .exe carries the user's own pets, behaviors, and dialogues."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import BUNDLE_ROOT


@dataclass
class CustomBehaviorSpec:
    title: str
    trigger: str = "自定义触发"
    pose: str = "happy_pet"
    speech: str = ""


@dataclass
class PetSpec:
    slot: int
    name: str
    age: str
    sprites_dir: Path
    default_outfit: str = "none"
    custom_behaviors: list[CustomBehaviorSpec] = field(default_factory=list)
    dialogues: dict[str, str] = field(default_factory=dict)


@dataclass
class TeamProfile:
    app_title: str
    multi_mode: str  # "single" | "together" | "shift"
    shift_minutes: int
    pets: list[PetSpec]
    is_custom: bool = False


def load_team_profile(default_sprites_dir: Path) -> TeamProfile:
    """Load bundled custom assets/pet_profile.json if present, else fall back cleanly to Popo."""
    profile_path = BUNDLE_ROOT / "assets" / "pet_profile.json"
    if not profile_path.exists():
        return TeamProfile(
            app_title="Popo 桌面宠物",
            multi_mode="single",
            shift_minutes=60,
            pets=[PetSpec(slot=1, name="Popo", age="3岁", sprites_dir=default_sprites_dir)],
            is_custom=False,
        )

    raw: dict[str, Any] = json.loads(profile_path.read_text(encoding="utf-8-sig"))
    mp = raw.get("multi_pet", {})
    pets_raw = raw.get("pets", [])
    pets: list[PetSpec] = []

    for idx, p in enumerate(pets_raw):
        folder_name = p.get("sprites_folder", f"pet_{idx}")
        spr_dir = BUNDLE_ROOT / "assets" / "pets" / folder_name
        if not spr_dir.exists():
            spr_dir = default_sprites_dir

        cbs: list[CustomBehaviorSpec] = []
        for cb in p.get("custom_behaviors", []):
            cbs.append(
                CustomBehaviorSpec(
                    title=str(cb.get("title", "自定义行为")),
                    trigger=str(cb.get("trigger", "自定义触发")),
                    pose=str(cb.get("pose", "happy_pet")),
                    speech=str(cb.get("speech", "")),
                )
            )

        pets.append(
            PetSpec(
                slot=int(p.get("slot", idx + 1)),
                name=str(p.get("name") or f"毛孩子{idx + 1}号"),
                age=str(p.get("age") or "2岁"),
                sprites_dir=spr_dir,
                default_outfit=str(p.get("default_outfit") or p.get("outfit_id") or "none"),
                custom_behaviors=cbs,
                dialogues={str(k): str(v) for k, v in (p.get("dialogues") or {}).items()},
            )
        )

    if not pets:
        pets = [PetSpec(slot=1, name="Popo", age="3岁", sprites_dir=default_sprites_dir)]

    lead = pets[0].name
    app_title = f"{lead}等{len(pets)}只桌面宠物" if len(pets) > 1 else f"{lead} 桌面宠物"
    mode = str(mp.get("mode", "together" if len(pets) > 1 else "single"))
    if len(pets) <= 1:
        mode = "single"

    return TeamProfile(
        app_title=app_title,
        multi_mode=mode,
        shift_minutes=int(mp.get("shift_minutes", 60)),
        pets=pets,
        is_custom=True,
    )
