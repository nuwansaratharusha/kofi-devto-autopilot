"""Zero-key developer & AI-engineering trend harvester, 3-pillar scorer, and offline fallback."""

from __future__ import annotations

import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable

from engine.curriculum_30d import BLUEPRINT_SPECS
from engine.db import utc_now_iso
from engine.devto_client import build_ssl_context, sanitize_devto_tags
from engine.models import PILLAR_META, TopicSignal
from engine.verifier import (
    BANNED_SLOP_PHRASES,
    STOREFRONT_HOSTS,
    _is_recognized_storefront_host,
)

REQUEST_TIMEOUT_SEC = 8.0
MAX_RESPONSE_BYTES = 262_144
USER_AGENT = "FaultlessAI-Autopilot/2.0 (+https://nuwansaratharusha.github.io/kofi-devto-autopilot)"

_SSL_CTX = build_ssl_context()

ATOM_NS = "{http://www.w3.org/2005/Atom}"

REDDIT_SUBREDDITS: tuple[str, ...] = (
    "Python",
    "LocalLLaMA",
    "MachineLearning",
    "backend",
    "programming",
)

CORE_BLUEPRINTS_BY_PILLAR: dict[str, tuple[str, ...]] = {
    "pillar_a": (
        "pillar_a_circuit_breaker_json",
        "pillar_a_retry_after_jitter",
        "pillar_a_token_budget_failover",
    ),
    "pillar_b": (
        "pillar_b_sqlite_wal_queue",
        "pillar_b_idempotent_cron_leases",
        "pillar_b_priority_backoff_dlq",
    ),
    "pillar_c": (
        "pillar_c_hmac_ledger",
        "pillar_c_replay_nonce_dedup",
        "pillar_c_reconciliation_audit",
    ),
}

VALID_BLUEPRINTS_BY_PILLAR: dict[str, tuple[str, ...]] = {
    pillar: (
        *CORE_BLUEPRINTS_BY_PILLAR[pillar],
        *tuple(k for k, spec in BLUEPRINT_SPECS.items() if spec.pillar == pillar),
    )
    for pillar in ("pillar_a", "pillar_b", "pillar_c")
}

VALID_BLUEPRINT_KEYS: frozenset[str] = frozenset(
    bp for bps in VALID_BLUEPRINTS_BY_PILLAR.values() for bp in bps
)

_SELF_AUTHOR_TOKENS = ("tharushanuwansara", "faultlessai", "nuwansaratharusha")

_FLUFF_TITLE_PATTERNS = (
    "top 10 ",
    "top 5 ",
    "meme monday",
    "music monday",
    "welcome thread",
    "what was your win",
    "watercooler",
    "shitpost",
)

_MD_LINK_CLEAN_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_RAW_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_UNSAFE_PROSE_CHARS_RE = re.compile(r"[*_`<>[\]()]")
_SHOW_PREFIX_RE = re.compile(r"^(?:show hn|ask hn|tell hn)\s*:\s*", re.IGNORECASE)

# Two-tier evidence model for admission and scoring:
# - Tier A (_STRONG_DEV_ANCHORS): unambiguous software/AI systems tokens & compound
#   engineering phrases that justify admission on title/summary alone.
# - Tier B (_SUPPORTING_DEV_TERMS): valid technical vocabulary that is ambiguous in
#   general English (canary, sandbox, saga, rollup, 429, lease, billing, etc.).
#   Tier B terms NEVER pass the admission gate alone; once Tier A (or a targeted
#   homonym guard) admits an item, Tier B terms contribute normally to pillar fit.
_STRONG_DEV_ANCHORS: frozenset[str] = frozenset(
    {
        # Python runtimes / frameworks / CS / HTTP resilience
        "stdlib",
        "asyncio",
        "subprocess",
        "multiprocessing",
        "multithreading",
        "python threading",
        "fastapi",
        "django",
        "flask",
        "pydantic",
        "uvicorn",
        "microservice",
        "microservices",
        "distributed system",
        "distributed systems",
        "distributed lock",
        "distributed queue",
        "distributed transaction",
        "graphql",
        "websocket",
        "websockets",
        "grpc",
        "stdio",
        "json-rpc",
        "json schema",
        "structured output",
        "http 429",
        "http 503",
        "status 429",
        "status 503",
        "retry-after",
        "exponential backoff",
        "full jitter",
        "backoff",
        "failover",
        "rate limiter",
        "rate limiters",
        "rate limiting",
        "api rate limit",
        "llm rate limit",
        "backpressure",
        "hedged request",
        "hedged requests",
        "hedged latency",
        "tail latency",
        "p99 latency",
        "p95 latency",
        "aimd",
        "bulkhead isolation",
        "bulkhead semaphore",
        "bulkhead semaphores",
        "bulkhead pattern",
        "sse watchdog",
        "sse streaming",
        "server-sent",
        "state machine",
        "state machines",
        "finite state machine",
        "dag orchestrat",
        "dag workflow",
        "dag pipeline",
        "directed acyclic graph",
        "graphlib",
        "topological",
        "difflib",
        "regression detection",
        "model regression",
        "schema contract",
        "schema contracts",
        "python sandbox",
        "mcp sandbox",
        "code sandbox",
        "sandboxed mcp",
        "sandboxed subprocess",
        "canary shadow",
        "canary eval",
        "canary deployment",
        "canary release",
        "shadow evaluation",
        "shadow scoring",
        "shadow-traffic",
        "shadow traffic",
        "diff scoring",
        # AI / LLM / Agents / Vector / Prompt Cache
        "llm",
        "llms",
        "mcp",
        "webmcp",
        "model context protocol",
        "ai agent",
        "ai agents",
        "ai api",
        "llm agent",
        "llm agents",
        "agentic",
        "multi-agent",
        "openai",
        "anthropic",
        "claude api",
        "claude code",
        "ollama",
        "localllama",
        "tool calling",
        "tool-calling",
        "tool-call",
        "tool router",
        "prompt cache",
        "prompt caching",
        "content-addressed",
        "deduplicat",
        "token budget",
        "token budgets",
        "token ceiling",
        "token ceilings",
        "rag pipeline",
        "rag eval",
        "retrieval-augmented",
        "vector search",
        "vector database",
        "vector db",
        "vector index",
        "vector embedding",
        "vector embeddings",
        "embedding cache",
        # SQLite / DB / Queues / Distributed / Rollups
        "sqlite",
        "sqlite3",
        "sqlite wal",
        "wal mode",
        "wal journal",
        "write-ahead",
        "begin immediate",
        "database is locked",
        "postgres",
        "postgresql",
        "redis",
        "job queue",
        "job queues",
        "message queue",
        "priority queue",
        "cron",
        "crontab",
        "cron lease",
        "cron leases",
        "stale-lock",
        "stale lock",
        "dead-letter",
        "dead letter",
        "dlq",
        "poison-pill",
        "poison pill",
        "nack",
        "visibility timeout",
        "token bucket",
        "token-bucket",
        "transactional outbox",
        "outbox relay",
        "dual-write",
        "split-brain",
        "pragma quick check",
        "sqlite quick check",
        "fts5",
        "bm25",
        "hybrid search",
        "compare-and-swap",
        "optimistic lock",
        "optimistic locking",
        "saga pattern",
        "saga orchestrator",
        "two-phase commit",
        "2pc",
        "wal bloat",
        "wal checkpoint",
        "telemetry rollup",
        "minute-bucket",
        "bounded disk",
        "bounded-disk",
        "retention pruning",
        # Security / Webhooks / Ledgers / Crypto / Abuse
        "hmac",
        "compare digest",
        "constant-time",
        "webhook",
        "webhooks",
        "nonce",
        "nonces",
        "replay attack",
        "replay protection",
        "replay nonce",
        "double-entry",
        "double entry",
        "secret rotation",
        "secret rollover",
        "dual-key",
        "hash-chain",
        "hash chain",
        "hash-chained",
        "tamper-evident",
        "sha-256",
        "sha256",
        "license token",
        "license tokens",
        "offline license",
        "offline entitlement",
        "license revocation",
        "token revocation",
        "signed claims",
        "canonical signed claims",
        "sybil attack",
        "sybil abuse",
        "sybil guard",
        "sybil resistance",
        "multi-account sybil",
        "api key",
        "api keys",
        "quota drain",
        "drain queue",
        "graceful drain",
        "idempoten",
        "payment reconciliation",
        "webhook reconciliation",
        "ledger reconciliation",
        "escrow ledger",
        "hold capture",
        "hold-capture",
        "two-phase escrow",
        "two-phase payment",
        "largest-remainder",
        "tiered revenue split",
        "integer-cent",
        "clearing account",
        "clearing accounts",
        "ledger drift",
        "abuse guard",
        "cidr",
        "subnet",
        "oauth",
        "jwt",
        "tls handshake",
        "mtls",
    }
)

