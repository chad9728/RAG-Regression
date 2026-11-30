"""RAG-Regression public Python API."""

__version__ = "0.1.0"

from .config import EvalConfig, GateConfig, load_config
from .evaluator import Evaluator
from .io import load_dataset, load_traces
from .schema import EvalSample, EvidenceContext, RAGTrace, SchemaError

__all__ = [
    "__version__", "EvalConfig", "GateConfig", "load_config", "Evaluator",
    "EvalSample", "EvidenceContext", "RAGTrace", "SchemaError", "load_dataset", "load_traces",
]
