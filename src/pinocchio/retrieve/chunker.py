"""Code-aware intelligent repository chunker.

Produces function, method, class, test, config, and history chunks with exact metadata.
"""

from __future__ import annotations

import re
from typing import Any

from pinocchio.budget.tokens import TiktokenCounter, TokenCounter
from pinocchio.retrieve.models import ChunkType, CodeChunk
from pinocchio.ingest.widen.dependency_analyzer import extract_definitions


class FallbackTokenCounter:
    """Deterministic token counter fallback if tiktoken vocabulary is not yet downloaded."""

    @property
    def name(self) -> str:
        return "whitespace_heuristic"

    def count(self, text: str) -> int:
        # Approximate 1 token ~= 4 characters / 0.75 words, conservative overestimate
        return max(1, int(len(text) / 3.5))

    def encode(self, text: str) -> list[int]:
        return [ord(c) for c in text[:100]]


def get_default_token_counter() -> TokenCounter:
    """Attempt to load TiktokenCounter; fall back to FallbackTokenCounter if blocked."""
    try:
        return TiktokenCounter("cl100k_base")
    except Exception:
        return FallbackTokenCounter()


class CodeAwareChunker:
    """Intelligently chunks code into semantic units: functions, classes, tests, configs."""

    def __init__(self, token_counter: TokenCounter | None = None) -> None:
        self.token_counter = token_counter or get_default_token_counter()

    def count_tokens(self, text: str) -> int:
        return self.token_counter.count(text)

    def chunk_file(
        self,
        file_path: str,
        content: str,
        commit_sha: str,
        language: str = "Python",
    ) -> list[CodeChunk]:
        """Split a file into code-aware semantic chunks."""
        if not content or not content.strip():
            return []

        chunks: list[CodeChunk] = []
        test_pattern = r"(?:^|/)tests?/|test_.*\.py$|.*_test\.py$|\.spec\.|\.test\."
        is_test_file = bool(re.search(test_pattern, file_path, re.IGNORECASE))

        # Check if configuration file
        if (
            file_path.startswith(".github/")
            or file_path.endswith((".yml", ".yaml", ".toml", ".ini", ".cfg", ".json"))
            or file_path in ("setup.py", "Makefile", "Dockerfile", "requirements.txt")
        ):
            return self._chunk_config_file(file_path, content, commit_sha, language)

        # Code chunking
        definitions = extract_definitions(content)
        lines = content.splitlines()

        if not definitions:
            # Module-level chunk
            chunk_type: ChunkType = "test" if is_test_file else "module"
            token_count = self.count_tokens(content)
            chunks.append(
                CodeChunk(
                    chunk_id=f"{file_path}::<module>",
                    file=file_path,
                    symbol="<module>",
                    start_line=1,
                    end_line=len(lines),
                    chunk_type=chunk_type,
                    commit=commit_sha,
                    language=language,
                    content=content,
                    token_count=token_count,
                )
            )
            return chunks

        # Extract chunks for functions, methods, and classes
        # Keep track of line coverage
        for defn in definitions:
            s_idx = max(0, defn.start_line - 1)
            e_idx = min(len(lines), defn.end_line)
            chunk_content = "\n".join(lines[s_idx:e_idx])
            token_count = self.count_tokens(chunk_content)

            # Determine chunk type
            ctype: ChunkType
            if is_test_file or defn.name.startswith("test_") or defn.name.startswith("Test"):
                ctype = "test"
            elif defn.kind == "class":
                ctype = "class"
            else:
                ctype = "function"

            chunk_id = f"{file_path}::{defn.qualified_name}"
            chunks.append(
                CodeChunk(
                    chunk_id=chunk_id,
                    file=file_path,
                    symbol=defn.qualified_name,
                    start_line=defn.start_line,
                    end_line=defn.end_line,
                    chunk_type=ctype,
                    commit=commit_sha,
                    language=language,
                    content=chunk_content,
                    token_count=token_count,
                    metadata={"enclosing_class": defn.enclosing_class, "kind": defn.kind},
                )
            )

        return chunks

    def _chunk_config_file(
        self,
        file_path: str,
        content: str,
        commit_sha: str,
        language: str,
    ) -> list[CodeChunk]:
        """Chunk configuration and CI workflow files by logical sections."""
        lines = content.splitlines()
        chunks: list[CodeChunk] = []

        # If small config (< 60 lines), keep as single chunk
        cfg_lang = (
            language
            if language != "Python"
            else ("YAML" if file_path.endswith((".yml", ".yaml")) else "TOML")
        )
        if len(lines) <= 60:
            token_count = self.count_tokens(content)
            chunks.append(
                CodeChunk(
                    chunk_id=f"{file_path}::config",
                    file=file_path,
                    symbol="config",
                    start_line=1,
                    end_line=len(lines),
                    chunk_type="config",
                    commit=commit_sha,
                    language=cfg_lang,
                    content=content,
                    token_count=token_count,
                )
            )
            return chunks

        # Section-based chunking for larger config files
        current_section = "header"
        start_line = 1
        section_lines: list[str] = []

        for idx, line in enumerate(lines, start=1):
            # Detect YAML / TOML section header (top-level key or [section])
            is_header = re.match(r"^[a-zA-Z0-9_\-]+:", line) or re.match(
                r"^\[[a-zA-Z0-9_\.\-]+\]", line
            )
            if is_header and section_lines:
                sec_text = "\n".join(section_lines)
                chunks.append(
                    CodeChunk(
                        chunk_id=f"{file_path}::{current_section}",
                        file=file_path,
                        symbol=current_section,
                        start_line=start_line,
                        end_line=idx - 1,
                        chunk_type="config",
                        commit=commit_sha,
                        language="YAML" if file_path.endswith((".yml", ".yaml")) else "TOML",
                        content=sec_text,
                        token_count=self.count_tokens(sec_text),
                    )
                )
                section_lines = []
                start_line = idx
                current_section = line.split(":")[0].strip("[] \t")

            section_lines.append(line)

        if section_lines:
            sec_text = "\n".join(section_lines)
            chunks.append(
                CodeChunk(
                    chunk_id=f"{file_path}::{current_section}",
                    file=file_path,
                    symbol=current_section,
                    start_line=start_line,
                    end_line=len(lines),
                    chunk_type="config",
                    commit=commit_sha,
                    language="YAML" if file_path.endswith((".yml", ".yaml")) else "TOML",
                    content=sec_text,
                    token_count=self.count_tokens(sec_text),
                )
            )

        return chunks

    def chunk_history(
        self,
        commits: list[Any],
        commit_sha: str,
    ) -> list[CodeChunk]:
        """Chunk commit history into history chunks."""
        if not commits:
            return []

        chunks: list[CodeChunk] = []
        for c in commits:
            msg = getattr(c, "message", str(c))
            sha = getattr(c, "sha", commit_sha)[:8]
            author = getattr(c, "author", "")
            content = f"Commit {sha} by {author}:\n{msg}"
            chunks.append(
                CodeChunk(
                    chunk_id=f"history::{sha}",
                    file="git_history",
                    symbol=f"commit_{sha}",
                    start_line=1,
                    end_line=len(content.splitlines()),
                    chunk_type="history",
                    commit=commit_sha,
                    language="text",
                    content=content,
                    token_count=self.count_tokens(content),
                )
            )
        return chunks