_SUPPORTING_DEV_TERMS: frozenset[str] = frozenset(
    {
        "python",
        "ai",
        "api",
        "sql",
        "database",
        "backend",
        "server",
        "cache",
        "queue",
        "workflow",
        "workflows",
        "timeout",
        "retry",
        "streaming",
        "sse",
        "concurrency",
        "algorithm",
        "csv",
        "json",
        "cli",
        "rest",
        "code",
        "script",
        "sandbox",
        "canary",
        "saga",
        "rollup",
        "checkpoint",
        "watchdog",
        "bulkhead",
        "entitlement",
        "revocation",
        "two-phase",
        "429",
        "503",
        "circuit breaker",
        "ledger",
        "escrow",
        "billing",
        "payment",
        "lease",
        "fx",
        "settlement",
        "audit",
        "license",
        "wal",
        "rag",
        "sybil",
        "multi-currency",
        "multicurrency",
        "distributed",
        "threading",
        "hallucinat",
        "jitter",
        "embedding",
        "embeddings",
        "flock",
        "out-of-order",
        "telemetry",
        "orchestrat",
        "reconcil",
        "audit log",
        "audit logs",
        "outbox",
        "pragma",
        "semaphore",
        "semaphores",
        "rate limit",
        "rate limits",
        "p95",
        "p99",
        "claude",
        "dag",
        "dags",
        "tool call",
        "tool calls",
        "revenue split",
        "revenue splits",
        "tls",
        "async",
    }
)

_RAG_CONTEXT_KEYWORDS: tuple[str, ...] = (
    "llm",
    "llms",
    "vector",
    "embedding",
    "embeddings",
    "retrieval",
    "fts5",
    "bm25",
    "hybrid search",
    "sqlite",
    "rerank",
    "reranker",
)

_WAL_CONTEXT_KEYWORDS: tuple[str, ...] = (
    "sqlite",
    "sqlite3",
    "database",
    "write-ahead",
    "checkpoint",
    "bloat",
    "queue",
    "lock",
    "journal",
    "pragma",
    "outbox",
    "backup",
    "snapshot",
    "concurrent",
    "concurrency",
    "cache",
    "caching",
    "lease",
    "leases",
    "pragma quick check",
)

_CIRCUIT_BREAKER_HOMONYM_MARKERS: tuple[str, ...] = (
    "nyse",
    "nasdaq",
    "stock market",
    "stock exchange",
    "trading halt",
    "market halt",
    "s&p 500",
    "dow jones",
    "wall street",
    "electrical",
    "breaker box",
    "breaker panel",
    "tripped breaker",
    "voltage",
    "ampere",
    "wiring",
)

_CIRCUIT_BREAKER_SOFTWARE_CORROBORATORS: tuple[str, ...] = (
    "python",
    "api",
    "apis",
    "llm",
    "llms",
    "json",
    "http",
    "https",
    "async",
    "asyncio",
    "sdk",
    "webhook",
    "webhooks",
    "sqlite",
    "microservice",
    "microservices",
    "software",
    "backend",
    "server",
    "router",
    "routers",
    "dual-key",
    "secret rotation",
    "retry",
    "timeout",
    "half-open",
)

_LEASE_CONTEXT_KEYWORDS: tuple[str, ...] = (
    "sqlite",
    "sqlite3",
    "wal",
    "cron",
    "crontab",
    "lock",
    "stale-lock",
    "stale lock",
    "worker",
    "workers",
    "queue",
    "distributed",
    "idempoten",
    "mutex",
    "database",
    "ttl",
    "redis",
    "postgres",
    "postgresql",
    "flock",
)

_COMMERCE_TECH_CONTEXT_KEYWORDS: tuple[str, ...] = (
    "sqlite",
    "sqlite3",
    "sql",
    "database",
    "hmac",
    "compare_digest",
    "compare digest",
    "constant-time",
    "webhook",
    "webhooks",
    "idempoten",
    "double-entry",
    "double entry",
    "nonce",
    "nonces",
    "replay",
    "reconcil",
    "hash-chain",
    "hash chain",
    "hash-chained",
    "audit log",
    "audit logs",
    "sha-256",
    "sha256",
    "integer-cent",
    "largest-remainder",
    "tiered revenue split",
    "hold capture",
    "hold-capture",
    "two-phase escrow",
    "two-phase payment",
    "escrow ledger",
    "clearing account",
    "clearing accounts",
    "ledger drift",
    "out-of-order",
    "fsm",
    "state guard",
    "state guards",
    "license token",
    "license tokens",
    "offline entitlement",
    "license revocation",
    "token revocation",
    "signed claims",
    "canonical signed claims",
    "quota drain",
    "subnet",
    "cidr",
    "dual-key",
    "secret rotation",
    "secret rollover",
    "stripe",
    "api key",
    "api keys",
    "rate limit",
    "concurrency",
    "race condition",
    "multi-currency",
    "multicurrency",
)

_CONTEXT_GATED_COMMERCE_KEYWORDS: frozenset[str] = frozenset(
    {
        "fx",
        "billing",
        "payment",
        "settlement",
        "escrow",
        "refund",
        "currency",
        "ledger",
        "ledgers",
    }
)

