"""Request and response shapes for document questions."""

from pydantic import BaseModel, Field, field_validator


class QuestionRequest(BaseModel):
    """A question about one uploaded document."""

    question: str = Field(
        description="Question to answer from that document only.",
        min_length=1,
        max_length=2000,
    )

    @field_validator("question")
    @classmethod
    def question_is_not_blank(cls, value):
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question cannot be empty")
        return cleaned


class SourceCitation(BaseModel):
    """One retrieved chunk cited in the answer."""

    chunk_id: str = Field(description="Indexed chunk id, such as meridian_59.")
    document_id: str
    page_number: int | None = Field(description="PDF page number for this chunk.")
    source_type: str = Field(description="pdf_extraction or ocr_figure.")


class ExplainRequest(BaseModel):
    """A passage selected in one document."""

    selected_text: str = Field(
        description="The passage the reader selected.",
        min_length=1,
        max_length=4000,
    )
    page_number: int = Field(ge=1, le=10000)
    surrounding_context: str | None = Field(
        default=None,
        description="Nearby page text, when the viewer can supply it.",
        max_length=8000,
    )

    @field_validator("selected_text")
    @classmethod
    def selected_text_is_not_blank(cls, value):
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Selected text cannot be empty")
        return cleaned

    @field_validator("surrounding_context")
    @classmethod
    def surrounding_context_is_trimmed(cls, value):
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None


class ExplainResponse(BaseModel):
    """Plain-language explanation of one selected passage."""

    document_id: str
    selected_text: str
    explanation: str
    page_number: int
    grounding_status: str = Field(
        description="grounded, partially_grounded, or insufficient_context."
    )
    sources: list[SourceCitation]


class SuggestionResponse(BaseModel):
    """Starter questions for one ready document."""

    document_id: str
    questions: list[str]


class AnswerResponse(BaseModel):
    """Grounded answer for one document."""

    document_id: str
    question: str
    answer: str = Field(description="Answer text with citations appended by the server.")
    grounding_status: str = Field(
        description="grounded, partially_grounded, or insufficient_context."
    )
    sources: list[SourceCitation]
