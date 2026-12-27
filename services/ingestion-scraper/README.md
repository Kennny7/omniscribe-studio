# ingestion-scraper

Multi-Format Novel Parser (EPUB, PDF, DOCX, MD, TXT), Deduplication Engine, and Scalable Web Novel Scrapers.

## Overview
- Ingests local files preserving chapter hierarchies and metadata.
- Dynamic profile-to-TOC DAG crawler combining universal text-container heuristics with modular site selector hints.
- Supports optional user-configured extraction services and stops cleanly when anti-bot challenges block access.
- SHA-256 fingerprinting for semantic deduplication.