PILLAR_TREND_PROFILES: dict[str, dict[str, Any]] = {
    "pillar_a": {
        "label": PILLAR_META["pillar_a"]["label"],
        "commercial_fit_weight": 1.0,
        "default_blueprint": "pillar_a_mcp_stdio_guard",
        "default_tags": ["python", "ai", "agents", "reliability"],
        "keywords": {
            "mcp": 0.36,
            "webmcp": 0.36,
            "model context protocol": 0.38,
            "json-rpc": 0.30,
            "circuit breaker": 0.36,
            "circuit breakers": 0.36,
            "retry-after": 0.34,
            "jitter": 0.30,
            "429": 0.30,
            "rate limit": 0.28,
            "rate limits": 0.28,
            "failover": 0.32,
            "token budget": 0.32,
            "token budgets": 0.32,
            "token ceiling": 0.32,
            "token ceilings": 0.32,
            "llm": 0.28,
            "llms": 0.28,
            "agent": 0.28,
            "agentic": 0.30,
            "agents": 0.28,
            "tool calling": 0.32,
            "tool-calling": 0.32,
            "sse": 0.32,
            "streaming": 0.24,
            "hedged": 0.32,
            "tail latency": 0.32,
            "p99": 0.28,
            "bulkhead": 0.34,
            "bulkheads": 0.34,
            "semaphore": 0.30,
            "semaphores": 0.30,
            "aimd": 0.34,
            "concurrency": 0.24,
            "prompt cache": 0.34,
            "prompt caching": 0.34,
            "content-addressed": 0.30,
            "deduplicat": 0.28,
            "embedding": 0.26,
            "embeddings": 0.26,
            "caching": 0.22,
            "canonical prompt": 0.26,
            "dag": 0.28,
            "dags": 0.28,
            "graphlib": 0.32,
            "topological": 0.28,
            "orchestrat": 0.26,
            "canary": 0.28,
            "shadow": 0.26,
            "shadow-traffic": 0.32,
            "shadow traffic": 0.32,
            "shadow evaluation": 0.32,
            "diff scoring": 0.28,
            "difflib": 0.30,
            "eval": 0.24,
            "evaluation": 0.24,
            "regression": 0.24,
            "regressions": 0.26,
            "regression detection": 0.30,
            "schema contract": 0.28,
            "schema contracts": 0.28,
            "sandbox": 0.28,
            "stdio": 0.28,
            "hallucinat": 0.26,
            "structured output": 0.30,
            "json schema": 0.28,
            "backoff": 0.26,
            "retry": 0.20,
            "timeout": 0.24,
            "watchdog": 0.28,
            "watchdogs": 0.28,
            "ai": 0.16,
            "python": 0.14,
            "api": 0.14,
            "async": 0.16,
            "reliability": 0.18,
            "openai": 0.24,
            "anthropic": 0.24,
            "claude code": 0.24,
            "ollama": 0.24,
            "localllama": 0.24,
            "tool-call": 0.30,
            "tool router": 0.30,
            "fastapi": 0.20,
            "django": 0.18,
            "flask": 0.18,
            "pydantic": 0.22,
            "uvicorn": 0.18,
            "stdlib": 0.20,
            "asyncio": 0.24,
            "subprocess": 0.22,
            "multiprocessing": 0.20,
            "multithreading": 0.20,
            "microservice": 0.20,
            "microservices": 0.20,
            "graphql": 0.18,
            "websocket": 0.20,
            "websockets": 0.20,
            "grpc": 0.20,
            "http 503": 0.30,
            "status 503": 0.30,
            "rate limiting": 0.28,
            "backpressure": 0.30,
            "p95 latency": 0.28,
            "server-sent": 0.30,
            "directed acyclic graph": 0.28,
        },
        "blueprint_keywords": {
            "pillar_a_mcp_stdio_guard": (
                ("mcp", "webmcp", "stdio", "json-rpc", "sandbox", "tool-calling", "tool calling", "tool router", "tool-call", "openai", "anthropic"),
                ["python", "ai", "agents", "security"],
            ),
            "pillar_a_circuit_breaker_json": (
                ("circuit breaker", "circuit breakers", "half-open", "503", "json repair", "structured output", "json schema"),
                ["python", "ai", "architecture", "backend"],
            ),
            "pillar_a_retry_after_jitter": (
                ("retry-after", "jitter", "exponential backoff", "retry storm", "429"),
                ["python", "api", "reliability", "backend"],
            ),
            "pillar_a_token_budget_failover": (
                ("token budget", "token budgets", "token ceiling", "token ceilings", "failover", "cost cap", "multi-provider"),
                ["python", "ai", "security", "programming"],
            ),
            "pillar_a_streaming_sse_watchdog": (
                ("sse", "streaming", "watchdog", "watchdogs", "chunk", "stall", "server-sent"),
                ["python", "ai", "backend", "reliability"],
            ),
            "pillar_a_hedged_tail_latency": (
                ("hedged", "tail latency", "p99", "p95", "speculative"),
                ["python", "ai", "performance", "architecture"],
            ),
            "pillar_a_bulkhead_semaphore_isolation": (
                ("bulkhead", "bulkheads", "semaphore", "semaphores", "per-tenant", "noisy neighbor", "isolation"),
                ["python", "architecture", "backend", "security"],
            ),
            "pillar_a_adaptive_aimd_concurrency": (
                ("aimd", "adaptive concurrency", "rate quota", "429", "backoff"),
                ["python", "api", "ai", "devops"],
            ),
            "pillar_a_canonical_prompt_cache": (
                ("prompt cache", "prompt caching", "cache", "caching", "deduplicat", "embedding", "embeddings", "content-addressed"),
                ["python", "sqlite", "ai", "performance"],
            ),
            "pillar_a_dag_tool_orchestrator": (
                ("dag", "dags", "graphlib", "topological", "orchestrat", "workflow graph"),
                ["python", "ai", "agents", "architecture"],
            ),
            "pillar_a_canary_shadow_scoring": (
                ("canary", "shadow", "shadow-traffic", "shadow traffic", "eval", "evaluation", "regression", "regressions", "difflib", "diff scoring"),
                ["python", "ai", "testing", "devops"],
            ),
        },
    },
    "pillar_b": {
        "label": PILLAR_META["pillar_b"]["label"],
        "commercial_fit_weight": 0.98,
        "default_blueprint": "pillar_b_multi_agent_sqlite_wal",
        "default_tags": ["python", "sqlite", "backend", "devops"],
        "keywords": {
            "sqlite": 0.38,
            "sqlite3": 0.38,
            "wal": 0.36,
            "write-ahead": 0.36,
            "begin immediate": 0.36,
            "database is locked": 0.36,
            "multi-agent": 0.28,
            "two processes": 0.30,
            "job queue": 0.34,
            "job queues": 0.34,
            "queue": 0.28,
            "queues": 0.28,
            "worker": 0.24,
            "cron": 0.32,
            "lease": 0.32,
            "leases": 0.32,
            "stale lock": 0.32,
            "stale-lock": 0.32,
            "dead-letter": 0.34,
            "dead letter": 0.34,
            "dlq": 0.34,
            "poison-pill": 0.34,
            "poison pill": 0.34,
            "token bucket": 0.34,
            "token-bucket": 0.34,
            "rate limiter": 0.30,
            "rate limiters": 0.30,
            "outbox": 0.36,
            "dual-write": 0.34,
            "split-brain": 0.32,
            "backup": 0.28,
            "snapshot": 0.26,
            "snapshots": 0.26,
            "quick_check": 0.34,
            "fts5": 0.38,
            "bm25": 0.38,
            "hybrid search": 0.32,
            "rag pipeline": 0.28,
            "rag eval": 0.28,
            "retrieval-augmented": 0.30,
            "retrieval": 0.24,
            "rollup": 0.32,
            "rollups": 0.32,
            "minute-bucket": 0.30,
            "bounded disk": 0.28,
            "bounded-disk": 0.28,
            "retention": 0.24,
            "telemetry": 0.24,
            "optimistic": 0.28,
            "optimistic lock": 0.32,
            "optimistic locking": 0.32,
            "compare-and-swap": 0.32,
            "cas": 0.28,
            "saga": 0.30,
            "sagas": 0.30,
            "checkpoint": 0.32,
            "checkpoints": 0.32,
            "starvation": 0.30,
            "vacuum": 0.26,
            "database": 0.20,
            "backend": 0.16,
            "scheduler": 0.22,
            "python": 0.14,
            "sql": 0.16,
            "concurrency": 0.20,
            "reliability": 0.18,
            "postgres": 0.22,
            "postgresql": 0.22,
            "redis": 0.24,
            "distributed lock": 0.28,
            "distributed system": 0.22,
            "distributed systems": 0.22,
            "distributed transaction": 0.28,
            "2pc": 0.26,
            "crontab": 0.30,
            "nack": 0.30,
            "wal_checkpoint": 0.34,
            "wal checkpoint": 0.34,
            "pragma quick check": 0.34,
            "sqlite quick check": 0.34,
            "vector search": 0.28,
            "vector db": 0.26,
            "vector index": 0.26,
            "state machine": 0.26,
            "state machines": 0.26,
        },
        "blueprint_keywords": {
            "pillar_b_multi_agent_sqlite_wal": (
                ("multi-agent", "two processes", "concurrent write", "sqlite wal", "shared state", "database is locked"),
                ["python", "sqlite", "ai", "agents"],
            ),
            "pillar_b_sqlite_wal_queue": (
                ("job queue", "job queues", "queue", "queues", "redis", "broker", "visibility timeout", "worker"),
                ["python", "sqlite", "database", "backend"],
            ),
            "pillar_b_idempotent_cron_leases": (
                ("cron", "lease", "leases", "flock", "overlapping", "stale lock", "stale-lock", "scheduler"),
                ["python", "devops", "sqlite", "automation"],
            ),
            "pillar_b_priority_backoff_dlq": (
                ("dead-letter", "dead letter", "dlq", "poison", "nack", "priority queue"),
                ["python", "sqlite", "architecture", "devops"],
            ),
            "pillar_b_token_bucket_sqlite": (
                ("token bucket", "token-bucket", "rate limiter", "rate limiters", "rate limiting", "upsert", "gateway"),
                ["python", "sqlite", "backend", "api"],
            ),
            "pillar_b_transactional_outbox_relay": (
                ("outbox", "dual-write", "split-brain", "atomic commit", "relay"),
                ["python", "sqlite", "architecture", "backend"],
            ),
            "pillar_b_online_backup_integrity": (
                ("backup", "snapshot", "snapshots", "quick_check", "pragma quick check", "integrity", "restore"),
                ["python", "sqlite", "devops", "database"],
            ),
            "pillar_b_fts5_bm25_hybrid_search": (
                ("fts5", "bm25", "hybrid search", "full-text", "rag pipeline", "retrieval-augmented", "retrieval", "vector search", "vector db", "vector index"),
                ["python", "sqlite", "ai", "search"],
            ),
            "pillar_b_sliding_window_rollup": (
                ("rollup", "rollups", "retention", "minute-bucket", "telemetry", "bounded-disk", "bounded disk"),
                ["python", "sqlite", "monitoring", "devops"],
            ),
            "pillar_b_cas_optimistic_workflow": (
                ("optimistic", "optimistic locking", "compare-and-swap", "cas", "saga", "sagas", "version counter"),
                ["python", "sqlite", "architecture", "programming"],
            ),
            "pillar_b_checkpoint_starvation_guard": (
                ("checkpoint", "checkpoints", "starvation", "wal bloat", "wal checkpoint", "truncate", "pragma"),
                ["python", "sqlite", "database", "devops"],
            ),
        },
    },
    "pillar_c": {
        "label": PILLAR_META["pillar_c"]["label"],
        "commercial_fit_weight": 0.96,
        "default_blueprint": "pillar_c_ai_api_abuse_guard",
        "default_tags": ["python", "security", "api", "sql"],
        "keywords": {
            "hmac": 0.38,
            "compare_digest": 0.38,
            "compare digest": 0.38,
            "constant-time": 0.34,
            "webhook": 0.34,
            "webhooks": 0.34,
            "replay": 0.32,
            "nonce": 0.34,
            "nonces": 0.34,
            "double-entry": 0.36,
            "double entry": 0.36,
            "ledger": 0.32,
            "ledgers": 0.32,
            "reconcil": 0.36,
            "refund": 0.28,
            "secret rotation": 0.36,
            "dual-key": 0.36,
            "escrow": 0.34,
            "escrow ledger": 0.34,
            "hold capture": 0.30,
            "hold-capture": 0.30,
            "two-phase": 0.26,
            "revenue split": 0.34,
            "revenue splits": 0.34,
            "largest-remainder": 0.34,
            "integer-cent": 0.30,
            "hash-chain": 0.36,
            "hash chain": 0.36,
            "tamper-evident": 0.34,
            "audit log": 0.30,
            "audit logs": 0.30,
            "out-of-order": 0.32,
            "fsm": 0.28,
            "finite state machine": 0.30,
            "event-rank": 0.30,
            "state guard": 0.28,
            "state guards": 0.28,
            "license token": 0.34,
            "license tokens": 0.34,
            "offline license": 0.34,
            "entitlement": 0.28,
            "offline entitlement": 0.34,
            "revocation": 0.28,
            "multi-currency": 0.34,
            "multicurrency": 0.34,
            "fx": 0.30,
            "settlement": 0.26,
            "clearing": 0.24,
            "sybil": 0.38,
            "abuse": 0.30,
            "multiple accounts": 0.34,
            "quota": 0.26,
            "api key": 0.26,
            "api keys": 0.26,
            "quota drain": 0.32,
            "drain queue": 0.30,
            "graceful drain": 0.30,
            "idempoten": 0.28,
            "security": 0.20,
            "stripe": 0.24,
            "billing": 0.24,
            "payment": 0.24,
            "sql": 0.16,
            "python": 0.14,
            "api": 0.14,
            "hash-chained": 0.36,
            "sha-256": 0.28,
            "sha256": 0.28,
            "secret rollover": 0.34,
            "signed claims": 0.34,
            "canonical signed claims": 0.34,
            "cidr": 0.30,
            "subnet": 0.30,
            "oauth": 0.24,
            "jwt": 0.24,
            "mtls": 0.24,
            "tls handshake": 0.22,
        },
        "blueprint_keywords": {
            "pillar_c_ai_api_abuse_guard": (
                ("sybil", "abuse", "multiple accounts", "quota", "api key", "api keys", "quota drain", "subnet", "cidr"),
                ["python", "ai", "security", "api"],
            ),
            "pillar_c_hmac_ledger": (
                ("hmac", "constant-time", "compare_digest", "compare digest", "double-entry", "double entry", "ledger", "ledgers"),
                ["python", "security", "sql", "backend"],
            ),
            "pillar_c_replay_nonce_dedup": (
                ("replay", "nonce", "nonces", "300s", "timestamp window", "dedup"),
                ["python", "security", "api", "database"],
            ),
            "pillar_c_reconciliation_audit": (
                ("reconcil", "missing webhook", "settlement csv", "compensating refund"),
                ["python", "sql", "architecture", "backend"],
            ),
            "pillar_c_dual_key_hmac_rotation": (
                ("rotation", "dual-key", "retiring key", "secret rollover"),
                ["python", "security", "api", "backend"],
            ),
            "pillar_c_escrow_hold_capture_ledger": (
                ("escrow", "hold", "capture", "hold capture", "authorization", "two-phase"),
                ["python", "sql", "backend", "architecture"],
            ),
            "pillar_c_tiered_revenue_split": (
                ("revenue split", "revenue splits", "largest-remainder", "hamilton", "integer-cent", "affiliate split"),
                ["python", "sql", "programming", "backend"],
            ),
            "pillar_c_hash_chained_audit_log": (
                ("hash-chain", "hash chain", "tamper-evident", "audit log", "audit logs", "sha-256"),
                ["python", "security", "sqlite", "backend"],
            ),
            "pillar_c_out_of_order_webhook_fsm": (
                ("out-of-order", "fsm", "finite state machine", "event-rank", "state guard", "state guards", "late webhook"),
                ["python", "api", "architecture", "security"],
            ),
            "pillar_c_offline_license_token": (
                ("license token", "license tokens", "offline license", "entitlement", "offline entitlement", "revocation", "signed claims", "canonical signed claims"),
                ["python", "security", "backend", "programming"],
            ),
            "pillar_c_fx_multicurrency_settlement": (
                ("multi-currency", "multicurrency", "fx", "currency", "clearing"),
                ["python", "sql", "architecture", "backend"],
            ),
        },
    },
}

