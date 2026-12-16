from datetime import datetime
from typing import Any, List, Optional

from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.database import Database

from vision_studio.domain.entities.detection import Detection
from vision_studio.domain.entities.domain_config import (
    DomainConfig,
    FilterStep,
    MeasurementGeometry,
    MeasurementRule,
)
from vision_studio.domain.entities.inspection_session import InspectionSession
from vision_studio.domain.entities.measurement import Measurement
from vision_studio.domain.entities.project import Project
from vision_studio.domain.ports.repositories import (
    IDetectionRepository,
    IMeasurementRepository,
    IProjectRepository,
    ISessionRepository,
)
from vision_studio.domain.value_objects.tolerance import ToleranceBand


class MongoProjectRepository(IProjectRepository):

    def __init__(self, db=None, connection_string: Optional[str] = None, db_name: str = "vision_studio"):
        self.db: Database[dict[str, Any]] = db if db is not None else MongoClient(
            connection_string or "mongodb://localhost:27017", serverSelectionTimeoutMS=1500
        )[db_name]
        self.collection: Collection[dict[str, Any]] = self.db["projects"]

    def save(self, project: Project) -> None:
        config = project.domain_config
        self.collection.update_one({"id": project.id}, {"$set": {
            "id": project.id,
            "name": project.name,
            "description": project.description,
            "status": project.status,
            "created_at": project.created_at.isoformat(),
            "domain_config": {
                "domain_name": config.domain_name,
                "model_type": config.model_type,
                "model_weights_path": config.model_weights_path,
                "camera_protocol": config.camera_protocol,
                "camera_connection": config.camera_connection,
                "tolerances": {key: {"nominal": band.nominal, "upper": band.upper, "lower": band.lower}
                               for key, band in config.tolerance_thresholds.items()},
                "preprocessing_pipeline": [{"filter_name": step.filter_name, "params": step.params}
                                           for step in config.preprocessing_pipeline],
                "measurement_rules": [
                    {"name": rule.name, "source_class": rule.source_class, "target_class": rule.target_class,
                     "geometry": rule.geometry.name}
                    for rule in config.measurement_rules
                ],
            },
        }}, upsert=True)

    @staticmethod
    def _project(doc) -> Project:
        config = doc.get("domain_config", {})
        return Project(
            id=doc["id"], name=doc["name"], description=doc.get("description", ""),
            status=doc.get("status", "Paused"),
            inference_settings=doc.get("mlops_settings", {}),
            created_at=datetime.fromisoformat(doc["created_at"]) if doc.get("created_at") else datetime.utcnow(),
            domain_config=DomainConfig(
                domain_name=config.get("domain_name", "custom"), model_type=config.get("model_type", "yolo"),
                model_weights_path=config.get("model_weights_path", ""),
                camera_protocol=config.get("camera_protocol", "uvc"), camera_connection=config.get("camera_connection", "0"),
                tolerance_thresholds={key: ToleranceBand(**band) for key, band in config.get("tolerances", {}).items()},
                preprocessing_pipeline=[FilterStep(**step) for step in config.get("preprocessing_pipeline", [])],
                measurement_rules=[
                    MeasurementRule(name=rule["name"], source_class=rule["source_class"], target_class=rule.get("target_class"),
                                    geometry=MeasurementGeometry[rule["geometry"]])
                    for rule in config.get("measurement_rules", [])
                ],
            ),
        )

    def get_by_id(self, project_id: str) -> Optional[Project]:
        doc = self.collection.find_one({"id": project_id})
        return self._project(doc) if doc else None

    def list_all(self) -> List[Project]:
        return [self._project(doc) for doc in self.collection.find()]

    def delete(self, project_id: str) -> None:
        self.collection.delete_one({"id": project_id})
        for name in ("inference_observations", "inference_experiments", "sessions"):
            self.db[name].delete_many({"project_id": project_id})


class MongoDetectionRepository(IDetectionRepository):
    def __init__(self, db=None, connection_string: Optional[str] = None, db_name: str = "vision_studio"):
        if db is not None:
            self.db = db
            self.client = getattr(db, "client", None)
        else:
            conn = connection_string or "mongodb://localhost:27017"
            self.client = MongoClient(conn, serverSelectionTimeoutMS=1500)
            self.db = self.client[db_name]
        self.collection = self.db["detections"]

    def save(self, detection: Detection) -> None:
        pass

    def save_batch(self, detections: List[Detection]) -> None:
        if not detections:
            return
        # doc_list = [serialize(d) for d in detections]
        # self.collection.insert_many(doc_list)
        pass

    def get_by_session(self, session_id: str) -> List[Detection]:
        return []


class MongoSessionRepository(ISessionRepository):
    def __init__(self, db=None, connection_string: Optional[str] = None, db_name: str = "vision_studio"):
        if db is not None:
            self.db = db
            self.client = getattr(db, "client", None)
        else:
            conn = connection_string or "mongodb://localhost:27017"
            self.client = MongoClient(conn, serverSelectionTimeoutMS=1500)
            self.db = self.client[db_name]
        self.collection = self.db["sessions"]

    def create(self, session: InspectionSession) -> None:
        pass

    def get_by_id(self, session_id: str) -> Optional[InspectionSession]:
        pass

    def update(self, session: InspectionSession) -> None:
        pass

    def list_by_project(self, project_id: str, limit: int = 50) -> List[InspectionSession]:
        return []

class MongoMeasurementRepository(IMeasurementRepository):
    def __init__(self, db=None, connection_string: Optional[str] = None, db_name: str = "vision_studio"):
        if db is not None:
            self.db = db
            self.client = getattr(db, "client", None)
        else:
            conn = connection_string or "mongodb://localhost:27017"
            self.client = MongoClient(conn, serverSelectionTimeoutMS=1500)
            self.db = self.client[db_name]
        self.collection = self.db["measurements"]

    def save(self, measurement: Measurement) -> None:
        pass

    def save_batch(self, measurements: List[Measurement]) -> None:
        pass

    def get_by_session(self, session_id: str) -> List[Measurement]:
        return []
