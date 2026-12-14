"""Ask a question about one ingested document."""

import logging

from fastapi import APIRouter

from app.api.dependencies import ContainerDep
from app.api.errors import APIError
from app.schemas.architecture import ArchitectureGraph
from app.schemas.question import (
    AnswerResponse,
    ExplainRequest,
    ExplainResponse,
    QuestionRequest,
    SourceCitation,
    SuggestionResponse,
)
from app.services.architecture_service import ArchitectureGenerationError
from app.services.llm_providers import GeminiLimitError


logger = logging.getLogger("gist.api")
router = APIRouter(prefix="/api/documents", tags=["questions"])


@router.post("/{document_id}/ask", response_model=AnswerResponse)
def ask_question(document_id: str, body: QuestionRequest, container: ContainerDep):
    """Answer from the requested document using the existing RAG service."""

    try:
        result = container.rag.answer_document(body.question, document_id)
    except ValueError as exc:
        message = str(exc)
        logger.info("Question rejected for %s: %s", document_id, message)
        if "not been ingested" in message:
            raise APIError(404, "Document not found.") from None
        if "not ready" in message:
            raise APIError(
                409,
                "Document ingestion has not completed successfully.",
            ) from None
        raise APIError(400, "The question could not be answered.") from None
    except GeminiLimitError:
        logger.info("Local Gemini limit rejected a question for %s", document_id)
        raise APIError(429, "The local Gemini request limit was reached.") from None
    except Exception:
        logger.exception("Answer generation failed for %s", document_id)
        raise APIError(500, "Answer generation failed.") from None

    return AnswerResponse(
        document_id=document_id,
        question=result["question"],
        answer=result["answer"],
        grounding_status=result["grounding_status"],
        sources=[
            SourceCitation(
                chunk_id=source["chunk_id"],
                document_id=source["document_id"],
                page_number=source.get("page_number"),
                source_type=source.get("source_type", "pdf_extraction"),
            )
            for source in result["sources"]
        ],
    )


@router.get("/{document_id}/suggestions", response_model=SuggestionResponse)
def suggest_questions(document_id: str, container: ContainerDep):
    """Suggest three questions from the document's indexed text."""

    try:
        result = container.rag.suggest_questions(document_id)
    except ValueError as exc:
        message = str(exc)
        logger.info("Suggestions rejected for %s: %s", document_id, message)
        if "not been ingested" in message:
            raise APIError(404, "Document not found.") from None
        if "not ready" in message or "no indexed chunks" in message:
            raise APIError(
                409,
                "Document ingestion has not completed successfully.",
            ) from None
        raise APIError(400, "Suggestions could not be prepared.") from None
    except GeminiLimitError:
        logger.info("Local Gemini limit rejected suggestions for %s", document_id)
        raise APIError(429, "The local Gemini request limit was reached.") from None
    except Exception:
        logger.exception("Suggestion generation failed for %s", document_id)
        raise APIError(500, "Suggestion generation failed.") from None

    return SuggestionResponse(document_id=document_id, questions=result["questions"])


@router.post("/{document_id}/architecture", response_model=ArchitectureGraph)
def architecture_graph(document_id: str, container: ContainerDep):
    """Build an evidence-grounded concept graph for one ready document."""

    try:
        return container.architecture.generate(document_id)
    except ValueError as exc:
        message = str(exc)
        logger.info("Architecture graph rejected for %s: %s", document_id, message)
        if "not been ingested" in message:
            raise APIError(404, "Document not found.") from None
        if "not ready" in message or "no indexed chunks" in message:
            raise APIError(
                409,
                "Document ingestion has not completed successfully.",
            ) from None
        raise APIError(400, "The architecture graph could not be prepared.") from None
    except GeminiLimitError:
        logger.info("Local Gemini limit rejected an architecture graph for %s", document_id)
        raise APIError(429, "The local Gemini request limit was reached.") from None
    except (ArchitectureGenerationError, Exception):
        logger.exception("Architecture generation failed for %s", document_id)
        raise APIError(500, "Architecture generation failed.") from None


@router.post("/{document_id}/explain", response_model=ExplainResponse)
def explain_passage(document_id: str, body: ExplainRequest, container: ContainerDep):
    """Explain a selected passage using the document's existing retrieval."""

    try:
        result = container.rag.explain_passage(
            document_id,
            body.selected_text,
            body.page_number,
            body.surrounding_context,
        )
    except ValueError as exc:
        message = str(exc)
        logger.info("Explanation rejected for %s: %s", document_id, message)
        if "not been ingested" in message:
            raise APIError(404, "Document not found.") from None
        if "not ready" in message or "no indexed chunks" in message:
            raise APIError(
                409,
                "Document ingestion has not completed successfully.",
            ) from None
        raise APIError(400, "The passage could not be explained.") from None
    except GeminiLimitError:
        logger.info("Local Gemini limit rejected an explanation for %s", document_id)
        raise APIError(429, "The local Gemini request limit was reached.") from None
    except Exception:
        logger.exception("Explanation generation failed for %s", document_id)
        raise APIError(500, "Explanation generation failed.") from None

    return ExplainResponse(
        document_id=document_id,
        selected_text=result["selected_text"],
        explanation=result["explanation"],
        page_number=result["page_number"],
        grounding_status=result["grounding_status"],
        sources=[
            SourceCitation(
                chunk_id=source["chunk_id"],
                document_id=source["document_id"],
                page_number=source.get("page_number"),
                source_type=source.get("source_type", "pdf_extraction"),
            )
            for source in result["sources"]
        ],
    )