OFFLINE_PILLAR_TREND_SEEDS: tuple[dict[str, Any], ...] = (
    {
        "title": "MCP stdio JSON-RPC Sandboxing and Tool-Call Guardrails in Pure Python",
        "summary": "Isolating untrusted MCP tool arguments and stdio sub-processes without external agent frameworks.",
        "source": "offline_trend_seed",
        "source_url": "https://docs.python.org/3/library/subprocess.html",
        "pillar": "pillar_a",
        "blueprint_key": "pillar_a_mcp_stdio_guard",
        "tags": ["python", "ai", "agents", "security"],
        "points": 145,
        "comments": 38,
    },
    {
        "title": "Idle-Chunk SSE Streaming Watchdogs and Partial JSON Recovery for LLM Routers",
        "summary": "Detecting mid-stream TCP hangs with monotonic chunk watchdogs and deterministic circuit breakers.",
        "source": "offline_trend_seed",
        "source_url": "https://docs.python.org/3/library/selectors.html",
        "pillar": "pillar_a",
        "blueprint_key": "pillar_a_streaming_sse_watchdog",
        "tags": ["python", "ai", "backend", "reliability"],
        "points": 118,
        "comments": 24,
    },
    {
        "title": "Adaptive AIMD Concurrency Control for Upstream HTTP 429 LLM Rate Quotas",
        "summary": "Converging on dynamic API throughput ceilings with additive-increase multiplicative-decrease windows.",
        "source": "offline_trend_seed",
        "source_url": "https://docs.python.org/3/library/urllib.request.html",
        "pillar": "pillar_a",
        "blueprint_key": "pillar_a_adaptive_aimd_concurrency",
        "tags": ["python", "api", "ai", "devops"],
        "points": 96,
        "comments": 19,
    },
    {
        "title": "Concurrent Multi-Agent Writes in SQLite WAL Without Database Locked Errors",
        "summary": "Serializing parallel agent state mutations cleanly via BEGIN IMMEDIATE and bounded busy_timeout.",
        "source": "offline_trend_seed",
        "source_url": "https://www.sqlite.org/wal.html",
        "pillar": "pillar_b",
        "blueprint_key": "pillar_b_multi_agent_sqlite_wal",
        "tags": ["python", "sqlite", "ai", "agents"],
        "points": 162,
        "comments": 44,
    },
    {
        "title": "Local Hybrid Search With SQLite FTS5 BM25 Triggers for Zero-Cost AI Agents",
        "summary": "Replacing external vector search tiers with pure SQLite FTS5 BM25 ranking and sync triggers.",
        "source": "offline_trend_seed",
        "source_url": "https://www.sqlite.org/fts5.html",
        "pillar": "pillar_b",
        "blueprint_key": "pillar_b_fts5_bm25_hybrid_search",
        "tags": ["python", "sqlite", "ai", "search"],
        "points": 124,
        "comments": 31,
    },
    {
        "title": "Eliminating Dual-Write Split-Brain With a SQLite WAL Transactional Outbox Relay",
        "summary": "Committing domain updates and outbound webhook tasks atomically inside one SQLite WAL transaction.",
        "source": "offline_trend_seed",
        "source_url": "https://www.sqlite.org/atomiccommit.html",
        "pillar": "pillar_b",
        "blueprint_key": "pillar_b_transactional_outbox_relay",
        "tags": ["python", "sqlite", "architecture", "backend"],
        "points": 94,
        "comments": 17,
    },
    {
        "title": "Blocking Multi-Account Sybil API Abuse and Subnet Quota Drain in Python",
        "summary": "Aggregating CIDR prefix spend caps with atomic SQLite idempotency ledgers for AI endpoints.",
        "source": "offline_trend_seed",
        "source_url": "https://docs.python.org/3/library/ipaddress.html",
        "pillar": "pillar_c",
        "blueprint_key": "pillar_c_ai_api_abuse_guard",
        "tags": ["python", "ai", "security", "api"],
        "points": 154,
        "comments": 49,
    },
    {
        "title": "Zero-Downtime Webhook Secret Rotation With Dual-Key Constant-Time HMAC Guards",
        "summary": "Validating overlapping signing keys via hmac.compare_digest and atomic SQLite replay nonces.",
        "source": "offline_trend_seed",
        "source_url": "https://docs.python.org/3/library/hmac.html",
        "pillar": "pillar_c",
        "blueprint_key": "pillar_c_dual_key_hmac_rotation",
        "tags": ["python", "security", "api", "backend"],
        "points": 112,
        "comments": 26,
    },
    {
        "title": "Tamper-Evident SHA-256 Hash-Chained Audit Logs in Double-Entry SQLite Ledgers",
        "summary": "Detecting silent row edits across immutable integer-cent journal postings with hash chains.",
        "source": "offline_trend_seed",
        "source_url": "https://docs.python.org/3/library/hashlib.html",
        "pillar": "pillar_c",
        "blueprint_key": "pillar_c_hash_chained_audit_log",
        "tags": ["python", "security", "sqlite", "sql"],
        "points": 88,
        "comments": 15,
    },
)


