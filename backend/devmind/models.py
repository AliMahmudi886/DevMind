from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Fingerprint = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
ShortText = Annotated[str, Field(min_length=1, max_length=512)]
Revision = Literal["baseline", "remediated"]
TriageState = Literal["open", "acknowledged", "dismissed"]

class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")

class ScanRequest(Contract):
    revision: Revision

class TriageRequest(Contract):
    state: TriageState
    reason: Annotated[str, Field(max_length=400)] | None = None

class Finding(Contract):
    fingerprint: Fingerprint
    rule: Literal["TS.FUNCTION_SIZE", "TS.IMPORT_CYCLE", "NPM.KNOWN_ADVISORY"]
    version: Literal[1]
    title: ShortText
    category: Literal["Maintainability", "Architecture", "Dependencies"]
    severity: Literal["critical", "high", "medium", "low", "info", "unknown"]
    confidence: Literal["high"]
    path: ShortText
    symbol: ShortText | None
    start: Annotated[int, Field(gt=0)] | None
    end: Annotated[int, Field(gt=0)] | None
    evidence: Annotated[list[ShortText], Field(min_length=1, max_length=16)]
    rationale: ShortText
    remediation: ShortText
    verification: ShortText

class Coverage(Contract):
    eligible: Annotated[int, Field(ge=0, le=5000)]
    parsed: Annotated[int, Field(ge=0, le=5000)]
    excluded: Annotated[int, Field(ge=0, le=5000)]
    excludedPaths: Annotated[list[ShortText], Field(max_length=100)]
    diagnosticsTotal: Annotated[int, Field(ge=0)]
    localStyleImports: Annotated[int, Field(ge=0)] | None = None
    localWorkspaces: Annotated[int, Field(ge=0)] | None = None
    workspaceLinks: Annotated[int, Field(ge=0)] | None = None

class Diagnostic(Contract):
    path: ShortText
    line: Annotated[int, Field(gt=0)] | None
    kind: ShortText
    detail: ShortText

class Edge(Contract):
    source: ShortText
    target: ShortText
    line: Annotated[int, Field(gt=0)]

class Graph(Contract):
    nodes: Annotated[list[ShortText], Field(max_length=5000)]
    edges: Annotated[list[Edge], Field(max_length=30000)]

class Report(Contract):
    snapshot: Annotated[str, Field(pattern=r"^(?:[a-f0-9]{40}|[a-f0-9]{64})$")]
    sourceDigest: Fingerprint | None = None
    analyzer: Literal["devmind-ast/1.0.0", "devmind-ast/1.1.0"]
    compiler: ShortText
    advisory: ShortText
    status: Literal["partial", "complete"]
    coverage: Coverage
    findings: Annotated[list[Finding], Field(max_length=5000)]
    diagnostics: Annotated[list[Diagnostic], Field(max_length=100)]
    graph: Graph
