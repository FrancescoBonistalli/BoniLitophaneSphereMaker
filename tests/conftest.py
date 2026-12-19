"""Shared fixtures."""

from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from litho_sphere.caps import models as cap_models


@dataclass
class RingConfig:
    """Parameters of a made-up second cap model (tests only)."""

    ring_height: float = 3.0

    def __post_init__(self) -> None:
        if self.ring_height <= 0:
            raise ValueError("ring_height must be > 0")


@pytest.fixture
def ring_model(tmp_path, monkeypatch) -> cap_models.CapModel:
    """A second cap model, without a lid, registered for the test: checks
    that CLI, Generate, preview, presets and GUI follow the chosen model."""
    toml = tmp_path / "ring_defaults.toml"
    toml.write_text("[ring]\nring_height = 3.0  # height of the ring\n", encoding="utf-8")

    def add_cap(ball, cfg):
        return SimpleNamespace(ball=ball, warnings=[], interference_mm3={},
                               summary=[f"ring {cfg.ring_height:g} mm"])

    m = cap_models.CapModel(
        key="ring", title="Anello (prova)", hint="Modello finto dei test.", about="test ring",
        config=RingConfig, defaults_file=toml,
        labels={"ring_height": ("Altezza anello", "Solo per i test.")},
        section_titles={"ring": "Anello"}, add_cap=add_cap,
        preview=lambda cfg, r, r_in: cap_models.CapPreview(
            cut_z=r - cfg.ring_height, base_z=r - cfg.ring_height - 1, top_extra=0.0,
            draw=lambda *a: None))
    cap_models._check(m)
    monkeypatch.setitem(cap_models.CAP_MODELS, m.key, m)
    return m
