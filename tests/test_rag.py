import pytest

from support_agent.models import ErrorCode, ToolError
from support_agent.rag import search_store_documents
from support_agent.rag.index import build_index, load_chunks, open_store, split_document
from support_agent.rag.settings import CHUNK_SIZE, KB_DIR, MIN_SCORE, TOP_K


# الفهرس بيتبني مرة واحدة لكل الاختبارات في فولدر مؤقت
@pytest.fixture(scope="module")
def index_dir(tmp_path_factory):
    folder = tmp_path_factory.mktemp("index")
    build_index(index_dir=folder)
    return folder


def test_every_document_is_chunked():
    chunks = load_chunks()
    assert {chunk.metadata["source"] for chunk in chunks} == {p.name for p in KB_DIR.glob("*.md")}
    assert len({chunk.id for chunk in chunks}) == len(chunks)
    assert all("**" not in chunk.page_content for chunk in chunks)


def test_warranty_table_stays_in_one_chunk():
    tables = [c.page_content for c in load_chunks() if "Laptops | 24 months" in c.page_content]
    assert len(tables) == 1
    assert tables[0].startswith("Warranty Policy - Length by product type")
    assert "Gift cards | No warranty" in tables[0]
    assert "---" not in tables[0]


def test_long_section_is_split_with_its_heading():
    body = " ".join(f"Sentence number {n}." for n in range(100))
    chunks = split_document("long.md", f"# Title\n\n## Part\n\n{body}\n")
    assert len(chunks) > 1
    for chunk in chunks:
        heading, text = chunk.page_content.split("\n", 1)
        assert heading == "Title - Part"
        assert len(text) <= CHUNK_SIZE


# التشغيل مرتين ما بيكررش والملف اللي اتمسح بيختفي من الفهرس
def test_rebuilding_does_not_duplicate_or_keep_deleted_documents(tmp_path):
    kb = tmp_path / "kb"
    kb.mkdir()
    (kb / "a.md").write_text("# A\n\nText about returns.\n")
    (kb / "b.md").write_text("# B\n\nText about delivery.\n")
    index = tmp_path / "index"

    assert build_index(kb, index) == 2
    assert build_index(kb, index) == 2
    assert len(open_store(index).get()["ids"]) == 2

    (kb / "b.md").unlink()
    build_index(kb, index)
    assert open_store(index).get()["ids"] == ["a.md#0"]


@pytest.mark.parametrize(
    ("question", "source"),
    [
        ("My headphones arrived broken, what can I choose?", "damaged-or-wrong-items.md"),
        ("How many days do I have to return a sealed laptop I no longer want?", "return-policy.md"),
        ("How long is the warranty on laptops?", "warranty-policy.md"),
        ("How long does delivery normally take?", "delivery-policy.md"),
        ("When will the refund reach my bank account?", "refund-policy.md"),
        ("My laptop shuts down by itself", "laptop-guide.md"),
        ("Can I pay in instalments?", "payment-methods.md"),
    ],
)
def test_question_finds_the_right_document(index_dir, question, source):
    result = search_store_documents(question, index_dir)
    assert result.ok and result.found
    assert source in [chunk.source for chunk in result.chunks]
    assert len(result.chunks) <= TOP_K
    assert all(chunk.text and chunk.score >= MIN_SCORE for chunk in result.chunks)


@pytest.mark.parametrize(
    "question",
    [
        "Do you give a discount to university students?",
        "What are your opening hours?",
        "How do I cook rice?",
    ],
)
def test_uncovered_question_returns_nothing(index_dir, question):
    result = search_store_documents(question, index_dir)
    assert result.ok is True
    assert result.found is False
    assert result.chunks == []


def test_missing_index_is_a_structured_error(tmp_path):
    result = search_store_documents("warranty", tmp_path)
    assert isinstance(result, ToolError)
    assert result.code == ErrorCode.INDEX_NOT_BUILT
    assert "not been built" in result.message
    assert list(tmp_path.iterdir()) == []


def test_broken_index_is_a_structured_error(tmp_path):
    (tmp_path / "chroma").mkdir()
    (tmp_path / "chroma" / "chroma.sqlite3").write_text("not a database")
    result = search_store_documents("warranty", tmp_path)
    assert isinstance(result, ToolError)
    assert result.retryable is True


@pytest.mark.parametrize("query", ["", "   ", "x" * 501, None])
def test_invalid_query_is_a_structured_error(index_dir, query):
    result = search_store_documents(query, index_dir)
    assert isinstance(result, ToolError)
    assert result.code == ErrorCode.INVALID_INPUT
