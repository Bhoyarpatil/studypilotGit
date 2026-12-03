"""
EduTechAI — YouTube Client Service

Handles YouTube Data API v3 search, transcript fetching via youtube-transcript-api,
and timestamp matching via ChromaDB embeddings.

Daily quota: 100 search.list calls/day (as of June 2026).
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

import httpx
from youtube_transcript_api import YouTubeTranscriptApi

from config import get_settings
from models.schemas import YouTubeClip

logger = logging.getLogger(__name__)


CURATED_FALLBACK_CATALOG: dict[str, dict[str, Any]] = {
    "computer_networks": {
        "category_id": "computer_networks",
        "name": "Computer Networks",
        "keywords": [
            "computer network",
            "computer networks",
            "networking",
            "osi model",
            "tcp/ip",
            "tcp",
            "udp",
            "packet switching",
            "dns",
            "routing",
            "router",
            "ip address",
            "lan",
            "wan",
            "network protocols",
        ],
        "videos": [
            {
                "video_id": "3QhU9jd03a0",
                "title": "Computer Networks: Crash Course Computer Science #28",
                "channel": "CrashCourse",
                "thumbnail_url": "https://img.youtube.com/vi/3QhU9jd03a0/mqdefault.jpg",
                "description": "An introduction to computer networks, covering local area networks (LANs), wide area networks (WANs), packet switching, routing, and network protocols.",
                "category": "Computer Networks",
            },
            {
                "video_id": "LANW3m7UgWs",
                "title": "OSI Model Explained | Real World Example",
                "channel": "CertBros",
                "thumbnail_url": "https://img.youtube.com/vi/LANW3m7UgWs/mqdefault.jpg",
                "description": "Clear visual explanation of the 7 layers of the OSI model and data transmission.",
                "category": "Computer Networks",
            },
            {
                "video_id": "uwoD5YsGACg",
                "title": "TCP vs UDP Comparison",
                "channel": "PowerCert Animated Videos",
                "thumbnail_url": "https://img.youtube.com/vi/uwoD5YsGACg/mqdefault.jpg",
                "description": "Animated comparison of TCP and UDP transport protocols, reliability, and packet headers.",
                "category": "Computer Networks",
            },
            {
                "video_id": "2ZUxoi7YNgs",
                "title": "How the DNS works",
                "channel": "CIRA",
                "thumbnail_url": "https://img.youtube.com/vi/2ZUxoi7YNgs/mqdefault.jpg",
                "description": "Animated video explaining how the Domain Name System resolves domain names into IP addresses.",
                "category": "Computer Networks",
            },
            {
                "video_id": "7_LPdttKXPc",
                "title": "How the Internet Works in 5 Minutes",
                "channel": "Aaron",
                "thumbnail_url": "https://img.youtube.com/vi/7_LPdttKXPc/mqdefault.jpg",
                "description": "An overview of how computers connect across the internet through routers, packets, and web servers.",
                "category": "Computer Networks",
            },
        ],
    },
    "python_programming": {
        "category_id": "python_programming",
        "name": "Python Programming",
        "keywords": [
            "python programming",
            "python tutorial",
            "python basics",
            "learn python",
            "python language",
            "python for beginners",
            "python",
        ],
        "videos": [
            {
                "video_id": "_uQrJ0TkZlc",
                "title": "Python Full Course for Beginners",
                "channel": "Programming with Mosh",
                "thumbnail_url": "https://img.youtube.com/vi/_uQrJ0TkZlc/mqdefault.jpg",
                "description": "Learn Python for beginners, covering syntax, variables, loops, data structures, and functions.",
                "category": "Python Programming",
            },
            {
                "video_id": "rfscVS0vtbw",
                "title": "Learn Python - Full Course for Beginners [Tutorial]",
                "channel": "freeCodeCamp.org",
                "thumbnail_url": "https://img.youtube.com/vi/rfscVS0vtbw/mqdefault.jpg",
                "description": "Comprehensive introduction to the core concepts of Python programming language.",
                "category": "Python Programming",
            },
            {
                "video_id": "kqtD5dpn9C8",
                "title": "Python for Beginners - Learn Coding with Python in 1 Hour",
                "channel": "Programming with Mosh",
                "thumbnail_url": "https://img.youtube.com/vi/kqtD5dpn9C8/mqdefault.jpg",
                "description": "Learn Python basics in 1 hour covering fundamental syntax, operators, and control structures.",
                "category": "Python Programming",
            },
        ],
    },
    "c_programming": {
        "category_id": "c_programming",
        "name": "C Programming and Pointers",
        "keywords": [
            "c programming",
            "pointers in c",
            "pointer",
            "pointers",
            "memory address",
            "memory addresses",
            "dereference",
            "dereferencing",
            "pointer arithmetic",
            "c pointers",
            "pointer syntax",
            "memory layout",
        ],
        "videos": [
            {
                "video_id": "2ybLD6_2gKM",
                "title": "Pointers in C / C++ [Full Course]",
                "channel": "freeCodeCamp.org",
                "thumbnail_url": "https://img.youtube.com/vi/2ybLD6_2gKM/mqdefault.jpg",
                "description": "Comprehensive tutorial on pointers in C and C++, covering memory addresses, pointer variables, dereferencing, and pointer arithmetic.",
                "category": "C Programming and Pointers",
            },
            {
                "video_id": "d3kd5KbBw14",
                "title": "Introduction to Pointers in C - Memory Addresses and Values",
                "channel": "Neso Academy",
                "thumbnail_url": "https://img.youtube.com/vi/d3kd5KbBw14/mqdefault.jpg",
                "description": "Visual introduction to pointers, memory addresses, value storage, and the address-of (&) operator in C.",
                "category": "C Programming and Pointers",
            },
            {
                "video_id": "rtkwAeo_W94",
                "title": "Pointer Syntax and Dereferencing in C",
                "channel": "Neso Academy",
                "thumbnail_url": "https://img.youtube.com/vi/rtkwAeo_W94/mqdefault.jpg",
                "description": "Detailed explanation of declaring pointer variables and dereferencing them using the asterisk (*) operator to access stored values.",
                "category": "C Programming and Pointers",
            },
            {
                "video_id": "Fna3h4S_P_k",
                "title": "Memory Addresses and Pointer Layout Explained",
                "channel": "Jacob Sorber",
                "thumbnail_url": "https://img.youtube.com/vi/Fna3h4S_P_k/mqdefault.jpg",
                "description": "Visual diagram of computer memory, addresses, pointer variables, and how values are stored in the stack.",
                "category": "C Programming and Pointers",
            },
            {
                "video_id": "8eE_2eE0b9M",
                "title": "Pointer Arithmetic and Array Navigation",
                "channel": "Neso Academy",
                "thumbnail_url": "https://img.youtube.com/vi/8eE_2eE0b9M/mqdefault.jpg",
                "description": "Explains how pointer arithmetic operates in C, moving across memory addresses by data type sizes.",
                "category": "C Programming and Pointers",
            },
        ],
    },
    "algebra_factorization": {
        "category_id": "algebra_factorization",
        "name": "Algebra and Polynomial Factorization",
        "keywords": [
            "factorization",
            "factor",
            "factoring",
            "quadratic",
            "quadratic polynomial",
            "quadratic polynomials",
            "quadratic equation",
            "quadratic equations",
            "quadratics",
            "vieta",
            "vieta's relations",
            "vieta's formulas",
            "polynomial",
            "polynomials",
            "algebra",
            "roots of polynomials",
            "factoring quadratics",
            "tich mi",
            "tich mi factorization",
            "ac method",
            "trinomial",
            "trinomials",
        ],
        "videos": [
            {
                "video_id": "YtN9_NY8Gt4",
                "title": "Factoring Quadratics - How To Factor Quadratic Equations",
                "channel": "The Organic Chemistry Tutor",
                "thumbnail_url": "https://img.youtube.com/vi/YtN9_NY8Gt4/mqdefault.jpg",
                "description": "This math video tutorial explains how to factor quadratic equations and expressions using the ac method, grouping, and sum-product relations.",
                "category": "Algebra and Polynomial Factorization",
            },
            {
                "video_id": "eF6zYNzlZ64",
                "title": "Factoring Trinomials Using the AC Method",
                "channel": "Brian McLogan",
                "thumbnail_url": "https://img.youtube.com/vi/eF6zYNzlZ64/mqdefault.jpg",
                "description": "Step-by-step tutorial on factoring quadratic polynomials using grouping and the AC factorization method.",
                "category": "Algebra and Polynomial Factorization",
            },
            {
                "video_id": "ZBalw68udWA",
                "title": "Vieta's Formulas Explained with Examples",
                "channel": "Michael Penn",
                "thumbnail_url": "https://img.youtube.com/vi/ZBalw68udWA/mqdefault.jpg",
                "description": "Comprehensive walkthrough of Vieta's formulas relating polynomial coefficients to sums and products of roots.",
                "category": "Algebra and Polynomial Factorization",
            },
            {
                "video_id": "qeByhTF8WEw",
                "title": "Factoring Quadratic Expressions | Algebra 1",
                "channel": "Khan Academy",
                "thumbnail_url": "https://img.youtube.com/vi/qeByhTF8WEw/mqdefault.jpg",
                "description": "Learn how to factor quadratic trinomials by finding two numbers that add to b and multiply to ac.",
                "category": "Algebra and Polynomial Factorization",
            },
            {
                "video_id": "IU3P0gZ_u5c",
                "title": "Polynomial Structure and Factoring Fundamentals",
                "channel": "Professor Dave Explains",
                "thumbnail_url": "https://img.youtube.com/vi/IU3P0gZ_u5c/mqdefault.jpg",
                "description": "Overview of polynomial structure, degrees, coefficients, roots, and factoring strategies.",
                "category": "Algebra and Polynomial Factorization",
            },
        ],
    },
    "mathematics_fundamentals": {
        "category_id": "mathematics_fundamentals",
        "name": "Mathematics Fundamentals and Number Theory",
        "keywords": [
            "prime",
            "primes",
            "prime number",
            "prime numbers",
            "divisibility",
            "divisible",
            "factors",
            "factor",
            "arithmetic",
            "counting",
            "integers",
            "fractions",
            "number theory",
            "math fundamentals",
            "multiplication",
        ],
        "videos": [
            {
                "video_id": "V08g_lkKj6Q",
                "title": "Prime Numbers & Divisibility - Numberphile",
                "channel": "Numberphile",
                "thumbnail_url": "https://img.youtube.com/vi/V08g_lkKj6Q/mqdefault.jpg",
                "description": "Visual exploration of prime numbers, divisibility tests, and the building blocks of arithmetic.",
                "category": "Mathematics Fundamentals",
            },
            {
                "video_id": "4bXGf8vHq1A",
                "title": "What are Prime Numbers? | Math Antics",
                "channel": "mathantics",
                "thumbnail_url": "https://img.youtube.com/vi/4bXGf8vHq1A/mqdefault.jpg",
                "description": "Clear and accessible introduction to prime and composite numbers with visual examples.",
                "category": "Mathematics Fundamentals",
            },
            {
                "video_id": "klcIklI5w20",
                "title": "Prime Factorization and Factor Trees",
                "channel": "Khan Academy",
                "thumbnail_url": "https://img.youtube.com/vi/klcIklI5w20/mqdefault.jpg",
                "description": "Step-by-step tutorial on factoring integers into primes using factor trees and divisibility.",
                "category": "Mathematics Fundamentals",
            },
            {
                "video_id": "0sm6FhP5m-o",
                "title": "Why 1 is not a prime number",
                "channel": "Numberphile",
                "thumbnail_url": "https://img.youtube.com/vi/0sm6FhP5m-o/mqdefault.jpg",
                "description": "Explanation of the Fundamental Theorem of Arithmetic and why 1 is excluded from primes.",
                "category": "Mathematics Fundamentals",
            },
        ],
    },
    "calculus_linear_algebra": {
        "category_id": "calculus_linear_algebra",
        "name": "Calculus and Linear Algebra",
        "keywords": [
            "calculus",
            "derivative",
            "derivatives",
            "integral",
            "integrals",
            "limits",
            "linear algebra",
            "matrix",
            "matrices",
            "vectors",
            "vector",
            "eigenvalues",
            "differential equations",
        ],
        "videos": [
            {
                "video_id": "WUvTyaaNkzM",
                "title": "The Essence of Calculus, Chapter 1",
                "channel": "3Blue1Brown",
                "thumbnail_url": "https://img.youtube.com/vi/WUvTyaaNkzM/mqdefault.jpg",
                "description": "The visual intuition behind derivatives, integrals, and the core ideas of calculus.",
                "category": "Calculus and Linear Algebra",
            },
            {
                "video_id": "fNk_zzaMoSs",
                "title": "Vectors, what even are they? | Essence of linear algebra",
                "channel": "3Blue1Brown",
                "thumbnail_url": "https://img.youtube.com/vi/fNk_zzaMoSs/mqdefault.jpg",
                "description": "Geometric introduction to vectors, linear transformations, and matrix operations.",
                "category": "Calculus and Linear Algebra",
            },
            {
                "video_id": "k7RM-ot2NWY",
                "title": "Introduction to Limits & Derivatives",
                "channel": "The Organic Chemistry Tutor",
                "thumbnail_url": "https://img.youtube.com/vi/k7RM-ot2NWY/mqdefault.jpg",
                "description": "Comprehensive tutorial explaining limits, rate of change, and basic differentiation rules.",
                "category": "Calculus and Linear Algebra",
            },
        ],
    },
    "data_structures_algorithms": {
        "category_id": "data_structures_algorithms",
        "name": "Data Structures and Algorithms",
        "keywords": [
            "data structure",
            "data structures",
            "algorithms",
            "algorithm",
            "linked list",
            "linked lists",
            "binary search",
            "sorting",
            "binary tree",
            "trees",
            "graph",
            "graphs",
            "big o",
            "big-o",
            "time complexity",
            "hash table",
            "stack",
            "queue",
        ],
        "videos": [
            {
                "video_id": "RBSGKlAvoiM",
                "title": "Data Structures and Algorithms for Beginners",
                "channel": "Programming with Mosh",
                "thumbnail_url": "https://img.youtube.com/vi/RBSGKlAvoiM/mqdefault.jpg",
                "description": "Introduction to arrays, linked lists, stacks, queues, and Big-O notation with visual explanations.",
                "category": "Data Structures and Algorithms",
            },
            {
                "video_id": "WwfhE3wQB44",
                "title": "Introduction to Linked Lists",
                "channel": "freeCodeCamp.org",
                "thumbnail_url": "https://img.youtube.com/vi/WwfhE3wQB44/mqdefault.jpg",
                "description": "Comprehensive visual tutorial on singly linked lists, nodes, head/tail pointers, and operations.",
                "category": "Data Structures and Algorithms",
            },
            {
                "video_id": "MFhxShGxHWc",
                "title": "Binary Search Algorithm in 5 Minutes",
                "channel": "CS Dojo",
                "thumbnail_url": "https://img.youtube.com/vi/MFhxShGxHWc/mqdefault.jpg",
                "description": "Visual walkthrough of binary search, low/mid/high pointer movement, and logarithmic complexity.",
                "category": "Data Structures and Algorithms",
            },
            {
                "video_id": "7h1s2SojIRw",
                "title": "Sorting Algorithms Visualized",
                "channel": "GeeksforGeeks",
                "thumbnail_url": "https://img.youtube.com/vi/7h1s2SojIRw/mqdefault.jpg",
                "description": "Side-by-side comparison and animated visualization of bubble sort, merge sort, and quicksort.",
                "category": "Data Structures and Algorithms",
            },
        ],
    },
    "machine_learning_ai": {
        "category_id": "machine_learning_ai",
        "name": "Machine Learning and Artificial Intelligence",
        "keywords": [
            "machine learning",
            "artificial intelligence",
            "neural network",
            "neural networks",
            "deep learning",
            "gradient descent",
            "supervised learning",
            "backpropagation",
            "transformers",
            "llm",
            "ai",
        ],
        "videos": [
            {
                "video_id": "aircAruvnKk",
                "title": "But what is a neural network? | Chapter 1, Deep learning",
                "channel": "3Blue1Brown",
                "thumbnail_url": "https://img.youtube.com/vi/aircAruvnKk/mqdefault.jpg",
                "description": "Visual intuition of artificial neural networks, layers, activations, and weights.",
                "category": "Machine Learning and AI",
            },
            {
                "video_id": "Gv9_4yMHFhI",
                "title": "Machine Learning Fundamentals: The Basics",
                "channel": "StatQuest with Josh Starmer",
                "thumbnail_url": "https://img.youtube.com/vi/Gv9_4yMHFhI/mqdefault.jpg",
                "description": "Clear, step-by-step introduction to training, testing, overfitting, and core machine learning models.",
                "category": "Machine Learning and AI",
            },
            {
                "video_id": "IHZwWFHWa-w",
                "title": "Gradient Descent, How Neural Networks Learn",
                "channel": "3Blue1Brown",
                "thumbnail_url": "https://img.youtube.com/vi/IHZwWFHWa-w/mqdefault.jpg",
                "description": "Mathematical and visual explanation of cost functions, gradients, and optimization.",
                "category": "Machine Learning and AI",
            },
        ],
    },
    "physics_fundamentals": {
        "category_id": "physics_fundamentals",
        "name": "Physics and Classical Mechanics",
        "keywords": [
            "physics",
            "newton",
            "newton's laws",
            "mechanics",
            "kinematics",
            "gravity",
            "forces",
            "force",
            "energy",
            "momentum",
            "motion",
            "velocity",
            "acceleration",
        ],
        "videos": [
            {
                "video_id": "kKKM8Y-u7ds",
                "title": "Newton's Laws of Motion: Crash Course Physics #5",
                "channel": "CrashCourse",
                "thumbnail_url": "https://img.youtube.com/vi/kKKM8Y-u7ds/mqdefault.jpg",
                "description": "Engaging explanation of inertia, F=ma, action-reaction pairs, and free body diagrams.",
                "category": "Physics Fundamentals",
            },
            {
                "video_id": "ZM8ECpBuQYE",
                "title": "Kinematics: Velocity, Acceleration, and Distance",
                "channel": "The Organic Chemistry Tutor",
                "thumbnail_url": "https://img.youtube.com/vi/ZM8ECpBuQYE/mqdefault.jpg",
                "description": "Step-by-step physics tutorial solving kinematics problems using equations of motion.",
                "category": "Physics Fundamentals",
            },
        ],
    },
    "biology_life_sciences": {
        "category_id": "biology_life_sciences",
        "name": "Biology and Life Sciences",
        "keywords": [
            "biology",
            "cell",
            "cells",
            "dna",
            "genetics",
            "photosynthesis",
            "mitosis",
            "meiosis",
            "evolution",
            "proteins",
            "molecular biology",
        ],
        "videos": [
            {
                "video_id": "8IlzKri08kk",
                "title": "Introduction to Cells: The Grand Cell Tour",
                "channel": "Amoeba Sisters",
                "thumbnail_url": "https://img.youtube.com/vi/8IlzKri08kk/mqdefault.jpg",
                "description": "Visual exploration of eukaryotic vs prokaryotic cells, organelles, and cell structure.",
                "category": "Biology and Life Sciences",
            },
            {
                "video_id": "zwibgNGe4aY",
                "title": "DNA Structure and Replication: Crash Course Biology #10",
                "channel": "CrashCourse",
                "thumbnail_url": "https://img.youtube.com/vi/zwibgNGe4aY/mqdefault.jpg",
                "description": "The double helix, nucleotide base pairing, and how genetic information is copied.",
                "category": "Biology and Life Sciences",
            },
        ],
    },
}


def find_fallback_category(topic: str | None = None, query: str | None = None) -> str | None:
    """
    Identify matching educational category from the topic or query.
    Returns category_id if a confident match is found, or None if no curated fallback exists.
    """
    clean_topic = (topic or "").strip().lower()
    clean_query = (query or "").strip().lower()

    # 1. If topic is explicitly provided, it takes highest precedence.
    if clean_topic:
        best_cat = None
        best_score = 0
        for cat_id, cat_info in CURATED_FALLBACK_CATALOG.items():
            score = 0
            cat_name = cat_info["name"].lower()
            if cat_name in clean_topic or clean_topic in cat_name:
                score += 20
            for kw in cat_info["keywords"]:
                pattern = r"\b" + re.escape(kw) + r"\b"
                if re.search(pattern, clean_topic):
                    score += 10 if " " in kw else 5
            if score > best_score:
                best_score = score
                best_cat = cat_id

        if best_cat and best_score >= 5:
            return best_cat
        # Explicit topic provided but no curated catalog matches it
        return None

    # 2. If topic is not provided, evaluate the search query.
    if clean_query:
        best_cat = None
        best_score = 0
        for cat_id, cat_info in CURATED_FALLBACK_CATALOG.items():
            score = 0
            cat_name = cat_info["name"].lower()
            if re.search(r"\b" + re.escape(cat_name) + r"\b", clean_query):
                score += 20
            for kw in cat_info["keywords"]:
                pattern = r"\b" + re.escape(kw) + r"\b"
                if re.search(pattern, clean_query):
                    score += 10 if " " in kw else 5
            if score > best_score:
                best_score = score
                best_cat = cat_id

        if best_cat and best_score >= 5:
            return best_cat

    return None


class YouTubeClient:
    """
    YouTube video search and transcript extraction client.

    Pipeline:
    1. search_videos() — YouTube Data API v3
    2. get_transcript() — youtube-transcript-api
    3. get_timestamped_clip() — ChromaDB semantic search for best timestamp
    """

    _search_cache: dict[str, list[dict[str, Any]]] = {}

    def __init__(self):
        self.settings = get_settings()
        self._api_key = self.settings.youtube_api_key
        self._max_results = self.settings.youtube_max_results
        self._base_url = "https://www.googleapis.com/youtube/v3"
        self._daily_calls = 0

    @classmethod
    def clear_cache(cls) -> None:
        """Clear cached search results."""
        cls._search_cache.clear()

    @staticmethod
    def _get_cache_key(query: str, topic: str | None = None) -> str:
        topic_part = (topic or "").strip().lower()
        query_part = (query or "").strip().lower()
        return f"{topic_part}::{query_part}"

    async def search_videos(
        self,
        query: str,
        max_results: int | None = None,
        topic: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Search YouTube for educational videos.

        Args:
            query: Search query string.
            max_results: Max number of results (defaults to config value).
            topic: Optional learning topic for topic-aware fallback matching.

        Returns:
            List of video metadata dicts with video_id, title, channel, thumbnail_url, description.
        """
        max_results = max_results or self._max_results
        cache_key = self._get_cache_key(query, topic)

        # Check in-memory cache
        if cache_key in self._search_cache:
            logger.info(f"Returning cached YouTube search results for key '{cache_key}'")
            return [dict(v) for v in self._search_cache[cache_key][:max_results]]

        if not self._api_key or self._api_key == "your_youtube_api_key_here":
            logger.warning("YouTube API key not configured — checking educational fallback.")
            fallback = self._fallback_videos(query=query, max_results=max_results, topic=topic)
            self._search_cache[cache_key] = [dict(v) for v in fallback]
            return fallback

        # Check daily quota
        if self._daily_calls >= self.settings.youtube_daily_search_limit:
            logger.warning("YouTube daily search limit reached — using educational fallback.")
            fallback = self._fallback_videos(query=query, max_results=max_results, topic=topic)
            self._search_cache[cache_key] = [dict(v) for v in fallback]
            return fallback

        params = {
            "part": "snippet",
            "q": query.strip(),
            "type": "video",
            "maxResults": max_results,
            "relevanceLanguage": "en",
            "safeSearch": "strict",
            "key": self._api_key,
        }

        try:
            from services.http_client import get_shared_http_client

            client = get_shared_http_client()
            response = await client.get(
                f"{self._base_url}/search",
                params=params,
                timeout=10.0,
            )
            response.raise_for_status()
            data = response.json()
            self._daily_calls += 1

            videos = []
            for item in data.get("items", []):
                snippet = item.get("snippet", {})
                video_id = item.get("id", {}).get("videoId")
                if not video_id:
                    continue
                videos.append({
                    "video_id": video_id,
                    "title": snippet.get("title", ""),
                    "channel": snippet.get("channelTitle", ""),
                    "thumbnail_url": snippet.get("thumbnails", {}).get("medium", {}).get("url", ""),
                    "description": snippet.get("description", ""),
                })

            # Filter out unrelated videos and rank by concept/topic relevance
            filtered_videos = self._rank_and_filter_videos(videos, query=query, topic=topic)

            if not filtered_videos:
                logger.info(f"YouTube search returned 0 relevant results for '{query}' — checking educational fallback.")
                fallback = self._fallback_videos(query=query, max_results=max_results, topic=topic)
                if fallback:
                    self._search_cache[cache_key] = [dict(v) for v in fallback]
                    return fallback
                return []

            logger.info(f"YouTube search: '{query}' → {len(filtered_videos)} relevant results (call #{self._daily_calls})")
            results = filtered_videos[:max_results]
            self._search_cache[cache_key] = [dict(v) for v in results]
            return results

        except httpx.HTTPStatusError as e:
            logger.error(f"YouTube API error: {e.response.status_code} - {e.response.text[:200]}")
            fallback = self._fallback_videos(query=query, max_results=max_results, topic=topic)
            self._search_cache[cache_key] = [dict(v) for v in fallback]
            return fallback
        except Exception as e:
            logger.error(f"YouTube search failed: {e}")
            fallback = self._fallback_videos(query=query, max_results=max_results, topic=topic)
            self._search_cache[cache_key] = [dict(v) for v in fallback]
    def _rank_and_filter_videos(
        self,
        videos: list[dict[str, Any]],
        query: str,
        topic: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Rank candidate videos by relevance to topic and step concept, filtering out unrelated items.
        """
        if not videos:
            return []

        clean_text = f"{topic or ''} {query}".lower()
        stopwords = {
            "step", "visual", "milestone", "the", "and", "for", "with", "from",
            "that", "this", "about", "what", "how", "video", "tutorial", "lesson",
        }
        keywords = [k for k in re.findall(r'\b[a-zA-Z0-9_-]+\b', clean_text) if len(k) > 2 and k not in stopwords]

        trusted_channels = {
            "khan academy", "crashcourse", "3blue1brown", "numberphile",
            "freecodecamp.org", "programming with mosh", "statquest with josh starmer",
            "the organic chemistry tutor", "cs dojo", "neso academy", "professor leonard",
            "professor dave explains", "brian mclogan", "geeksforgeeks", "amoeba sisters",
            "edureka!", "simplilearn", "mit opencourseware", "stanford", "harvard",
        }

        spam_indicators = {
            "official music video", "full album", "trailer", "gameplay", "tiktok",
            "reaction video", "prank", "vlog", "asmr", "funny moments",
        }

        scored: list[tuple[int, dict[str, Any]]] = []
        non_spam_videos: list[dict[str, Any]] = []
        for vid in videos:
            title = vid.get("title", "").lower()
            desc = vid.get("description", "").lower()
            channel = vid.get("channel", "").lower()
            combined = f"{title} {desc}"

            # Immediate disqualification for obvious spam/music
            if any(spam in combined for spam in spam_indicators):
                continue

            non_spam_videos.append(vid)

            score = 0
            # Keyword matching
            matched_kw = 0
            for kw in keywords:
                if kw in title:
                    score += 5
                    matched_kw += 1
                elif kw in desc:
                    score += 2
                    matched_kw += 1

            # Quality channel boost
            if any(tc in channel for tc in trusted_channels):
                score += 3

            # Only retain if it has at least 1 keyword match (or query was too short)
            if matched_kw > 0 or len(keywords) == 0:
                scored.append((score, vid))

        if scored:
            scored.sort(key=lambda x: x[0], reverse=True)
            return [v for _, v in scored]

        # If no video had explicit keyword overlap, return non-spam candidate videos
        # rather than discarding genuine API search results
        return non_spam_videos

    def _fallback_videos(
        self,
        query: str,
        max_results: int | None = None,
        topic: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Curated educational fallback videos when YouTube Data API quota is exhausted (429/403)
        or unavailable, ensuring learning journey flow remains functional.
        Returns curated videos only if the requested topic/query matches a known catalog category.
        Otherwise returns an empty list gracefully.
        """
        max_results = max_results or self._max_results
        category_id = find_fallback_category(topic=topic, query=query)
        if not category_id:
            logger.info(f"No curated fallback videos available for topic='{topic}', query='{query}'")
            return []

        catalog_entry = CURATED_FALLBACK_CATALOG.get(category_id)
        if not catalog_entry:
            return []

        videos = [dict(v) for v in catalog_entry["videos"]]

        # Rank videos by relevance to the specific step query / concept
        if query:
            clean_q = query.lower()
            q_terms = [t for t in re.findall(r'\b\w+\b', clean_q) if len(t) > 2 and t not in {"step", "visual", "milestone"}]
            if q_terms:
                def _score_video(v: dict[str, Any]) -> int:
                    score = 0
                    t_lower = v.get("title", "").lower()
                    d_lower = v.get("description", "").lower()
                    for term in q_terms:
                        if term in t_lower:
                            score += 5
                        if term in d_lower:
                            score += 2
                    return score

                videos.sort(key=_score_video, reverse=True)

        logger.info(f"Using topic-aware fallback catalog '{category_id}' ({len(videos[:max_results])} videos)")
        return videos[:max_results]

    def get_transcript(self, video_id: str) -> list[dict]:
        """
        Fetch the transcript for a YouTube video.
        Supports both manually uploaded and auto-generated transcripts (ASR)
        across multiple English dialect tags (en, en-US, en-GB, etc.).

        Returns:
            List of transcript segments: [{"text": "...", "start": 12.5, "duration": 5.0}, ...]
        """
        try:
            api = YouTubeTranscriptApi()
            transcript_list = api.list(video_id)
            target_langs = ["en", "en-US", "en-GB", "en-CA", "en-AU"]

            transcript_obj = None

            # 1. Try manually created English transcript
            try:
                transcript_obj = transcript_list.find_manually_created_transcript(target_langs)
            except Exception:
                pass

            # 2. Try auto-generated English transcript
            if not transcript_obj:
                try:
                    transcript_obj = transcript_list.find_generated_transcript(target_langs)
                except Exception:
                    pass

            # 3. Fallback to any transcript available (and translate to English if needed)
            if not transcript_obj:
                try:
                    first_transcript = next(iter(transcript_list))
                    if first_transcript.is_translatable:
                        transcript_obj = first_transcript.translate("en")
                    else:
                        transcript_obj = first_transcript
                except Exception:
                    pass

            if not transcript_obj:
                logger.warning(f"No suitable transcript found for video {video_id}")
                return []

            fetched = transcript_obj.fetch()
            transcript = []
            for item in fetched:
                if isinstance(item, dict):
                    text = item.get("text", "")
                    start = float(item.get("start", 0.0))
                    duration = float(item.get("duration", 5.0))
                else:
                    text = getattr(item, "text", "")
                    start = float(getattr(item, "start", 0.0))
                    duration = float(getattr(item, "duration", 5.0))

                transcript.append({
                    "text": text,
                    "start": start,
                    "duration": duration,
                })

            trans_type = "generated" if getattr(transcript_obj, "is_generated", False) else "manual"
            logger.info(f"Transcript fetched for {video_id}: {len(transcript)} segments ({trans_type})")
            return transcript

        except Exception as e:
            logger.warning(f"Transcript extraction failed for {video_id}: {e}")
            return []

    async def get_timestamped_clip(
        self,
        video_id: str,
        video_title: str,
        channel: str,
        thumbnail_url: str,
        query: str,
        description: str = "",
    ) -> YouTubeClip | None:
        """
        Find the best timestamp range in a video's transcript for a given query.

        Pipeline:
        1. VectorStore (ChromaDB) semantic search (if transcript & vector store available).
        2. Keyword score matching in transcript.
        3. Tier 3 Fallback: Returns video starting at 0s with snippet preview if transcript unavailable.
        """
        # Fetch transcript in thread to avoid blocking asyncio event loop
        transcript = await asyncio.to_thread(self.get_transcript, video_id)

        # Tier 3 Fallback: If transcript unavailable, still return video clip starting at 0
        if not transcript:
            snippet_preview = description[:180] + "..." if description else "Recommended video for this learning step."
            logger.info(f"Using Tier 3 fallback (no transcript) for video {video_id}")
            return YouTubeClip(
                video_id=video_id,
                title=video_title,
                channel=channel,
                thumbnail_url=thumbnail_url,
                start_time=0,
                end_time=180,
                relevance_snippet=f"[Overview] {snippet_preview}",
            )

        # Tier 1: Try semantic search with ChromaDB
        try:
            from services.vector_store import get_vector_store
            vs = get_vector_store()
            best_match = await vs.find_best_timestamp(
                video_id=video_id,
                transcript=transcript,
                query=query,
            )
            if best_match:
                return YouTubeClip(
                    video_id=video_id,
                    title=video_title,
                    channel=channel,
                    thumbnail_url=thumbnail_url,
                    start_time=best_match["start_time"],
                    end_time=best_match["end_time"],
                    relevance_snippet=best_match["snippet"],
                )
        except ImportError:
            logger.info("VectorStore not available — using keyword fallback.")
        except Exception as e:
            logger.warning(f"ChromaDB search failed, using fallback: {e}")

        # Tier 2: Fallback keyword matching
        clip = self._keyword_match(video_id, video_title, channel, thumbnail_url, transcript, query)
        return clip

    def _keyword_match(
        self,
        video_id: str,
        video_title: str,
        channel: str,
        thumbnail_url: str,
        transcript: list[dict],
        query: str,
    ) -> YouTubeClip:
        """Simple keyword matching fallback for timestamp detection."""
        keywords = [kw for kw in query.lower().split() if len(kw) > 3]

        best_score = 0
        best_start = 0
        best_end = 120  # Default: 2 mins

        # Score each segment
        if keywords:
            for i, segment in enumerate(transcript):
                text = segment["text"].lower()
                score = sum(1 for kw in keywords if kw in text)
                if score > best_score:
                    best_score = score
                    best_start = int(segment["start"])
                    end_time = best_start + 120
                    for j in range(i, min(i + 20, len(transcript))):
                        if transcript[j]["start"] >= end_time:
                            break
                        end_time = int(transcript[j]["start"] + transcript[j].get("duration", 5))
                    best_end = end_time

        snippet = f"Key segment match (score: {best_score})" if best_score > 0 else "Topic overview clip"

        return YouTubeClip(
            video_id=video_id,
            title=video_title,
            channel=channel,
            thumbnail_url=thumbnail_url,
            start_time=best_start,
            end_time=best_end,
            relevance_snippet=snippet,
        )


_youtube_client: YouTubeClient | None = None


def get_youtube_client() -> YouTubeClient:
    """Return a shared YouTubeClient instance (preserves search cache & quota count)."""
    global _youtube_client
    if _youtube_client is None:
        _youtube_client = YouTubeClient()
    return _youtube_client