def _sanitize_external_text(raw: str, *, max_len: int = 140) -> str:
    """Strip HTML, Markdown links, raw URLs, unsafe formatting chars & banned slop."""
    txt = _HTML_TAG_RE.sub(" ", str(raw or ""))
    txt = _MD_LINK_CLEAN_RE.sub(r"\1", txt)
    txt = _RAW_URL_RE.sub(" ", txt)
    txt = _UNSAFE_PROSE_CHARS_RE.sub(" ", txt)
    for phrase in BANNED_SLOP_PHRASES:
        txt = re.sub(re.escape(phrase), " ", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\s+", " ", txt).strip(" -:;,.|")
    if len(txt) <= max_len:
        return txt
    clipped = txt[:max_len].rsplit(" ", 1)[0].strip(" -:;,.|")
    return clipped or txt[:max_len].strip()


def _normalize_https_url(raw_url: str, *, fallback: str = "") -> str:
    """Upgrade http:// -> https:// (e.g. arXiv Atom links) and block unsafe/storefront hosts."""
    candidate = str(raw_url or "").strip()
    if not candidate or any(ch in candidate for ch in (" ", "\n", "\r", "\t", "(", ")", "`", '"', "'")):
        return fallback
    low = candidate.lower()
    if low.startswith("http://"):
        candidate = "https://" + candidate[7:]
        low = candidate.lower()
    if not low.startswith("https://"):
        return fallback
    parsed = urllib.parse.urlparse(candidate)
    host = (parsed.hostname or "").strip().lower()
    if not host or host in {"example.com", "www.example.com", "localhost", "127.0.0.1"}:
        return fallback
    if any(phrase in low for phrase in BANNED_SLOP_PHRASES):
        return fallback
    if _is_recognized_storefront_host(host, set(STOREFRONT_HOSTS)):
        return fallback
    return candidate


def _safe_float(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, str) and not val.strip():
        return default
    try:
        num = float(val)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(num):
        return default
    return num


def _safe_int(val: Any, default: int = 0) -> int:
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, str) and not val.strip():
        return default
    try:
        num = float(val)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(num):
        return default
    return int(num)


def _default_http_get(url: str, timeout: float = REQUEST_TIMEOUT_SEC) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json, application/atom+xml, application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.1",
        },
        method="GET",
    )
    ctx = _SSL_CTX if url.lower().startswith("https://") else None
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        return resp.read(MAX_RESPONSE_BYTES)


def _fetch_with_backoff(
    url: str,
    http_get: Callable[[str, float], bytes],
    *,
    retries: int = 2,
    timeout: float = REQUEST_TIMEOUT_SEC,
    sleeper: Callable[[float], None] = time.sleep,
) -> bytes | None:
    for attempt in range(1, retries + 1):
        try:
            return http_get(url, timeout)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ValueError):
            if attempt < retries:
                sleeper(0.2 * attempt)
    return None


def _parse_timestamp_hours_ago(item: dict[str, Any], *, now_dt: datetime | None = None) -> float | None:
    now = now_dt or datetime.now(timezone.utc)
    for key in ("created_utc", "created_at_i"):
        raw_num = item.get(key)
        if raw_num is not None and raw_num != "" and not isinstance(raw_num, bool):
            try:
                ts = float(raw_num)
                if math.isfinite(ts) and ts > 0:
                    dt = datetime.fromtimestamp(ts, tz=timezone.utc)
                    return max(0.0, (now - dt).total_seconds() / 3600.0)
            except (TypeError, ValueError, OSError, OverflowError):
                pass

    for key in ("published_at", "published", "updated", "created_at", "pushed_at", "updated_at", "pubDate"):
        raw_str = str(item.get(key) or "").strip()
        if not raw_str:
            continue
        try:
            iso = raw_str[:-1] + "+00:00" if raw_str.endswith("Z") else raw_str
            dt = datetime.fromisoformat(iso)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return max(0.0, (now - dt.astimezone(timezone.utc)).total_seconds() / 3600.0)
        except ValueError:
            pass
        try:
            dt_rfc = parsedate_to_datetime(raw_str)
            if dt_rfc.tzinfo is None:
                dt_rfc = dt_rfc.replace(tzinfo=timezone.utc)
            return max(0.0, (now - dt_rfc.astimezone(timezone.utc)).total_seconds() / 3600.0)
        except (TypeError, ValueError, IndexError):
            pass
    return None


def _recency_multiplier(age_hours: float | None) -> float:
    if age_hours is None:
        return 0.85
    if age_hours <= 24.0:
        return 1.0
    if age_hours <= 72.0:
        return 0.90
    if age_hours <= 168.0:
        return 0.78
    if age_hours <= 720.0:
        return 0.65
    return 0.55


_STEM_PREFIX_KEYWORDS: tuple[str, ...] = (
    "orchestrat",
    "hallucinat",
    "deduplicat",
    "reconcil",
    "idempoten",
    "sandbox",
)


def _keyword_present(text: str, keyword: str) -> bool:
    kw = keyword.strip().lower()
    if not kw:
        return False
    # Use word boundary at start and end when keyword begins/ends with alnum to avoid false positives (e.g. "ai" in "daily")
    prefix = r"\b" if kw[0].isalnum() else ""
    suffix = r"\b" if kw[-1].isalnum() and not kw.endswith(_STEM_PREFIX_KEYWORDS) else ""
    pattern = f"{prefix}{re.escape(kw)}{suffix}"
    return re.search(pattern, text) is not None


def _build_hook_title(raw_title: str, item: dict[str, Any]) -> str:
    explicit = _sanitize_external_text(str(item.get("hook_title") or ""), max_len=96)
    if len(explicit) >= 15:
        return explicit[:96].rstrip()
    clean = _sanitize_external_text(raw_title, max_len=96)
    clean = _SHOW_PREFIX_RE.sub("", clean).strip(" -:;,.|")
    if not clean:
        return "Production Python and AI Reliability Engineering Benchmark"
    if len(clean) >= 24:
        if len(clean) <= 96:
            return clean
        clipped = clean[:96].rsplit(" ", 1)[0].strip(" -:;,.|")
        return clipped or clean[:96].strip()
    return f"{clean}: Pure Python Reliability Benchmark"[:96].rstrip()


def _extract_raw_engagement(item: dict[str, Any]) -> float:
    pts = max(
        0.0,
        _safe_float(item.get("points"), 0.0),
        _safe_float(item.get("ups"), 0.0),
        _safe_float(item.get("upvotes"), 0.0),
    )
    stars = max(
        0.0,
        _safe_float(item.get("stars"), 0.0),
        _safe_float(item.get("stargazers_count"), 0.0),
    )
    reacts = max(
        0.0,
        _safe_float(item.get("reactions"), 0.0),
        _safe_float(item.get("public_reactions_count"), 0.0),
        _safe_float(item.get("positive_reactions_count"), 0.0),
    )
    comms = max(
        0.0,
        _safe_float(item.get("comments"), 0.0),
        _safe_float(item.get("num_comments"), 0.0),
        _safe_float(item.get("comments_count"), 0.0),
    )
    explicit_eng = max(0.0, _safe_float(item.get("engagement"), 0.0))
    return pts + stars * 0.5 + reacts * 1.4 + comms * 1.2 + explicit_eng


