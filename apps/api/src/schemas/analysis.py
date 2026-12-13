"""Query analysis, DAG, and recommendation contracts."""

from typing import Literal

from pydantic import Field

from src.schemas.connections import StrictModel

OptimizationGoal = Literal["read_performance", "balanced", "minimal_storage"]
RunState = Literal[
    "queued",
    "parsing",
    "gnn_inference",
    "hypopg_validation",
    "completed",
    "failed",
]


class QueryAnalysisRequest(StrictModel):
    connection_id: str = Field(min_length=1)
    sql_query: str = Field(min_length=1, max_length=10000)
    optimization_goal: OptimizationGoal = "balanced"


class AnalyzeAccepted(StrictModel):
    run_id: str
    status: str
    message: str


class RunStatus(StrictModel):
    run_id: str
    status: RunState
    progress_percentage: int = Field(ge=0, le=100)
    current_step_log: str


class DAGNode(StrictModel):
    id: str
    operation_type: str
    relation_name: str | None = None
    estimated_cost: float
    estimated_rows: int
    actual_time_ms: float | None = None
    #: Patch 2: optional so the heuristic fallback can return ``None`` instead
    #: of inventing attention weights that no GATv2 forward pass produced.
    gnn_attention_score: float | None = None


class DAGEdge(StrictModel):
    id: str
    source: str
    target: str
    rows_transferred: int


ResultSource = Literal["live", "golden_path"]

MetricBasis = Literal[
    "measured",        # EXPLAIN ANALYZE on a real database
    "planner_estimate",  # plain EXPLAIN, cost units only
    "model_prediction",  # GNN forward pass
    "heuristic_estimate",  # closed-form formula, nothing executed
]


class FieldBasis(StrictModel):
    """Which numbers on a recommendation are measured vs estimated."""

    storage: MetricBasis = "heuristic_estimate"
    write_impact: MetricBasis = "heuristic_estimate"
    confidence: MetricBasis = "heuristic_estimate"
    # Fail closed: an unlabelled recommendation must not claim that a neural
    # net ran. services/ml.py sets this to "model_prediction" explicitly.
    predicted_speedup: MetricBasis = "heuristic_estimate"


class PlanProvenance(StrictModel):
    """How many candidate plans came from hypopg vs the offline builder."""

    hypopg: int = 0
    offline_builder: int = 0


class IndexRecommendation(StrictModel):
    id: str
    sql_statement: str
    target_table: str
    target_columns: list[str]
    predicted_speedup_factor: float
    validated_speedup_factor: float | None = None
    storage_overhead_bytes: int
    write_impact_percentage: float
    confidence_score: float
    explanation: str
    basis: FieldBasis = Field(default_factory=FieldBasis)
    revalidated_speedup_factor: float | None = None
    validated_ci95: tuple[float, float] | None = None
    measurement_stable: bool = True
    guc_fingerprint: str | None = None
    guc_divergence: bool = False


class AttentionHotspot(StrictModel):
    """One GATv2 attention record, used by the explainability panel."""

    node_index: int
    operator: str
    relation: str | None = None
    weight: float


class RejectedCandidate(StrictModel):
    """A symbolic candidate that was pruned before beam search."""

    description: str
    reason: str


EngineBackend = Literal["gnn", "heuristic"]


class AnalysisResult(StrictModel):
    run_id: str
    status: Literal["completed", "failed"]
    engine: EngineBackend = "heuristic"
    source: ResultSource = "live"
    source_note: str | None = None
    original_metrics: dict[str, float]
    optimized_metrics: dict[str, float]
    optimized_metrics_basis: MetricBasis = "measured"
    original_dag: list[DAGNode]
    optimized_dag: list[DAGNode]
    edges: list[DAGEdge]
    original_edges: list[DAGEdge] = []
    recommendations: list[IndexRecommendation]
    plan_provenance: PlanProvenance = Field(default_factory=PlanProvenance)
    plan_stable: bool = True
    #: B1: target planner fingerprint and whether it diverges from training.
    #: The pipeline has always computed these; the strict contract must accept
    #: them or a live run fails with extra_forbidden.
    guc_fingerprint: str | None = None
    guc_divergence: bool = False
    attention: list[AttentionHotspot] = []
    symbolic_trace: list[str] = []
    rejected_candidates: list[RejectedCandidate] = []
    speedup_factor: float = 1.0
    symbolic_candidate_count: int = 0


class ApplyIndexResponse(StrictModel):
    #: Name of the real index built in the disposable shadow database. It is
    #: dropped by /revert; the target database never receives this DDL.
    shadow_index_name: str
    status: str
    validated_execution_time_ms: float
    message: str


class RevertResponse(StrictModel):
    status: str
