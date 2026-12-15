from typing import Any, Dict

from vision_studio.domain.ports.compute_port import ComputeDispatcherInterface


class LocalComputeAdapter(ComputeDispatcherInterface):
    """Web edge runtimes do not provide a local training worker."""

    def submit_training_job(self, dataset_config_path: str, model_config: Dict[str, Any], hyperparameters: Dict[str, Any]) -> str:
        raise NotImplementedError("Use the Vision Studio desktop training worker.")

    def get_job_status(self, job_id: str) -> Dict[str, Any]:
        return {}
