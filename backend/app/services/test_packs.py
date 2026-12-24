"""Test packs: the fixed set of scenarios one kind of bot is tested with.

A pack is one file, `scenarios/packs/<key>.yaml`, shipped in the image like the
scenario library. Each case is written once per language and expands into an
ordinary validated scenario, so the engine and the evaluator see nothing new.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.schemas.scenario_spec import ScenarioSpec
from app.services.errors import NotFoundError
from app.services.scenario_library import SCENARIO_DIR

PACK_DIR = SCENARIO_DIR / "packs"


@dataclass(frozen=True, slots=True)
class PackCase:
    key: str
    title: str
    question: str


@dataclass(frozen=True, slots=True)
class Pack:
    key: str
    version: int
    name: str
    description: str
    languages: tuple[str, ...]
    cases: tuple[PackCase, ...]
    specs: dict[tuple[str, str], ScenarioSpec]
    """Keyed by `(case key, language)`."""

    @property
    def is_booking(self) -> bool:
        return any("preferred_date" in spec.known_facts for spec in self.specs.values())

    @property
    def suite_name(self) -> str:
        """One suite per pack version, so an edited pack never rewrites a
        scenario that earlier results were scored against."""
        return f"{self.name} tests v{self.version}"


def _load(path: Path) -> Pack:
    raw: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    languages = tuple(raw["facts"])
    specs: dict[tuple[str, str], ScenarioSpec] = {}
    for case in raw["cases"]:
        for language in languages:
            caller = case["callers"][language]
            left_out = case.get("without", [])
            specs[case["key"], language] = ScenarioSpec.model_validate(
                {
                    "name": f"{raw['key']}_{case['key']}_{language.split('-')[0]}",
                    "description": case["title"],
                    "language": language,
                    "tags": [f"pack-{raw['key']}"],
                    "persona": {"identity": caller["identity"]},
                    "goal": {"objective": caller["objective"], "max_turns": raw["max_turns"]},
                    "known_facts": {
                        k: v for k, v in raw["facts"][language].items() if k not in left_out
                    },
                    "expected_outcomes": raw["expected_outcomes"],
                }
            )
    return Pack(
        key=raw["key"],
        version=raw["version"],
        name=raw["name"],
        description=raw["description"],
        languages=languages,
        cases=tuple(PackCase(c["key"], c["title"], c["question"]) for c in raw["cases"]),
        specs=specs,
    )


@lru_cache(maxsize=1)
def packs() -> dict[str, Pack]:
    """Every shipped pack by key. Read once: the files are part of the image."""
    return {p.key: p for p in (_load(f) for f in sorted(PACK_DIR.glob("*.yaml")))}


def get_pack(key: str) -> Pack:
    pack = packs().get(key)
    if pack is None:
        raise NotFoundError("TestPack", key)
    return pack


SPOKEN_LANGUAGE = "en-IN"
TYPED_NAME, SPOKEN_NAME = "Rahul Sharma", "David Thomas"


def spoken(pack: Pack) -> Pack:
    """The pack as our English voice can say it.

    That voice says "Rahul Sharma" as "ruffle sharmer", and mixed Hindi no
    better, so a bot that misheard either would be blamed for our accent. The
    suite has its own name, so typed scenarios are never reused.
    """

    def said(spec: ScenarioSpec) -> ScenarioSpec:
        text = spec.model_dump_json().replace(TYPED_NAME, SPOKEN_NAME)
        return ScenarioSpec.model_validate_json(text)

    cases = tuple(c for c in pack.cases if c.key != "mixed_language")
    return replace(
        pack,
        name=f"{pack.name} (spoken)",
        languages=(SPOKEN_LANGUAGE,),
        cases=cases,
        specs={(c.key, SPOKEN_LANGUAGE): said(pack.specs[c.key, SPOKEN_LANGUAGE]) for c in cases},
    )


__all__ = ["SPOKEN_LANGUAGE", "Pack", "PackCase", "get_pack", "packs", "spoken"]
