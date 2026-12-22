import logging
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, ValidationError

from support_agent.models import ErrorCode, ToolError, ToolInput, ToolOutput
from support_agent.rag.index import index_exists, open_store
from support_agent.rag.settings import INDEX_DIR, MIN_SCORE, TOP_K

logger = logging.getLogger(__name__)


class SearchInput(ToolInput):
    query: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ] = Field(
        description=(
            "Short topic to look up in the store policies and product guides, "
            "for example: item damaged in delivery."
        )
    )


class DocumentChunk(ToolOutput):
    source: str
    text: str
    score: float


# لو مفيش حاجة قريبة من السؤال القايمة بترجع فاضية والعلامة بتبقى خطأ
# found
class SearchResult(ToolOutput):
    ok: Literal[True] = True
    found: bool
    message: str
    chunks: list[DocumentChunk]


# بتدور في ملفات المتجر وترجع أقرب القطع للسؤال مع اسم ملف كل قطعة
def search_store_documents(query: str, index_dir: Path = INDEX_DIR) -> SearchResult | ToolError:
    try:
        query = SearchInput(query=query).query
    except ValidationError:
        return ToolError(
            code=ErrorCode.INVALID_INPUT,
            message="query: must be text between 1 and 500 characters.",
        )

    if not index_exists(index_dir):
        return ToolError(
            code=ErrorCode.INDEX_NOT_BUILT,
            message="The document index has not been built. Hand over to staff.",
        )

    # أي عطل هنا سببه الفهرس أو الموديل مش السؤال
    # التفاصيل بتروح للسجل والموديل بياخد رسالة عامة
    try:
        matches = open_store(index_dir).similarity_search_with_score(query, k=TOP_K)
    except Exception:
        logger.exception("Document search failed")
        return ToolError(
            code=ErrorCode.DATABASE_ERROR,
            message="Document search is unavailable. Try again or hand over to staff.",
            retryable=True,
        )

    # قاعدة البيانات بترجع المسافة وإحنا عايزين التشابه فبنطرحها من واحد
    chunks = [
        DocumentChunk(
            source=document.metadata["source"],
            text=document.page_content,
            score=round(1 - distance, 3),
        )
        for document, distance in matches
        if 1 - distance >= MIN_SCORE
    ]
    if not chunks:
        return SearchResult(
            found=False, message="No store document covers this question.", chunks=[]
        )
    return SearchResult(found=True, message="Cite the source of every rule you use.", chunks=chunks)
