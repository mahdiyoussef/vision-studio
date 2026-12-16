import asyncio
import logging

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, jsonify, request

from vision_studio.application.services.di_container import Container
from vision_studio.infrastructure.persistence.mongo_statistics import MongoStatistics
from vision_studio.presentation.api.auth import require_auth
from vision_studio.presentation.api.webrtc_server import get_webrtc_loop, process_offer

logger = logging.getLogger(__name__)
webrtc_bp = Blueprint("webrtc", __name__)

@webrtc_bp.route("/offer", methods=["POST"])
@require_auth
@inject
def offer(statistics: MongoStatistics = Provide[Container.statistics]):
    data = request.json
    if not data or "sdp" not in data or "type" not in data:
        return jsonify({"error": "Missing sdp or type in request JSON"}), 400

    project_id = data.get("project_id")
    session_id = data.get("session_id")

    if not isinstance(project_id, str) or not isinstance(session_id, str) or not project_id or not session_id:
        return jsonify({"error": "Missing project_id or session_id in request JSON"}), 400
    if not statistics.has_project(project_id):
        return jsonify({"error": "Project not found."}), 404

    loop = get_webrtc_loop()

    # Run the coroutine in the background WebRTC thread and wait for result
    future = asyncio.run_coroutine_threadsafe(
        process_offer(data["sdp"], data["type"], project_id, session_id),
        loop
    )

    try:
        result = future.result(timeout=10.0)
        return jsonify(result)
    except Exception as e:
        logger.error(f"Error processing WebRTC offer: {e}")
        return jsonify({"error": str(e)}), 500
