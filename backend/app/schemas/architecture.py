"""Knowledge graph returned by Architecture View.

Node ids and edge source/target fields match the shape React Flow uses,
so a later client can position the graph without another model call.
"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


NodeType = Literal[
    "topic",
    "concept",
    "system",
    "component",
    "technology",
    "method",
    "process",
]

MAX_NODES = 24
MAX_EDGES = 36
MAX_SOURCES = 4


class SourceReference(BaseModel):
    """A passage that supports one concept."""

    page_number: int = Field(ge=1, le=10000)
    chunk_id: str = Field(min_length=1, max_length=120)
    supporting_text: str = Field(min_length=1, max_length=280)

    @field_validator("supporting_text")
    @classmethod
    def supporting_text_is_not_blank(cls, value):
        return _required_text(value)


class ArchitectureNode(BaseModel):
    """One concept from the document."""

    id: str = Field(min_length=1, max_length=80)
    label: str = Field(min_length=1, max_length=80)
    type: NodeType
    description: str = Field(min_length=1, max_length=360)
    importance: float | None = Field(default=None, ge=0, le=1)
    sources: list[SourceReference] = Field(min_length=1, max_length=MAX_SOURCES)

    @field_validator("label", "description")
    @classmethod
    def node_text_is_not_blank(cls, value):
        return _required_text(value)


class ArchitectureEdge(BaseModel):
    """A documented relationship between two concepts."""

    id: str = Field(min_length=1, max_length=80)
    source: str = Field(min_length=1, max_length=80)
    target: str = Field(min_length=1, max_length=80)
    relationship: str = Field(min_length=1, max_length=40)
    evidence: str = Field(min_length=1, max_length=400)
    page_number: int = Field(ge=1, le=10000)
    chunk_id: str = Field(min_length=1, max_length=120)

    @field_validator("relationship", "evidence")
    @classmethod
    def edge_text_is_not_blank(cls, value):
        return _required_text(value)


class GenerationMetadata(BaseModel):
    """How this graph was produced. It is not part of the drawing."""

    provider: str
    status: Literal["ready", "insufficient_concepts"]
    batches: int = Field(ge=0)
    concept_calls: int = Field(ge=0)
    relationship_calls: int = Field(ge=0)
    merged_concepts: int = Field(ge=0)
    discarded_relationships: int = Field(ge=0)


class ArchitectureGraph(BaseModel):
    """Evidence-grounded concept graph for one document."""

    document_id: str
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=400)
    nodes: list[ArchitectureNode] = Field(default_factory=list, max_length=MAX_NODES)
    edges: list[ArchitectureEdge] = Field(default_factory=list, max_length=MAX_EDGES)
    metadata: GenerationMetadata

    @model_validator(mode="after")
    def graph_is_connected_to_itself(self):
        node_ids = [node.id for node in self.nodes]
        if len(node_ids) != len(set(node_ids)):
            raise ValueError("Every node id must be unique")
        known = set(node_ids)
        edge_ids = []
        for edge in self.edges:
            if edge.source not in known or edge.target not in known:
                raise ValueError("Every edge must reference existing nodes")
            if edge.source == edge.target:
                raise ValueError("An edge cannot reference itself")
            edge_ids.append(edge.id)
        if len(edge_ids) != len(set(edge_ids)):
            raise ValueError("Every edge id must be unique")
        return self


def _required_text(value):
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValueError("Text cannot be empty")
    return cleaned
