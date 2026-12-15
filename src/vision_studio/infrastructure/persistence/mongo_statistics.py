from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from pymongo.database import Database

from vision_studio.application.dtos.inference_dto import (
    LOW_CONFIDENCE_THRESHOLD,
    InferenceResultDTO,
)


def valid_prediction(name: object, confidence: object) -> bool:
    return (
        isinstance(name, str) and 0 < len(name.strip()) <= 200
        and isinstance(confidence, (int, float)) and not isinstance(confidence, bool)
        and 0 <= confidence <= 1
    )


class MongoStatistics:
    """Stores one observation per successful inference, including frames with no detections."""

    def __init__(self, db: Database[dict[str, Any]]):
        self.projects = db["projects"]
        self.frames = db["inference_observations"]
        self.experiments = db["inference_experiments"]
        self.frames.create_index([("project_id", 1), ("recorded_at", -1)])
        self.frames.create_index([("project_id", 1), ("experiment_id", 1), ("recorded_at", -1)])
        self.experiments.create_index([("project_id", 1), ("created_at", -1)])

    def has_project(self, project_id: str) -> bool:
        return self.projects.find_one({"id": project_id}, {"_id": 1}) is not None

    def record(self, project_id: str, result: InferenceResultDTO, experiment_id: str | None, queued: bool) -> None:
        predictions = []
        for detection in result.detections:
            if not valid_prediction(detection.class_name, detection.confidence):
                raise ValueError("The model returned an invalid class or confidence.")
            predictions.append({"name": detection.class_name.strip(), "confidence": detection.confidence})
        self.frames.insert_one({
            "schema_version": 1,
            "project_id": project_id,
            "experiment_id": experiment_id,
            "recorded_at": result.timestamp,
            "predictions": predictions,
            "queued_for_review": queued,
        })

    def create_experiment(self, project_id: str, name: str) -> dict[str, Any]:
        experiment = {
            "_id": str(uuid4()),
            "project_id": project_id,
            "name": name,
            "created_at": datetime.now(timezone.utc),
        }
        self.experiments.insert_one(experiment)
        return self.serialize_experiment(experiment)

    def list_experiments(self, project_id: str) -> list[dict[str, Any]]:
        return [self.serialize_experiment(item) for item in self.experiments.find(
            {"project_id": project_id}
        ).sort([("created_at", -1), ("_id", -1)])]

    def get_experiment(self, project_id: str, experiment_id: str) -> dict[str, Any] | None:
        item = self.experiments.find_one({"_id": experiment_id, "project_id": project_id})
        return self.serialize_experiment(item) if item else None

    @staticmethod
    def serialize_experiment(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": item["_id"],
            "name": item["name"],
            "created_at": item["created_at"].replace(tzinfo=timezone.utc).isoformat(),
        }

    def summarize(self, project_id: str, days: int, experiment_id: str | None = None) -> dict[str, Any]:
        # Calendar days in UTC, including the current partial day.
        now = datetime.now(timezone.utc)
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        first = today - timedelta(days=days - 1)
        daily = {(first + timedelta(days=offset)).date().isoformat(): 0 for offset in range(days)}
        query: dict[str, Any] = {
            "project_id": project_id,
            "schema_version": 1,
            "recorded_at": {"$gte": first, "$lte": now},
        }
        if experiment_id is not None:
            query["experiment_id"] = experiment_id
        classes: Counter[str] = Counter()
        total = low_confidence = queued = 0
        confidence_sum = 0.0
        for record in self.frames.find(query, {"_id": 0, "recorded_at": 1, "predictions": 1, "queued_for_review": 1}):
            recorded_at = record.get("recorded_at")
            values = record.get("predictions")
            if not isinstance(recorded_at, datetime) or not isinstance(values, list):
                continue
            if any(not isinstance(value, dict) or not valid_prediction(value.get("name"), value.get("confidence"))
                   for value in values):
                continue
            day = recorded_at.date().isoformat()
            if day not in daily:
                continue
            daily[day] += 1
            total += 1
            low_confidence += any(value["confidence"] < LOW_CONFIDENCE_THRESHOLD for value in values)
            queued += record.get("queued_for_review") is True
            for value in values:
                confidence_sum += value["confidence"]
                classes[value["name"].strip()] += 1
        detections = sum(classes.values())
        return {
            "project_id": project_id,
            "experiment_id": experiment_id,
            "days": days,
            "kpi": {
                "total_inferences": total,
                "avg_confidence": round(100 * confidence_sum / detections, 1) if detections else None,
                "low_confidence_count": low_confidence,
                "queued_for_review": queued,
            },
            "daily_inferences": [{"date": day, "count": count} for day, count in daily.items()] if total else [],
            "class_distribution": [
                {"name": name, "count": count, "percent": round(100 * count / detections, 1)}
                for name, count in sorted(classes.items(), key=lambda item: (-item[1], item[0]))
            ],
        }
