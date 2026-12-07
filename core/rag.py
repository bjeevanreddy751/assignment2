"""
RAG Engine: Document Parsing, Chunking, ChromaDB Vector Store & Hybrid Retrieval
"""
import re
from pathlib import Path
from typing import List, Dict, Any, Optional
import chromadb
from chromadb.config import Settings
from core.config import DOCS_DIR, CHROMA_PERSIST_DIR, COLLECTION_NAME
from core.models import DocumentChunk, RetrievalResult

class CampusRAGEngine:
    def __init__(self, persist_dir: Path = CHROMA_PERSIST_DIR, collection_name: str = COLLECTION_NAME):
        self.persist_dir = persist_dir
        self.collection_name = collection_name
        self.client = chromadb.PersistentClient(path=str(self.persist_dir))
        self.collection = self.client.get_or_create_collection(
            name=self.collection_name,
            metadata={"description": "Apex University Regulations & Circulars"}
        )
        self.in_memory_chunks: List[DocumentChunk] = []
        self._ensure_indexed()

    def parse_document(self, file_path: Path) -> List[DocumentChunk]:
        """Parse a markdown policy document into structured section chunks with metadata."""
        content = file_path.read_text(encoding="utf-8")
        filename = file_path.name

        # Extract header metadata
        title_match = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
        doc_title = title_match.group(1).strip() if title_match else filename

        ref_match = re.search(r"\*\*Document Reference\*\*:\s*([^\n\r]+)", content)
        doc_ref = ref_match.group(1).strip() if ref_match else "UNKNOWN-REF"

        cat_match = re.search(r"\*\*Category\*\*:\s*([^\n\r]+)", content)
        raw_cat = cat_match.group(1).lower() if cat_match else ""
        if "attendance" in raw_cat:
            category = "attendance"
        elif "exam" in raw_cat:
            category = "examinations"
        elif "fee" in raw_cat or "financial" in raw_cat:
            category = "fees"
        elif "library" in raw_cat:
            category = "library"
        else:
            category = "general"

        date_match = re.search(r"\*\*Effective Date\*\*:\s*([^\n\r]+)", content)
        effective_date = date_match.group(1).strip() if date_match else ""

        # Split by markdown H3 sections (### Section ...)
        sections = re.split(r"(?=###\s+Section)", content)
        chunks: List[DocumentChunk] = []

        for idx, sec in enumerate(sections):
            sec_clean = sec.strip()
            if not sec_clean:
                continue

            sec_title_match = re.search(r"###\s+(Section\s+[^\n\r]+)", sec_clean)
            if sec_title_match:
                section_name = sec_title_match.group(1).strip()
            elif idx == 0 and "###" not in sec_clean:
                section_name = "Preamble & Metadata"
            else:
                section_name = f"Clause {idx}"

            chunk = DocumentChunk(
                chunk_id=f"{filename}_{idx}",
                text=sec_clean,
                doc_name=filename,
                doc_title=doc_title,
                doc_ref=doc_ref,
                category=category,
                section=section_name,
                effective_date=effective_date
            )
            chunks.append(chunk)

        return chunks

    def _ensure_indexed(self, force_reindex: bool = False):
        """Index all documents in college_docs into ChromaDB and memory cache."""
        if not DOCS_DIR.exists():
            return

        all_files = list(DOCS_DIR.glob("*.md")) + list(DOCS_DIR.glob("*.txt"))
        all_chunks: List[DocumentChunk] = []

        for doc_file in all_files:
            chunks = self.parse_document(doc_file)
            all_chunks.extend(chunks)

        self.in_memory_chunks = all_chunks

        # Check existing count in ChromaDB
        existing_count = self.collection.count()
        if existing_count == len(all_chunks) and not force_reindex:
            return

        # Clear and repopulate collection
        if existing_count > 0:
            try:
                self.client.delete_collection(self.collection_name)
                self.collection = self.client.get_or_create_collection(
                    name=self.collection_name,
                    metadata={"description": "Apex University Regulations & Circulars"}
                )
            except Exception:
                pass

        ids = [c.chunk_id for c in all_chunks]
        documents = [c.text for c in all_chunks]
        metadatas = [
            {
                "doc_name": c.doc_name,
                "doc_title": c.doc_title,
                "doc_ref": c.doc_ref,
                "category": c.category,
                "section": c.section,
                "effective_date": c.effective_date
            }
            for c in all_chunks
        ]

        # Ingest in batch
        self.collection.add(
            ids=ids,
            documents=documents,
            metadatas=metadatas
        )

    def classify_intent(self, query: str) -> str:
        """Classify student query category (attendance, examinations, fees, library)."""
        q = query.lower()
        if any(w in q for w in [
            "library", "book", "borrow", "loan", "opac", "journal", "overdue",
            "renew", "reservation", "mutilat", "lost", "damage", "noc",
            "no objection", "openathens", "vpn", "e-resource", "digital", "thesis",
            "circulation desk", "scraping"
        ]):
            return "library"
        elif any(w in q for w in [
            "exam", "hall ticket", "supplementary", "re-evaluation", "reevaluation",
            "scrutiny", "malpractice", "arrear", "answer script", "answer booklet",
            "photocopy", "calculator", "smart watch", "rustication", "impersonation"
        ]):
            return "examinations"
        elif any(w in q for w in [
            "attendance", "present", "absent", "condonation", "shortage", "debar",
            "detention", "medical leave", "on-duty", "cmo", "75%", "65%", "70%"
        ]):
            return "attendance"
        elif any(w in q for w in [
            "fee", "tuition", "fine", "late", "payment", "installment", "refund",
            "surcharge", "caution deposit", "security deposit", "withdraw",
            "orientation", "waiver", "de-registration", "portal"
        ]):
            return "fees"
        return "general"

    def retrieve(self, query: str, top_k: int = 4, category_filter: Optional[str] = None) -> RetrievalResult:
        """
        Hybrid retrieval combining ChromaDB vector similarity and exact keyword/reference matching.
        Guarantees retrieval of relevant circulars even if keywords contain dates/circular numbers.
        """
        category = category_filter or self.classify_intent(query)
        q_lower = query.lower()
        stopwords = {
            "what", "when", "where", "which", "who", "whom", "whose", "why", "how",
            "are", "the", "for", "can", "will", "with", "from", "that", "this",
            "does", "have", "has", "had", "about", "into", "your", "you", "and",
            "per", "get", "there", "their", "they", "any", "much", "many", "take"
        }
        raw_terms = re.findall(r"[a-z0-9%-]+", q_lower)
        terms = [t for t in raw_terms if len(t) > 2 and t not in stopwords]

        # ChromaDB Query
        where_filter = {"category": category} if category != "general" else None
        
        try:
            results = self.collection.query(
                query_texts=[query],
                n_results=min(top_k * 2, max(len(self.in_memory_chunks), 1)),
                where=where_filter
            )
            chroma_ids = results["ids"][0] if results and "ids" in results and results["ids"] else []
        except Exception:
            chroma_ids = []

        # Keyword & Circular Matching Scoring
        scored_chunks = []
        for chunk in self.in_memory_chunks:
            score = 0.0
            if category != "general" and chunk.category == category:
                score += 5.0
            elif category == "general":
                score += 1.0

            # Chroma similarity rank bonus
            if chunk.chunk_id in chroma_ids:
                rank = chroma_ids.index(chunk.chunk_id)
                score += max(0.0, 10.0 - rank * 1.5)

            # Prefer substantive policy sections over document metadata headers
            if chunk.section == "Preamble & Metadata":
                score -= 4.0

            # Keyword & stem matching
            c_text_lower = chunk.text.lower()
            c_sec_lower = chunk.section.lower()
            c_ref_lower = chunk.doc_ref.lower()
            for term in terms:
                stem = term[:4] if len(term) >= 5 else term
                if term in c_text_lower:
                    score += 3.0
                elif len(stem) >= 4 and stem in c_text_lower:
                    score += 1.5
                if term in c_ref_lower:
                    score += 4.0
                if term in c_sec_lower or (len(stem) >= 4 and stem in c_sec_lower):
                    score += 4.5

            # Special circular bonus (e.g. 2025 circulars when asked about revisions or conflicts)
            if "2025" in q_lower and "2025" in c_ref_lower:
                score += 5.0
            if "condon" in q_lower and "condon" in c_sec_lower:
                score += 6.0
            if "late" in q_lower and ("waiver" in c_text_lower or "late" in c_sec_lower):
                score += 6.0

            scored_chunks.append((score, chunk))

        # Sort descending by score
        scored_chunks.sort(key=lambda x: x[0], reverse=True)
        top_chunks = [item[1] for item in scored_chunks[:top_k]]

        return RetrievalResult(
            query=query,
            chunks=top_chunks,
            category_detected=category
        )

# Global singleton
rag_engine = CampusRAGEngine()