def score_trend_candidate(item: dict[str, Any]) -> dict[str, Any]:
    """Score a raw trend candidate by Developer Trend Velocity x Fit to Pillars A/B/C."""
    raw_title = str(item.get("title") or "").strip()
    clean_title = _sanitize_external_text(raw_title, max_len=120)
    raw_summary = str(item.get("summary") or item.get("description") or raw_title).strip()
    clean_summary = _sanitize_external_text(raw_summary, max_len=140)
    if not clean_summary:
        clean_summary = clean_title or "Production Python and AI reliability benchmark"

    source = str(item.get("source") or "trend_research").strip() or "trend_research"
    source_url = _normalize_https_url(
        str(item.get("source_url") or item.get("url") or ""),
        fallback="https://docs.python.org/3/",
    )

    raw_tags = item.get("tags") or item.get("tag_list") or item.get("topics") or []
    if isinstance(raw_tags, str):
        raw_tags = [t.strip() for t in raw_tags.split(",") if t.strip()]
    tag_words = [str(t).strip().lower() for t in raw_tags if str(t).strip()]

    low_title = clean_title.lower()
    explicit_zero = bool(item.get("is_zero_trend"))
    is_fluff = not clean_title or len(clean_title) < 8 or any(pat in low_title for pat in _FLUFF_TITLE_PATTERNS)

    # 1. Trend Velocity (0.0 .. 100.0)
    age_hours = _parse_timestamp_hours_ago(item)
    recency_mult = _recency_multiplier(age_hours)
    raw_eng = _extract_raw_engagement(item)

    explicit_vel = item.get("trend_velocity") if "trend_velocity" in item else item.get("velocity")
    base_v = _safe_float(item.get("feed_baseline"), 0.0)
    if explicit_zero or is_fluff:
        trend_velocity = 0.0
    elif explicit_vel is not None:
        v_num = _safe_float(explicit_vel, 0.0)
        trend_velocity = 0.0 if v_num <= 0.0 else min(100.0, round(v_num * recency_mult, 4))
    elif raw_eng > 0.0:
        trend_velocity = min(100.0, round(22.0 * math.log1p(raw_eng) * recency_mult, 4))
    elif base_v > 0.0:
        trend_velocity = min(100.0, round(base_v * recency_mult, 4))
    else:
        trend_velocity = 0.0

    # 2. Pillar Fit (0.0 .. 1.0) & Blueprint Mapping (strictly across existing 33 keys)
    # Evaluate anchor & pillar fit ONLY from title + summary; author/upstream tags
    # (e.g. DEV.to ?tag=python) must never unlock an off-topic post.
    title_summary_text = f"{clean_title} {clean_summary}".lower()
    has_rag_ai = (
        _keyword_present(title_summary_text, "rag")
        and not _keyword_present(title_summary_text, "rag doll")
        and any(_keyword_present(title_summary_text, ctx) for ctx in _RAG_CONTEXT_KEYWORDS)
    )
    has_wal_db = (
        _keyword_present(title_summary_text, "wal")
        and not _keyword_present(title_summary_text, "wal-mart")
        and any(_keyword_present(title_summary_text, ctx) for ctx in _WAL_CONTEXT_KEYWORDS)
    )
    has_circuit_breaker_tech = False
    if (
        _keyword_present(title_summary_text, "circuit breaker")
        or _keyword_present(title_summary_text, "circuit breakers")
    ):
        has_cb_homonym = any(
            _keyword_present(title_summary_text, marker) for marker in _CIRCUIT_BREAKER_HOMONYM_MARKERS
        )
        has_cb_corroborator = any(
            _keyword_present(title_summary_text, corr) for corr in _CIRCUIT_BREAKER_SOFTWARE_CORROBORATORS
        )
        has_circuit_breaker_tech = (not has_cb_homonym) and has_cb_corroborator

    has_tech_anchor = bool(
        has_rag_ai
        or has_wal_db
        or has_circuit_breaker_tech
        or any(_keyword_present(title_summary_text, anchor) for anchor in _STRONG_DEV_ANCHORS)
    )
    has_lease_context = not _keyword_present(title_summary_text, "real estate") and any(
        _keyword_present(title_summary_text, ctx) for ctx in _LEASE_CONTEXT_KEYWORDS
    )
    has_commerce_tech_context = any(
        _keyword_present(title_summary_text, ctx) for ctx in _COMMERCE_TECH_CONTEXT_KEYWORDS
    )

    requested_pillar = str(item.get("pillar") or "").strip()
    requested_bp = str(item.get("blueprint_key") or "").strip()

    pillar_scores: dict[str, float] = {}
    for p_key, profile in PILLAR_TREND_PROFILES.items():
        if not has_tech_anchor:
            pillar_scores[p_key] = 0.0
            continue
        kw_weights: dict[str, float] = profile["keywords"]
        matched_weight = 0.0
        match_count = 0
        for kw, weight in kw_weights.items():
            if p_key == "pillar_b" and kw in {"lease", "leases"} and not has_lease_context:
                continue
            if p_key == "pillar_c" and kw in _CONTEXT_GATED_COMMERCE_KEYWORDS and not has_commerce_tech_context:
                continue
            if _keyword_present(title_summary_text, kw):
                matched_weight += float(weight)
                match_count += 1
        if (
            p_key == "pillar_b"
            and has_rag_ai
            and not any(
                _keyword_present(title_summary_text, rk)
                for rk in ("rag pipeline", "rag eval", "retrieval-augmented")
            )
        ):
            matched_weight += 0.26
            match_count += 1
        # Boost slightly when multiple distinct domain keywords align
        if match_count >= 2:
            matched_weight += 0.08 * min(4, match_count - 1)
        fit = min(1.0, matched_weight * float(profile["commercial_fit_weight"]))
        pillar_scores[p_key] = round(fit, 4)

    if requested_pillar in PILLAR_TREND_PROFILES:
        chosen_pillar = requested_pillar
        pillar_fit = pillar_scores[chosen_pillar]
        if pillar_fit <= 0.0 and has_tech_anchor and requested_bp in VALID_BLUEPRINTS_BY_PILLAR[chosen_pillar]:
            pillar_fit = 0.72
    else:
        chosen_pillar = max(
            ("pillar_a", "pillar_b", "pillar_c"),
            key=lambda p: (pillar_scores[p], PILLAR_TREND_PROFILES[p]["commercial_fit_weight"]),
        )
        pillar_fit = pillar_scores[chosen_pillar]

    if requested_bp in VALID_BLUEPRINT_KEYS and (
        requested_pillar not in PILLAR_TREND_PROFILES or requested_bp in VALID_BLUEPRINTS_BY_PILLAR[chosen_pillar]
    ):
        if requested_pillar not in PILLAR_TREND_PROFILES:
            for p_k, bps in VALID_BLUEPRINTS_BY_PILLAR.items():
                if requested_bp in bps:
                    chosen_pillar = p_k
                    break
            pillar_fit = pillar_scores[chosen_pillar]
        chosen_bp = requested_bp
        chosen_tags = list(PILLAR_TREND_PROFILES[chosen_pillar]["blueprint_keywords"][chosen_bp][1])
    else:
        bp_map: dict[str, tuple[tuple[str, ...], list[str]]] = PILLAR_TREND_PROFILES[chosen_pillar]["blueprint_keywords"]
        best_bp = PILLAR_TREND_PROFILES[chosen_pillar]["default_blueprint"]
        best_hits = -1
        for bp_key, (bp_kws, _bp_tags) in bp_map.items():
            hits = sum(1 for kw in bp_kws if _keyword_present(title_summary_text, kw))
            if hits > best_hits:
                best_hits = hits
                best_bp = bp_key
        chosen_bp = best_bp
        chosen_tags = list(bp_map[chosen_bp][1])

    # Merge normalized item tags (excluding low-CTR "fintech") without exceeding 4 tags
    filtered_raw_tags = [t for t in tag_words if t != "fintech"]
    merged_tags = sanitize_devto_tags([*filtered_raw_tags[:2], *chosen_tags])[:4]

    if pillar_fit <= 0.0 or trend_velocity <= 0.0:
        composite_score = 0.0
        is_zero_trend = True
        scaled_score = 0
    else:
        composite_score = round(trend_velocity * pillar_fit, 4)
        is_zero_trend = composite_score <= 0.0
        scaled_score = 0 if is_zero_trend else max(270, min(400, 270 + round(composite_score * 1.3)))

    return {
        "title": clean_title,
        "hook_title": _build_hook_title(raw_title, item),
        "summary": clean_summary,
        "source": source,
        "source_url": source_url,
        "pillar": chosen_pillar,
        "blueprint_key": chosen_bp,
        "tags": merged_tags,
        "trend_velocity": round(trend_velocity, 4),
        "pillar_fit": round(pillar_fit, 4),
        "composite_score": composite_score,
        "scaled_score": scaled_score,
        "is_zero_trend": bool(is_zero_trend),
    }


def _atom_entry_link(entry: ET.Element) -> str:
    links = entry.findall(f"{ATOM_NS}link") + entry.findall("link")
    for link_el in links:
        rel = (link_el.attrib.get("rel") or "alternate").strip().lower()
        href = (link_el.attrib.get("href") or link_el.text or "").strip()
        if rel == "alternate" and href:
            return href
    for link_el in links:
        href = (link_el.attrib.get("href") or link_el.text or "").strip()
        if href:
            return href
    return ""


def _atom_or_rss_items(xml_bytes: bytes, *, source_name: str, feed_baseline: float) -> list[dict[str, Any]]:
    try:
        root = ET.fromstring(xml_bytes.decode("utf-8", errors="replace"))
    except ET.ParseError:
        return []

    items: list[dict[str, Any]] = []
    # 1. Atom entries
    atom_entries = root.findall(f".//{ATOM_NS}entry") + root.findall(".//entry")
    seen_els: set[int] = set()
    for entry in atom_entries:
        if id(entry) in seen_els:
            continue
        seen_els.add(id(entry))
        try:
            title = (
                entry.findtext(f"{ATOM_NS}title")
                or entry.findtext("title")
                or ""
            ).strip()
            summary = (
                entry.findtext(f"{ATOM_NS}summary")
                or entry.findtext(f"{ATOM_NS}content")
                or entry.findtext("summary")
                or entry.findtext("content")
                or title
            ).strip()
            raw_link = _atom_entry_link(entry) or (
                entry.findtext(f"{ATOM_NS}id") or entry.findtext("id") or ""
            ).strip()
            published = (
                entry.findtext(f"{ATOM_NS}published")
                or entry.findtext(f"{ATOM_NS}updated")
                or entry.findtext("published")
                or entry.findtext("updated")
                or ""
            ).strip()
            cats = [
                (c.attrib.get("term") or "").strip()
                for c in (entry.findall(f"{ATOM_NS}category") + entry.findall("category"))
                if (c.attrib.get("term") or "").strip()
            ]
            norm_url = _normalize_https_url(raw_link)
            if not title or not norm_url:
                continue
            items.append(
                {
                    "title": title,
                    "summary": summary,
                    "source": source_name,
                    "source_url": norm_url,
                    "published_at": published,
                    "tags": cats,
                    "feed_baseline": feed_baseline,
                }
            )
        except (ValueError, TypeError, KeyError, AttributeError):
            continue

    if items:
        return items

    # 2. RSS 2.0 items
    for item_el in root.findall("./channel/item"):
        try:
            title = (item_el.findtext("title") or "").strip()
            desc = (item_el.findtext("description") or title).strip()
            link = (item_el.findtext("link") or "").strip()
            pub = (item_el.findtext("pubDate") or "").strip()
            cats = [
                (c.text or "").strip()
                for c in item_el.findall("category")
                if (c.text or "").strip()
            ]
            norm_url = _normalize_https_url(link)
            if not title or not norm_url:
                continue
            items.append(
                {
                    "title": title,
                    "summary": desc,
                    "source": source_name,
                    "source_url": norm_url,
                    "published_at": pub,
                    "tags": cats,
                    "feed_baseline": feed_baseline,
                }
            )
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    return items


