/** Shapes returned by the FastAPI document and question routes. */

export type DocumentSummary = {
  document_id: string;
  filename: string;
  ingestion_status: string;
  total_pages: number;
  total_chunks: number;
  created_at: string;
  last_ingestion_at: string;
  error?: string | null;
};

export type DocumentDetail = DocumentSummary & {
  total_embeddings: number;
  error: string | null;
};

export type DeleteDocumentResponse = {
  document_id: string;
  deleted: boolean;
};

export type SourceCitation = {
  chunk_id: string;
  document_id: string;
  page_number: number | null;
  source_type: string;
};

export type AnswerResponse = {
  document_id: string;
  question: string;
  answer: string;
  grounding_status: string;
  sources: SourceCitation[];
};

export type ExplainResponse = {
  document_id: string;
  selected_text: string;
  explanation: string;
  page_number: number;
  grounding_status: string;
  sources: SourceCitation[];
};

export type SuggestionResponse = {
  document_id: string;
  questions: string[];
};

export type ArchitectureNodeType =
  | "topic"
  | "concept"
  | "system"
  | "component"
  | "technology"
  | "method"
  | "process";

export type ArchitectureSource = {
  page_number: number;
  chunk_id: string;
  supporting_text: string;
};

export type ArchitectureConcept = {
  id: string;
  label: string;
  type: ArchitectureNodeType;
  description: string;
  importance: number | null;
  sources: ArchitectureSource[];
};

export type ArchitectureRelationship = {
  id: string;
  source: string;
  target: string;
  relationship: string;
  evidence: string;
  page_number: number;
  chunk_id: string;
};

export type ArchitectureGraph = {
  document_id: string;
  title: string;
  description: string;
  nodes: ArchitectureConcept[];
  edges: ArchitectureRelationship[];
  metadata: {
    provider: string;
    status: "ready" | "insufficient_concepts";
    batches: number;
    concept_calls: number;
    relationship_calls: number;
    merged_concepts: number;
    discarded_relationships: number;
  };
};

export type ReadingMode = "chat" | "explain" | "architectural";

export type ExplainSession = {
  requestId: number;
  documentId: string;
  selectedText: string;
  pageNumber: number;
  surroundingContext: string;
  status: "loading" | "ready" | "error";
  explanation: string;
  error: string | null;
  sources: SourceCitation[];
  groundingStatus: string | null;
};

export type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  text: string;
  groundingStatus?: string;
  sources?: SourceCitation[];
  pending?: boolean;
  error?: string;
};

export type SelectedSource = {
  documentId: string;
  chunkId: string;
  pageNumber: number | null;
  sourceType: string;
};

export type PanelName = "library" | "reader" | "chat";
