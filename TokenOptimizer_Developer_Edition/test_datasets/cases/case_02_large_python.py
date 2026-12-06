import math
from typing import List, Dict, Optional

class DataPipelineProcessor:
    """Batch data transform processor with pipeline stages."""
    def __init__(self, batch_size: int = 100):
        assert batch_size > 0, "Batch size must be positive"
        self.batch_size = batch_size
        self._metrics = {}

    def validate_schema(self, records: List[Dict]) -> bool:
        """Validates expected schema on records."""
        if not records:
            return False
        for r in records:
            if 'id' not in r or 'value' not in r:
                return False
        return True

    def compute_aggregates(self, values: List[float]) -> Dict[str, float]:
        """Computes mean and variance."""
        if not values:
            return {'mean': 0.0, 'variance': 0.0}
        n = len(values)
        mean_val = sum(values) / n
        var_val = sum((x - mean_val) ** 2 for x in values) / max(1, n - 1)
        return {'mean': round(mean_val, 4), 'variance': round(var_val, 4)}

    def execute_stage(self, stage_name: str, payload: List[Dict]) -> Dict:
        assert stage_name in ('clean', 'aggregate', 'export')
        if not self.validate_schema(payload):
            raise ValueError("Schema validation failed")
        vals = [float(r['value']) for r in payload]
        res = self.compute_aggregates(vals)
        self._metrics[stage_name] = res
        return res