def _fetch_hn_algolia(
    http_get: Callable[[str, float], bytes],
    sleeper: Callable[[float], None],
) -> tuple[bool, list[dict[str, Any]]]:
    query = urllib.parse.quote(
        'Python OR "AI agent" OR LLM OR MCP OR SQLite OR webhook OR "rate limit" OR "circuit breaker"'
    )
    url = f"https://hn.algolia.com/api/v1/search?tags=story&numericFilters=points%3E20&hitsPerPage=15&query={query}"
    raw = _fetch_with_backoff(url, http_get, sleeper=sleeper)
    if not raw:
        return False, []
    try:
        payload = json.loads(raw.decode("utf-8", errors="replace"))
    except (json.JSONDecodeError, ValueError, TypeError):
        return False, []
    if not isinstance(payload, dict):
        return False, []
    hits = payload.get("hits")
    if not isinstance(hits, list):
        return False, []

    out: list[dict[str, Any]] = []
    for hit in hits[:15]:
        if not isinstance(hit, dict):
            continue
        try:
            title = str(hit.get("title") or "").strip()
            if not title:
                continue
            obj_id = str(hit.get("objectID") or "0").strip()
            fallback_url = f"https://news.ycombinator.com/item?id={obj_id}"
            url_val = _normalize_https_url(str(hit.get("url") or ""), fallback=fallback_url)
            out.append(
                {
                    "title": title,
                    "summary": f"Hacker News discussion on {title}",
                    "source": "hn_algolia",
                    "source_url": url_val,
                    "points": _safe_int(hit.get("points"), 0),
                    "comments": _safe_int(hit.get("num_comments"), 0),
                    "created_at": hit.get("created_at") or "",
                    "created_at_i": hit.get("created_at_i"),
                    "tags": [],
                }
            )
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    return True, out


def _fetch_reddit_dev(
    http_get: Callable[[str, float], bytes],
    sleeper: Callable[[float], None],
) -> tuple[bool, list[dict[str, Any]]]:
    any_ok = False
    out: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for sub in REDDIT_SUBREDDITS:
        json_url = f"https://www.reddit.com/r/{sub}/hot.json?limit=10"
        raw_json = _fetch_with_backoff(json_url, http_get, sleeper=sleeper)
        parsed_json_items: list[dict[str, Any]] = []
        if raw_json:
            try:
                payload = json.loads(raw_json.decode("utf-8", errors="replace"))
                children = (
                    payload.get("data", {}).get("children", [])
                    if isinstance(payload, dict) and isinstance(payload.get("data"), dict)
                    else []
                )
                if isinstance(children, list) and children:
                    any_ok = True
                    for child in children[:10]:
                        try:
                            d = child.get("data") if isinstance(child, dict) else None
                            if not isinstance(d, dict) or d.get("stickied") or d.get("over_18"):
                                continue
                            title = str(d.get("title") or "").strip()
                            permalink = str(d.get("permalink") or "").strip()
                            if permalink.startswith("/"):
                                thread_url = f"https://www.reddit.com{permalink}"
                            else:
                                thread_url = str(d.get("url") or f"https://www.reddit.com/r/{sub}/").strip()
                            norm_url = _normalize_https_url(thread_url, fallback=f"https://www.reddit.com/r/{sub}/")
                            if not title or norm_url in seen_urls:
                                continue
                            seen_urls.add(norm_url)
                            selftext = str(d.get("selftext") or "").strip()
                            raw_ups = d.get("ups") if d.get("ups") is not None else d.get("score")
                            parsed_json_items.append(
                                {
                                    "title": title,
                                    "summary": selftext[:240] if selftext else f"Reddit community discussion on {title}",
                                    "source": "reddit_json",
                                    "source_url": norm_url,
                                    "ups": _safe_int(raw_ups, 0),
                                    "comments": _safe_int(d.get("num_comments"), 0),
                                    "created_utc": d.get("created_utc"),
                                    "tags": [],
                                }
                            )
                        except (ValueError, TypeError, KeyError, AttributeError):
                            continue
            except (json.JSONDecodeError, AttributeError, TypeError, ValueError):
                parsed_json_items = []

        if parsed_json_items:
            out.extend(parsed_json_items)
            if any(it.get("ups", 0) > 0 or it.get("comments", 0) > 0 for it in parsed_json_items):
                continue

        # Atom .rss fallback whenever .json fails, is blocked, is unparseable, or yields no positive-engagement items
        rss_url = f"https://www.reddit.com/r/{sub}/hot.rss?limit=10"
        raw_rss = _fetch_with_backoff(rss_url, http_get, sleeper=sleeper)
        if raw_rss:
            rss_items = _atom_or_rss_items(raw_rss, source_name="reddit_rss", feed_baseline=52.0)
            if rss_items:
                any_ok = True
                for item in rss_items:
                    if item["source_url"] not in seen_urls:
                        seen_urls.add(item["source_url"])
                        item["tags"] = []
                        out.append(item)

    return any_ok, out


def _fetch_arxiv_atom(
    http_get: Callable[[str, float], bytes],
    sleeper: Callable[[float], None],
) -> tuple[bool, list[dict[str, Any]]]:
    url = (
        "https://export.arxiv.org/api/query?"
        "search_query=cat:cs.AI+OR+cat:cs.SE+OR+cat:cs.DC"
        "&sortBy=submittedDate&sortOrder=descending&max_results=16"
    )
    raw = _fetch_with_backoff(url, http_get, sleeper=sleeper)
    if not raw:
        return False, []
    items = _atom_or_rss_items(raw, source_name="arxiv_atom", feed_baseline=56.0)
    if not items:
        return False, []
    for item in items:
        # Ensure arXiv URLs are strictly https:// and keep arXiv category codes separate from keyword scoring
        item["source_url"] = _normalize_https_url(item["source_url"], fallback="https://arxiv.org/")
        item["arxiv_categories"] = list(item.get("tags") or [])
        item["tags"] = []
    return True, items


def _fetch_github_rest(
    http_get: Callable[[str, float], bytes],
    sleeper: Callable[[float], None],
) -> tuple[bool, list[dict[str, Any]]]:
    q = urllib.parse.quote("language:python (mcp OR ai-agent OR agentic OR sqlite OR webhook)")
    url = f"https://api.github.com/search/repositories?q={q}&sort=stars&order=desc&per_page=8"
    raw = _fetch_with_backoff(url, http_get, sleeper=sleeper)
    if not raw:
        return False, []
    try:
        payload = json.loads(raw.decode("utf-8", errors="replace"))
    except (json.JSONDecodeError, ValueError, TypeError):
        return False, []
    if not isinstance(payload, dict):
        return False, []
    repos = payload.get("items")
    if not isinstance(repos, list):
        return False, []

    out: list[dict[str, Any]] = []
    for repo in repos[:8]:
        if not isinstance(repo, dict):
            continue
        try:
            full_name = str(repo.get("full_name") or "").strip()
            desc = str(repo.get("description") or "").strip()
            html_url = _normalize_https_url(str(repo.get("html_url") or ""))
            if not full_name or not html_url:
                continue
            raw_topics = repo.get("topics")
            topics = [str(t) for t in raw_topics if str(t).strip()] if isinstance(raw_topics, list) else []
            out.append(
                {
                    "title": f"{full_name}: {desc}" if desc else full_name,
                    "summary": desc or f"GitHub repository {full_name}",
                    "source": "github_rest",
                    "source_url": html_url,
                    "stars": _safe_int(repo.get("stargazers_count"), 0),
                    "comments": _safe_int(repo.get("forks_count"), 0),
                    "updated_at": repo.get("pushed_at") or repo.get("updated_at") or "",
                    "tags": topics,
                }
            )
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    return True, out


