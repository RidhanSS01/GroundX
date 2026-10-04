import os
from dataclasses import dataclass


@dataclass
class Document:
    content: str
    metadata: dict


SUPPORTED_EXTENSIONS = {".md", ".txt", ".html"}


def load_documents(directory: str) -> list[Document]:
    documents = []
    for filename in sorted(os.listdir(directory)):
        ext = os.path.splitext(filename)[1].lower()
        if ext not in SUPPORTED_EXTENSIONS:
            continue
        filepath = os.path.join(directory, filename)
        with open(filepath, "r", encoding="utf-8") as f:
            content = f.read()
        documents.append(Document(
            content=content,
            metadata={"filename": filename, "filepath": filepath},
        ))
    return documents
