from support_agent.rag.index import build_index
from support_agent.rag.settings import INDEX_DIR

if __name__ == "__main__":
    count = build_index()
    print(f"Indexed {count} chunks in {INDEX_DIR}")