def _fetch_pypi_rss(
    http_get: Callable[[str, float], bytes],
    sleeper: Callable[[float], None],
) -> tuple[bool, list[dict[str, Any]]]:
    url = "https://pypi.org/rss/updates.xml"
    raw = _fetch_with_backoff(url, http_get, sleeper=sleeper)
    if not raw:
        return False, []
    items = _atom_or_rss_items(raw, source_name="pypi_rss", feed_baseline=48.0)
    return bool(items), items[:12]


def _fetch_devto_api(
    http_get: Callable[[str, float], bytes],
    sleeper: Callable[[float], None],
) -> tuple[bool, list[dict[str, Any]]]:
    any_ok = False
    out: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for tag in ("python", "ai"):
        url = f"https://dev.to/api/articles?tag={tag}&top=7&per_page=10"
        raw = _fetch_with_backoff(url, http_get, sleeper=sleeper)
        if not raw:
            continue
        try:
            items = json.loads(raw.decode("utf-8", errors="replace"))
        except (json.JSONDecodeError, ValueError, TypeError):
            continue
        if not isinstance(items, list):
            continue
        any_ok = True
        for item in items[:10]:
            if not isinstance(item, dict):
                continue
            try:
                title = str(item.get("title") or "").strip()
                user_obj = item.get("user") if isinstance(item.get("user"), dict) else {}
                author_user = str(user_obj.get("username") or "").strip().lower()
                art_url = _normalize_https_url(str(item.get("url") or item.get("canonical_url") or ""))
                if not title or not art_url or art_url in seen_urls:
                    continue
                if author_user in _SELF_AUTHOR_TOKENS or any(tok in art_url.lower() for tok in _SELF_AUTHOR_TOKENS):
                    continue
                seen_urls.add(art_url)
                raw_tag_list = item.get("tag_list")
                if isinstance(raw_tag_list, list):
                    tag_list = [str(t) for t in raw_tag_list if str(t).strip()]
                elif isinstance(item.get("tags"), str):
                    tag_list = [t.strip() for t in item["tags"].split(",") if t.strip()]
                else:
                    tag_list = []
                raw_reacts = item.get("public_reactions_count")
                if raw_reacts is None:
                    raw_reacts = item.get("positive_reactions_count")
                out.append(
                    {
                        "title": title,
                        "summary": str(item.get("description") or title),
                        "source": "devto_trending",
                        "source_url": art_url,
                        "reactions": _safe_int(raw_reacts, 0),
                        "comments": _safe_int(item.get("comments_count"), 0),
                        "published_at": item.get("published_at") or "",
                        "tags": tag_list,
                    }
                )
            except (ValueError, TypeError, KeyError, AttributeError):
                continue
    return any_ok, out


def _fetch_python_blog_rss(
    http_get: Callable[[str, float], bytes],
    sleeper: Callable[[float], None],
) -> tuple[bool, list[dict[str, Any]]]:
    url = "https://blog.python.org/feeds/posts/default"
    raw = _fetch_with_backoff(url, http_get, sleeper=sleeper)
    if not raw:
        return False, []
    items = _atom_or_rss_items(raw, source_name="python_blog_rss", feed_baseline=50.0)
    return bool(items), items[:8]


def _candidate_to_signal(cand: dict[str, Any], now_iso: str) -> TopicSignal:
    return TopicSignal(
        pillar=cand["pillar"],
        title=cand["hook_title"],
        source=cand["source"],
        source_url=cand["source_url"],
        score=int(cand["scaled_score"]),
        tags=list(cand["tags"][:4]),
        summary=cand["summary"],
        blueprint_key=cand["blueprint_key"],
        discovered_at=now_iso,
    ).with_defaults(now_iso)


def _select_balanced_candidates(candidates: list[dict[str, Any]], *, limit: int, pillar: str | None) -> list[dict[str, Any]]:
    ordered = sorted(
        candidates,
        key=lambda c: (-float(c["composite_score"]), -float(c["trend_velocity"]), c["hook_title"]),
    )
    deduped: list[dict[str, Any]] = []
    seen_fps: set[str] = set()
    now_iso = utc_now_iso()
    for cand in ordered:
        sig = _candidate_to_signal(cand, now_iso)
        if sig.fingerprint in seen_fps:
            continue
        seen_fps.add(sig.fingerprint)
        deduped.append(cand)

    if limit <= 0:
        return []
    if pillar is not None or limit < 3:
        return deduped[:limit]

    picked: list[dict[str, Any]] = []
    picked_ids: set[int] = set()
    for p_key in ("pillar_a", "pillar_b", "pillar_c"):
        for idx, cand in enumerate(deduped):
            if cand["pillar"] == p_key and idx not in picked_ids:
                picked.append(cand)
                picked_ids.add(idx)
                break
    for idx, cand in enumerate(deduped):
        if len(picked) >= limit:
            break
        if idx not in picked_ids:
            picked.append(cand)
            picked_ids.add(idx)

    picked.sort(key=lambda c: (-float(c["composite_score"]), -float(c["trend_velocity"]), c["hook_title"]))
    return picked[:limit]


def research_market_trends(
    offline: bool = False,
    pillar: str | None = None,
    limit: int = 12,
    *,
    http_get: Callable[[str, float], bytes] | None = None,
    sleeper: Callable[[float], None] | None = None,
) -> dict[str, Any]:
    """Harvest, score, zero-trend-filter, and bridge developer & AI-engineering trends onto Pillars A/B/C."""
    if pillar not in {None, "pillar_a", "pillar_b", "pillar_c"}:
        raise ValueError(f"Unsupported pillar filter {pillar!r}; expected None or one of pillar_a, pillar_b, pillar_c")

    getter = http_get or _default_http_get
    sleep_fn = sleeper or time.sleep
    now_iso = utc_now_iso()

    if offline:
        scored_offline = [score_trend_candidate(seed) for seed in OFFLINE_PILLAR_TREND_SEEDS]
        total_raw = len(scored_offline)
        filtered_zero = sum(1 for c in scored_offline if c["is_zero_trend"] or c["composite_score"] <= 0.0)
        viable = [
            c
            for c in scored_offline
            if not c["is_zero_trend"]
            and c["composite_score"] > 0.0
            and (pillar is None or c["pillar"] == pillar)
        ]
        selected = _select_balanced_candidates(viable, limit=limit, pillar=pillar)
        signals = [_candidate_to_signal(c, now_iso) for c in selected]
        return {
            "ok": True,
            "mode": "offline",
            "pillar_filter": pillar,
            "total_raw": total_raw,
            "filtered_zero_trend": filtered_zero,
            "candidates": selected,
            "signals": signals,
        }

    fetchers = (
        _fetch_hn_algolia,
        _fetch_reddit_dev,
        _fetch_arxiv_atom,
        _fetch_github_rest,
        _fetch_pypi_rss,
        _fetch_devto_api,
        _fetch_python_blog_rss,
    )
    raw_items: list[dict[str, Any]] = []
    feeds_succeeded = 0
    for fetcher in fetchers:
        try:
            ok_flag, items = fetcher(getter, sleep_fn)
            if ok_flag:
                feeds_succeeded += 1
            raw_items.extend(items)
        except Exception:
            continue

    scored_live = [score_trend_candidate(item) for item in raw_items]
    total_raw = len(scored_live)
    filtered_zero = sum(1 for c in scored_live if c["is_zero_trend"] or c["composite_score"] <= 0.0)
    viable_live = [
        c
        for c in scored_live
        if not c["is_zero_trend"]
        and c["composite_score"] > 0.0
        and (pillar is None or c["pillar"] == pillar)
    ]

    if not viable_live:
        scored_fallback = [score_trend_candidate(seed) for seed in OFFLINE_PILLAR_TREND_SEEDS]
        viable_fb = [
            c
            for c in scored_fallback
            if not c["is_zero_trend"]
            and c["composite_score"] > 0.0
            and (pillar is None or c["pillar"] == pillar)
        ]
        selected = _select_balanced_candidates(viable_fb, limit=limit, pillar=pillar)
        signals = [_candidate_to_signal(c, now_iso) for c in selected]
        return {
            "ok": True,
            "mode": "offline",
            "pillar_filter": pillar,
            "total_raw": total_raw,
            "filtered_zero_trend": filtered_zero,
            "candidates": selected,
            "signals": signals,
        }

    mode = "live"
    merged_viable = list(viable_live)
    if feeds_succeeded < len(fetchers) and len(merged_viable) < limit:
        scored_fallback = [score_trend_candidate(seed) for seed in OFFLINE_PILLAR_TREND_SEEDS]
        for c in scored_fallback:
            if not c["is_zero_trend"] and c["composite_score"] > 0.0 and (pillar is None or c["pillar"] == pillar):
                merged_viable.append(c)
        mode = "hybrid"

    selected = _select_balanced_candidates(merged_viable, limit=limit, pillar=pillar)
    signals = [_candidate_to_signal(c, now_iso) for c in selected]
    return {
        "ok": True,
        "mode": mode,
        "pillar_filter": pillar,
        "total_raw": total_raw,
        "filtered_zero_trend": filtered_zero,
        "candidates": selected,
        "signals": signals,
    }
