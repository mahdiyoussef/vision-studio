import sys
import uuid
from datetime import datetime
from unittest.mock import MagicMock

import pytest

from vision_studio.domain.entities.detection import BoundingBox, Detection
from vision_studio.domain.entities.project import DomainConfig, Project
from vision_studio.domain.value_objects.class_label import ClassLabel
from vision_studio.domain.value_objects.tolerance import ToleranceBand

# Mock heavy/external dependencies before importing test modules.
sys.modules['cv2'] = MagicMock()
sys.modules['ultralytics'] = MagicMock()
sys.modules['azure'] = MagicMock()
sys.modules['azure.storage'] = MagicMock()
sys.modules['azure.storage.blob'] = MagicMock()
sys.modules['pandas'] = MagicMock()
sys.modules['torch'] = MagicMock()

@pytest.fixture
def dummy_domain_config():
    return DomainConfig(
        domain_name="test_domain",
        model_type="yolo",
        model_weights_path="path/to/weights",
        camera_protocol="uvc",
        camera_connection="0",
        tolerance_thresholds={
            "stator": ToleranceBand(nominal=10.0, upper=10.5, lower=9.5)
        }
    )

@pytest.fixture
def dummy_project(dummy_domain_config):
    return Project(
        id=str(uuid.uuid4()),
        name="Test Project",
        description="A project for testing",
        domain_config=dummy_domain_config
    )

@pytest.fixture
def dummy_detection():
    return Detection(
        id=str(uuid.uuid4()),
        session_id=str(uuid.uuid4()),
        class_label=ClassLabel(class_id=0, name="stator"),

        confidence=0.99,
        bounding_box=BoundingBox(0, 0, 50, 50),
        contour=None,
        timestamp=datetime.utcnow()
    )
