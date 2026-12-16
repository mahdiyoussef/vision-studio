from dataclasses import dataclass, field
from datetime import datetime
from typing import List

from .calibration_profile import CalibrationProfile
from .domain_config import DomainConfig


@dataclass
class Project:
    id: str
    name: str
    description: str
    domain_config: DomainConfig
    status: str = "Paused"
    calibration_profiles: List[CalibrationProfile] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
    inference_settings: dict[str, float | bool] = field(default_factory=dict)
