import re
from functools import lru_cache
from pathlib import Path

from chromadb.config import Settings
from fastembed import TextEmbedding
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from support_agent.rag.settings import (
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    EMBEDDING_MODEL,
    INDEX_DIR,
    KB_DIR,
)

MODEL_DIR = INDEX_DIR / "model"


# بتحول الكلام لأرقام والكلام اللي معناه قريب أرقامه بتبقى قريبة
# Embeddings
class LocalEmbeddings(Embeddings):
    def __init__(self, offline: bool):
        self.model = TextEmbedding(
            EMBEDDING_MODEL, cache_dir=str(MODEL_DIR), local_files_only=offline
        )

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self.model.passage_embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self.model.query_embed(text))).tolist()


# الموديل بيتحمل مرة واحدة ويفضل في الذاكرة عشان البحث يبقى سريع
# وقت البحث بيشتغل من الملفات اللي على الجهاز ومش محتاج إنترنت
@lru_cache
def get_embeddings(offline: bool) -> LocalEmbeddings:
    return LocalEmbeddings(offline)


# بتفتح قاعدة بيانات الأرقام
# التشابه بيتقاس بالزاوية بين الرقمين
# cosine
def open_store(index_dir: Path, offline: bool = True) -> Chroma:
    return Chroma(
        collection_name="store_documents",
        embedding_function=get_embeddings(offline),
        persist_directory=str(index_dir / "chroma"),
        collection_metadata={"hnsw:space": "cosine"},
        client_settings=Settings(anonymized_telemetry=False),
    )


def index_exists(index_dir: Path) -> bool:
    return (index_dir / "chroma" / "chroma.sqlite3").exists()


# بتشيل علامات التنسيق وتسيب الكلام نفسه
# النجمتين بتوع الخط العريض وسطر الشرط اللي تحت عنوان الجدول
def clean(text: str) -> str:
    text = text.replace("**", "")
    text = re.sub(r"^\|[\s|:-]+\|\n", "", text, flags=re.MULTILINE)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# بتقسم الملف عند العناوين
# كل قطعة بيتكتب فوقها اسم الملف واسم القسم عشان تبقى مفهومة لوحدها
def split_document(source: str, text: str) -> list[Document]:
    splitter = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    chunks = []
    title = ""
    for section in re.split(r"^(?=#{1,2} )", text, flags=re.MULTILINE):
        first_line, _, body = section.partition("\n")
        if first_line.startswith("# "):
            title = heading = first_line[2:].strip()
        elif first_line.startswith("## "):
            heading = f"{title} - {first_line[3:].strip()}"
        else:
            title = heading = source
            body = section
        for part in splitter.split_text(clean(body)):
            chunks.append(
                Document(
                    id=f"{source}#{len(chunks)}",
                    page_content=f"{heading}\n{part}",
                    metadata={"source": source},
                )
            )
    return chunks


def load_chunks(kb_dir: Path = KB_DIR) -> list[Document]:
    chunks = []
    for path in sorted(kb_dir.glob("*.md")):
        chunks.extend(split_document(path.name, path.read_text(encoding="utf-8")))
    return chunks


# بتمسح الفهرس القديم وتبنيه من الأول
# كده التشغيل أكتر من مرة ما بيكررش حاجة والملف اللي اتمسح ما بيفضلش موجود
def build_index(kb_dir: Path = KB_DIR, index_dir: Path = INDEX_DIR) -> int:
    chunks = load_chunks(kb_dir)
    if not chunks:
        raise ValueError(f"No markdown documents found in {kb_dir}")

    # الملف الصغير ده بيخلي الريبو يتجاهل فولدر الفهرس كله
    index_dir.mkdir(parents=True, exist_ok=True)
    (index_dir / ".gitignore").write_text("*\n", encoding="utf-8")

    store = open_store(index_dir, offline=False)
    store.reset_collection()
    store.add_documents(chunks)
    return len(chunks)
