"""
Unit tests for RAG engine, document parsing, and citation formatting.
"""
import pytest
from pathlib import Path
from core.rag import rag_engine
from core.models import DocumentChunk

def test_document_ingestion_and_chunk_count():
    assert len(rag_engine.in_memory_chunks) > 0, "No chunks were indexed"
    # Ensure all 4 categories are present
    categories = {c.category for c in rag_engine.in_memory_chunks}
    assert "attendance" in categories
    assert "examinations" in categories
    assert "fees" in categories
    assert "library" in categories

def test_chunk_citation_format():
    chunk = rag_engine.in_memory_chunks[0]
    citation = chunk.citation_str()
    assert citation.startswith("[")
    assert citation.endswith("]")
    assert "|" in citation
    assert chunk.doc_name in citation
    assert chunk.doc_ref in citation

def test_hybrid_retrieval_library():
    res = rag_engine.retrieve("How many books can undergraduate students borrow?", top_k=3)
    assert res.category_detected == "library"
    assert len(res.chunks) > 0
    # Ensure library document is in top chunks
    assert any("library_rules" in c.doc_name for c in res.chunks)

def test_hybrid_retrieval_conflicting_attendance():
    res = rag_engine.retrieve("What is the attendance condonation percentage and fee?", top_k=4)
    assert res.category_detected == "attendance"
    doc_names = [c.doc_name for c in res.chunks]
    # Both 2024 regulation and 2025 revision should be retrieved
    assert "attendance_rules_2024.md" in doc_names
    assert "attendance_circular_revision_2025.md" in doc_names
