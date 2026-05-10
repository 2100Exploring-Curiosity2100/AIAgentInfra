import re
from typing import Dict, List

import structlog

from ..models import RAGChunk, RAGDocument

logger = structlog.get_logger(__name__)


class DocumentProcessor:
    """文档处理器，负责文档分块、文本清洗和元数据提取"""

    def chunk_document(
        self,
        document: RAGDocument,
        chunk_size: int = 512,
        overlap: int = 64,
    ) -> List[RAGChunk]:
        """将文档分块"""
        content = self.clean_text(document.content)
        chunks = []

        if len(content) <= chunk_size:
            chunks.append(
                RAGChunk(
                    document_id=document.id,
                    content=content,
                    metadata={**document.metadata, "chunk_index": 0},
                )
            )
        else:
            start = 0
            chunk_index = 0
            while start < len(content):
                end = start + chunk_size
                chunk_content = content[start:end]
                chunks.append(
                    RAGChunk(
                        document_id=document.id,
                        content=chunk_content,
                        metadata={
                            **document.metadata,
                            "chunk_index": chunk_index,
                            "start_char": start,
                            "end_char": min(end, len(content)),
                        },
                    )
                )
                start = end - overlap
                chunk_index += 1

        logger.debug(
            "文档分块完成",
            document_id=document.id,
            total_chunks=len(chunks),
            chunk_size=chunk_size,
            overlap=overlap,
        )
        return chunks

    def clean_text(self, text: str) -> str:
        """清洗文本，去除多余空白和特殊字符"""
        text = re.sub(r"\s+", " ", text)
        text = text.strip()
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
        return text

    def extract_metadata(self, document: RAGDocument) -> Dict:
        """提取文档元数据"""
        metadata = {
            "document_id": document.id,
            "content_length": len(document.content),
            "word_count": len(document.content.split()),
            "char_count": len(document.content),
        }
        metadata.update(document.metadata)
        return metadata
