from typing import Dict, List, Tuple

import numpy as np

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.models.hmm_models import RestartResult, LabelSwitchingReport


logger = setup_logger(__name__)


class LabelSwitchingDetector:
    def detect(self, all_results: List[RestartResult], n_components: int) -> LabelSwitchingReport:
        converged = [r for r in all_results if r.converged and r.label_map is not None]
        n_converged = len(converged)

        if n_converged == 0:
            return LabelSwitchingReport(
                n_restarts=len(all_results),
                n_converged=0,
                label_consistency_score=0.0,
                detected_switches=(),
                best_restart_idx=0,
                all_log_likelihoods=tuple(r.log_likelihood for r in all_results),
            )

        reference = converged[0].label_map
        consistent_count = 0
        total_labels = 0
        detected_switches: List[Tuple[int, int, str]] = []

        for ri, result in enumerate(converged):
            for state_idx in range(n_components):
                if state_idx in reference and state_idx in result.label_map:
                    total_labels += 1
                    ref_label = reference[state_idx]
                    cur_label = result.label_map[state_idx]
                    if ref_label == cur_label:
                        consistent_count += 1
                    else:
                        direction = f"{ref_label}->{cur_label}"
                        detected_switches.append((ri, state_idx, direction))

        consistency_score = consistent_count / total_labels if total_labels > 0 else 0.0

        best_idx = 0
        best_ll = -np.inf
        for i, r in enumerate(all_results):
            if r.log_likelihood > best_ll:
                best_ll = r.log_likelihood
                best_idx = i

        return LabelSwitchingReport(
            n_restarts=len(all_results),
            n_converged=n_converged,
            label_consistency_score=consistency_score,
            detected_switches=tuple(detected_switches),
            best_restart_idx=best_idx,
            all_log_likelihoods=tuple(r.log_likelihood for r in all_results),
        )