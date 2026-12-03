"""
EduTechAI — Academic Client Service

Unified async client for searching academic papers across:
- OpenAlex API (broad multidisciplinary coverage)
- Semantic Scholar API (AI-enhanced with TLDR summaries)
- arXiv API (STEM preprints)

All searches run in parallel via asyncio.gather() and results
are deduplicated and ranked by relevance.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
import xml.etree.ElementTree as ET
from typing import Any

import httpx

from config import get_settings
from models.schemas import AcademicPaper
from services.http_client import get_shared_http_client

logger = logging.getLogger(__name__)


class AcademicClient:
    """
    Unified academic paper search client.
    Searches OpenAlex, Semantic Scholar, and arXiv in parallel.
    """

    def __init__(self):
        self.settings = get_settings()
        self._openalex_email = self.settings.openalex_email
        self._s2_api_key = self.settings.semantic_scholar_api_key
        self._s2_cooldown_until: float = 0.0

    async def search_all(
        self,
        query: str,
        max_results: int = 3,
    ) -> list[AcademicPaper]:
        """
        Search all academic sources in parallel and return ranked, deduplicated results.
        If the initial search produces no results, derive a fallback query and retry.
        """
        papers = await self._execute_search_all(query, max_results)
        
        if not papers:
            fallback_query = self._clean_query(query)
            if fallback_query.lower() != query.lower():
                logger.info(f"[Academic] No results for '{query}', retrying with fallback '{fallback_query}'")
                papers = await self._execute_search_all(fallback_query, max_results)
                
        return papers

    async def _execute_search_all(
        self,
        query: str,
        max_results: int = 3,
    ) -> list[AcademicPaper]:
        """
        Execute the parallel search across all providers.
        """
        # Run all searches in parallel (respecting Semantic Scholar 429 cooldown)
        s2_in_cooldown = self._s2_cooldown_until > time.monotonic()
        if s2_in_cooldown:
            logger.debug("[Academic] Skipping Semantic Scholar (429 cooldown active).")

            async def _skip_s2() -> list[AcademicPaper]:
                return []

            s2_coro = _skip_s2()
        else:
            s2_retries = 1 if self._s2_api_key else 0
            s2_coro = self._search_semantic_scholar(query, max_results, max_retries=s2_retries)

        results = await asyncio.gather(
            self._search_openalex(query, max_results),
            s2_coro,
            self._search_arxiv(query, max_results),
            return_exceptions=True,
        )

        all_papers: list[AcademicPaper] = []
        for i, result in enumerate(results):
            source = ["OpenAlex", "Semantic Scholar", "arXiv"][i]
            if isinstance(result, Exception):
                # Format a friendly error message, especially for 429 rate limits
                status_msg = str(result)
                if hasattr(result, 'response') and result.response is not None:
                    status_code = result.response.status_code
                    if status_code == 429:
                        status_msg = "429 Too Many Requests (Rate Limited)"
                        if i == 1:
                            self._s2_cooldown_until = time.monotonic() + 180.0
                    elif status_code == 406:
                        status_msg = "406 Not Acceptable"
                    else:
                        status_msg = f"HTTP {status_code}"
                
                logger.warning(f"[Academic] {source} returned 0 papers due to error: {status_msg}")
            elif isinstance(result, list):
                all_papers.extend(result)
                if result or not (i == 1 and s2_in_cooldown):
                    logger.info(f"[Academic] {source} returned {len(result)} papers successfully.")

        # Deduplicate by title similarity
        deduplicated = self._deduplicate(all_papers)

        # Relevance filtering and ranking by query keywords
        relevant_papers = self._filter_and_rank_by_relevance(deduplicated, query)

        return relevant_papers[:max_results]

    async def _search_openalex(self, query: str, max_results: int) -> list[AcademicPaper]:
        """Search OpenAlex API."""
        clean_query = query.strip()
        
        # If user passed a conversational question, strip trailing question mark/punctuation
        if clean_query.endswith("?") or clean_query.endswith("!"):
            clean_query = clean_query.rstrip("?!").strip()

        # OpenAlex requires 'search.exact' when wildcards (* or ?) are used
        has_wildcard = "*" in clean_query or "?" in clean_query
        search_key = "search.exact" if has_wildcard else "search"

        url = self.settings.openalex_api_url
        base_params: dict[str, Any] = {
            search_key: clean_query,
            "per_page": max_results,
            "sort": "relevance_score:desc",
            "select": "id,title,authorships,publication_year,cited_by_count,doi,open_access,abstract_inverted_index",
        }
        if self._openalex_email and self._openalex_email != "your_email@example.com":
            base_params["mailto"] = self._openalex_email
        else:
            base_params["mailto"] = "hello@edutechai.com"

        works: list[dict[str, Any]] = []
        client = get_shared_http_client()
        try:
            resp = await client.get(url, params=base_params, timeout=10.0)
            resp.raise_for_status()
            works = resp.json().get("results", [])
        except Exception as e:
            logger.warning(f"[Academic] OpenAlex query failed: {e}")
            works = []

        papers = []
        for work in works:
            # Reconstruct abstract from inverted index
            abstract = self._reconstruct_abstract(work.get("abstract_inverted_index"))

            # Get authors
            authors = [
                a.get("author", {}).get("display_name", "Unknown")
                for a in work.get("authorships", [])[:5]
            ]

            # Get PDF URL
            oa = work.get("open_access", {})
            pdf_url = oa.get("oa_url", "") or ""
            doi_val = work.get("doi", "") or ""
            paper_url = doi_val or work.get("id", "") or ""

            papers.append(AcademicPaper(
                title=work.get("title", "Untitled"),
                authors=authors,
                year=work.get("publication_year"),
                abstract=abstract,
                pdf_url=pdf_url,
                source="openalex",
                relevance_score=0.7,
                doi=doi_val,
                url=paper_url,
            ))

        return papers

    async def _search_semantic_scholar(
        self,
        query: str,
        max_results: int,
        max_retries: int | None = None,
    ) -> list[AcademicPaper]:
        """Search Semantic Scholar API."""
        url = self.settings.semantic_scholar_api_url
        params = {
            "query": query,
            "limit": max_results,
            "fields": "title,authors,year,abstract,tldr,openAccessPdf,citationCount,externalIds,url",
        }

        headers = {}
        if self._s2_api_key:
            headers["x-api-key"] = self._s2_api_key

        effective_retries = 2 if max_retries is None else max_retries
        data = {}
        client = get_shared_http_client()
        for attempt in range(effective_retries + 1):
            response = await client.get(url, params=params, headers=headers, timeout=10.0)
            if response.status_code == 429:
                if attempt < effective_retries:
                    retry_after = 1.0
                    if "Retry-After" in response.headers:
                        try:
                            retry_after = float(response.headers["Retry-After"])
                        except (ValueError, TypeError):
                            retry_after = 1.0
                    else:
                        retry_after = float(2 ** attempt)
                    logger.warning(
                        f"[Academic] Semantic Scholar 429 rate limit. Retrying in {retry_after}s (attempt {attempt + 1}/{effective_retries})"
                    )
                    await asyncio.sleep(min(retry_after, 5.0))
                    continue
                else:
                    response.raise_for_status()
            response.raise_for_status()
            data = response.json()
            break

        papers = []
        for paper in data.get("data", []):
            authors = [a.get("name", "Unknown") for a in paper.get("authors", [])[:5]]
            tldr = paper.get("tldr", {})
            tldr_text = tldr.get("text", "") if tldr else ""
            oa_pdf = paper.get("openAccessPdf", {})
            pdf_url = oa_pdf.get("url", "") if oa_pdf else ""

            ext_ids = paper.get("externalIds", {}) or {}
            doi = ext_ids.get("DOI", "") or ""
            paper_id = paper.get("paperId", "")
            paper_url = paper.get("url", "") or (f"https://www.semanticscholar.org/paper/{paper_id}" if paper_id else "")

            papers.append(AcademicPaper(
                title=paper.get("title", "Untitled"),
                authors=authors,
                year=paper.get("year"),
                abstract=paper.get("abstract", "") or "",
                tldr=tldr_text,
                pdf_url=pdf_url,
                source="semantic_scholar",
                relevance_score=0.8,
                doi=doi,
                url=paper_url,
            ))

        return papers

    async def _search_arxiv(self, query: str, max_results: int) -> list[AcademicPaper]:
        """Search arXiv API (Atom XML)."""
        url = self.settings.arxiv_api_url
        params = {
            "search_query": f"all:{query}",
            "start": 0,
            "max_results": max_results,
            "sortBy": "relevance",
            "sortOrder": "descending",
        }

        client = get_shared_http_client()
        response = await client.get(
            url,
            params=params,
            headers={"User-Agent": "EduTechAI/1.0"},
            timeout=10.0,
        )
        response.raise_for_status()

        # Parse Atom XML
        root = ET.fromstring(response.text)
        ns = {"atom": "http://www.w3.org/2005/Atom"}

        papers = []
        for entry in root.findall("atom:entry", ns):
            title = entry.findtext("atom:title", "", ns).strip().replace("\n", " ")
            abstract = entry.findtext("atom:summary", "", ns).strip().replace("\n", " ")

            authors = []
            for author in entry.findall("atom:author", ns):
                name = author.findtext("atom:name", "Unknown", ns)
                authors.append(name)

            # Get publication year from <published>
            published = entry.findtext("atom:published", "", ns)
            year = int(published[:4]) if published else None

            # Get PDF link
            pdf_url = ""
            for link in entry.findall("atom:link", ns):
                if link.get("title") == "pdf":
                    pdf_url = link.get("href", "")
                    break

            # Get arXiv ID / Abstract page
            arxiv_id = entry.findtext("atom:id", "", ns)

            papers.append(AcademicPaper(
                title=title,
                authors=authors[:5],
                year=year,
                abstract=abstract[:500],
                pdf_url=pdf_url,
                source="arxiv",
                relevance_score=0.6,
                doi="",
                url=arxiv_id,
            ))

        return papers

    @staticmethod
    def _filter_and_rank_by_relevance(papers: list[AcademicPaper], query: str) -> list[AcademicPaper]:
        """
        Score and rank papers by topic similarity, filtering out entirely unrelated papers.
        Ensures papers have genuine keyword relevance to the topic/step concept.
        """
        if not papers:
            return []

        clean_q = query.lower()
        stopwords = {
            "the", "and", "for", "with", "from", "that", "this", "about",
            "what", "how", "step", "visual", "milestone", "foundations",
            "educational", "introduction", "basics", "overview",
        }
        tokens = [t for t in re.findall(r'\b[a-zA-Z0-9_-]+\b', clean_q) if len(t) > 2 and t not in stopwords]

        if not tokens:
            papers.sort(key=lambda p: p.relevance_score, reverse=True)
            return papers

        scored_papers: list[tuple[float, AcademicPaper]] = []
        for paper in papers:
            t_lower = (paper.title or "").lower()
            a_lower = (paper.abstract or "").lower()
            tldr_lower = (paper.tldr or "").lower()
            text = f"{t_lower} {a_lower} {tldr_lower}"

            # Calculate match score
            score = paper.relevance_score
            matches = 0
            for token in tokens:
                if token in t_lower:
                    score += 0.5
                    matches += 1
                elif token in text:
                    score += 0.2
                    matches += 1

            # Only retain papers with at least 1 keyword match or if query is very short/technical
            if matches > 0 or len(tokens) <= 1:
                paper.relevance_score = min(score, 1.0)
                scored_papers.append((score, paper))

        # Sort descending by relevance score
        scored_papers.sort(key=lambda x: x[0], reverse=True)
        return [p for _, p in scored_papers]

    @staticmethod
    def _clean_query(query: str) -> str:
        """Derive a normalized fallback query by removing conversational and structural prefixes."""
        prefixes = [
            "i want to learn about",
            "teach me about",
            "can you explain",
            "explain to me",
            "i'd like to understand",
            "tell me about",
            "what is",
            "what are",
            "how to",
            "explain",
            "describe",
            "about",
        ]

        clean = query.strip()
        lower_clean = clean.lower()

        for prefix in prefixes:
            if lower_clean.startswith(prefix + " ") or lower_clean == prefix:
                clean = clean[len(prefix):].strip(" \t\n\r:,-?!")
                lower_clean = clean.lower()
                break

        # Remove step/milestone structural prefixes (e.g. "Step 1: Introduction" -> "Introduction")
        clean = re.sub(r'^(?:visual\s+)?(?:step|milestone)\s*\d+\s*[:.-]\s*', '', clean, flags=re.I).strip()
        clean = clean.strip("?!. ")
        return clean if clean else query

    @staticmethod
    def _reconstruct_abstract(inverted_index: dict | None) -> str:
        """Reconstruct abstract from OpenAlex inverted index format."""
        if not inverted_index:
            return ""
        # inverted_index: {"word": [position1, position2], ...}
        words: list[tuple[int, str]] = []
        for word, positions in inverted_index.items():
            for pos in positions:
                words.append((pos, word))
        words.sort(key=lambda x: x[0])
        return " ".join(w for _, w in words)

    @staticmethod
    def _deduplicate(papers: list[AcademicPaper]) -> list[AcademicPaper]:
        """Remove duplicate papers based on DOI or title similarity."""
        seen_dois: set[str] = set()
        seen_titles: set[str] = set()
        unique: list[AcademicPaper] = []

        for paper in papers:
            # Check DOI
            if paper.doi and paper.doi in seen_dois:
                continue
            # Check title (normalized)
            normalized_title = paper.title.lower().strip()
            if normalized_title in seen_titles:
                continue

            if paper.doi:
                seen_dois.add(paper.doi)
            seen_titles.add(normalized_title)
            unique.append(paper)

        return unique


_academic_client: AcademicClient | None = None


def get_academic_client() -> AcademicClient:
    """Return a shared AcademicClient instance (preserves S2 rate-limit cooldown state)."""
    global _academic_client
    if _academic_client is None:
        _academic_client = AcademicClient()
    return _academic_client
