import uuid
from typing import Dict, Any, Optional
import numpy as np


class DistillationService:
    """
    Teacher-Student Knowledge Distillation service for edge model compression.
    Computes temperature-softened KL divergence loss combined with hard ground-truth loss.
    """

    @staticmethod
    def softmax_with_temperature(logits: np.ndarray, temperature: float = 2.0) -> np.ndarray:
        if temperature <= 0:
            raise ValueError("Temperature must be strictly positive")
        scaled = logits / float(temperature)
        exp = np.exp(scaled - np.max(scaled, axis=-1, keepdims=True))
        return exp / np.sum(exp, axis=-1, keepdims=True)

    @staticmethod
    def compute_kd_loss(
        student_logits: np.ndarray,
        teacher_logits: np.ndarray,
        hard_target_index: int,
        temperature: float = 2.0,
        alpha: float = 0.5,
    ) -> Dict[str, float]:
        """
        Loss = (1 - alpha) * CrossEntropy(student, hard_target) + alpha * (T^2) * KL(teacher || student)
        """
        if not (0.0 <= alpha <= 1.0):
            raise ValueError("Alpha must be between 0.0 and 1.0")

        # Student standard cross-entropy loss against ground truth
        s_probs = DistillationService.softmax_with_temperature(student_logits, temperature=1.0)
        eps = 1e-9
        hard_loss = -np.log(max(eps, s_probs[hard_target_index]))

        # Softened teacher & student probabilities
        p_teacher = DistillationService.softmax_with_temperature(teacher_logits, temperature=temperature)
        p_student = DistillationService.softmax_with_temperature(student_logits, temperature=temperature)

        # KL divergence: sum(p_teacher * log(p_teacher / p_student))
        kl_div = np.sum(p_teacher * np.log((p_teacher + eps) / (p_student + eps)))
        kd_loss = (temperature ** 2) * kl_div

        total_loss = ((1.0 - alpha) * hard_loss) + (alpha * kd_loss)

        return {
            "total_loss": round(float(total_loss), 4),
            "hard_loss": round(float(hard_loss), 4),
            "kd_loss": round(float(kd_loss), 4),
            "temperature": temperature,
            "alpha": alpha,
        }

    @staticmethod
    def configure_distillation_run(
        project_id: str,
        teacher_model_id: str,
        student_variant: str = "yolov8n.pt",
        epochs: int = 50,
        temperature: float = 2.5,
        alpha: float = 0.6,
    ) -> Dict[str, Any]:
        """Creates a distillation experiment configuration ready for local training."""
        return {
            "distillation_id": str(uuid.uuid4()),
            "project_id": project_id,
            "teacher_model_id": teacher_model_id,
            "student_variant": student_variant,
            "epochs": epochs,
            "temperature": temperature,
            "alpha": alpha,
            "status": "configured",
            "loss_formula": "Loss = (1-α)*CE + α*(T²)*KL_div",
        }

