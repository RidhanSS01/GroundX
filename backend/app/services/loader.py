import os
from dataclasses import dataclass


@dataclass
class Document:
    content: str
    metadata: dict


SUPPORTED_EXTENSIONS = {".md", ".txt", ".html"}


def load_documents(directory: str) -> list[Document]:
    documents = []
    for root, _dirs, files in os.walk(directory):
        for filename in sorted(files):
            ext = os.path.splitext(filename)[1].lower()
            if ext not in SUPPORTED_EXTENSIONS:
                continue
            filepath = os.path.join(root, filename)
            with open(filepath, "r", encoding="utf-8") as f:
                content = f.read()
            rel_path = os.path.relpath(filepath, directory)
            documents.append(Document(
                content=content,
                metadata={"filename": rel_path, "filepath": filepath},
            ))
    return documents
