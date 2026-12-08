from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

import numpy as np


UCF_CRIME_CATEGORIES: List[str] = [
    "Normal",
    "Abuse",
    "Arrest",
    "Arson",
    "Assault",
    "Burglary",
    "Explosion",
    "Fighting",
    "RoadAccident",
    "Robbery",
    "Shooting",
    "Shoplifting",
    "Stealing",
    "Vandalism",
]


@dataclass
class EventClassificationResult:
    enabled: bool
    label: Optional[str]
    confidence: Optional[float]
    note: str


class OptionalEventClassifier:
    """Optional weakly-supervised event classifier (e.g., UCF-Crime).

    Strictly decoupled from unsupervised reconstruction-error scoring.
    Never fabricates semantic labels from reconstruction error alone.
    """

    def __init__(self, checkpoint_path: Optional[str] = None) -> None:
        self.checkpoint_path = checkpoint_path
        self.enabled = False

    def classify_clip(self, _frames: List[np.ndarray]) -> EventClassificationResult:
        return EventClassificationResult(
            enabled=False,
            label=None,
            confidence=None,
            note=(
                "Weakly-supervised event classifier is disabled; incident reflects "
                "unsupervised deviation from learned normal patterns only."
            ),
        )
