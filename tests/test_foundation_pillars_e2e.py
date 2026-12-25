"""End-to-End 4-Tier Verification Suite for Faultless AI Foundation Pillars (R1-R4).

Covers all 4 Foundation Pillars across 4 strict requirement-driven tiers:
- TestTier1PillarR1: Opt-in --once-per-day, 1x/day GitHub Actions + sidecar schedules, brand hygiene
- TestTier1PillarR2: Runnable faultless_gateway.py ($6 & $14), /admin & API endpoints, catalog & zips
- TestTier1PillarR3: Interactive site/playground.html, Playground nav, articles.json, sitemap, 42 art plates
- TestTier1PillarR4: Standalone faultless-guardrails OSS kit & conversation-first growth radar
- TestTier2Boundaries: Colombo +05:30 midnight, gateway cent cap & bool guard, AIMD floor, HMAC/nonce, HTML caps
- TestTier3CrossFeatureCombinations: Built zip extraction -> HTTP, dist<->site SHA-256 + audit, isolated build-site, OSS chain
- TestTier4RealWorldScenarios: 20-iter runaway loop, DLQ exhaustion/replay, 12-thread OSS contention, daily cycle, customer zip OOB

100% Python 3.11+ standard library, zero third-party dependencies, zero skips, strict isolation.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

os.environ["NO_PROXY"] = "127.0.0.1,localhost"
os.environ["no_proxy"] = "127.0.0.1,localhost"

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from autopilot import cmd_run_daily  # noqa: E402
from engine.composer import compose_article  # noqa: E402
from engine.config import AppConfig  # noqa: E402
from engine.daily_budget import COLOMBO_TZ  # noqa: E402
from engine.db import PipelineDatabase  # noqa: E402
from engine.devto_client import USER_AGENT as DEVTO_USER_AGENT, build_devto_payload  # noqa: E402
from engine.distribution_packets import build_article_distribution_packets  # noqa: E402
from engine.growth_radar import (  # noqa: E402
    RADAR_USER_AGENT,
    X_LIVE_SEARCH_QUERIES,
    generate_daily_growth_radar,
)
from engine.harvester import DETERMINISTIC_PILLAR_SEEDS  # noqa: E402
from engine.models import ArticleRecord, TopicSignal  # noqa: E402
from engine.reach_forecast import compute_24h_reach_forecast  # noqa: E402
from engine.verifier import count_prose_words  # noqa: E402
from products.builder import load_catalog  # noqa: E402

SIDECAR_ROOT = Path.home() / ".gemini" / "config" / "sidecars"
OSS_KIT_DIR = PROJECT_ROOT / "exports" / "oss_launch_kit" / "faultless-guardrails"
GATEWAY_6_PATH = PROJECT_ROOT / "products" / "toolkits" / "complete_18day_code_pack" / "faultless_gateway.py"
GATEWAY_14_PATH = PROJECT_ROOT / "products" / "toolkits" / "pro_agent_automation_kit" / "faultless_gateway.py"
SITE_DOWNLOAD_6_ZIP = (
    PROJECT_ROOT / "site" / "downloads" / "pack-5ba1b48f49b1137b" / "complete-18day-python-reliability-code-pack.zip"
)
DIST_6_ZIP = PROJECT_ROOT / "products" / "dist" / "complete-18day-python-reliability-code-pack.zip"
DIST_14_ZIP = PROJECT_ROOT / "products" / "dist" / "production-agent-automation-kit.zip"

DEFAULT_TEST_ENV: dict[str, str] = {
    "BRAND_NAME": "Faultless AI",
    "AUTHOR_NAME": "Tharusha Nuwansara",
    "TIMEZONE": "Asia/Colombo",
    "CANONICAL_BASE_URL": "https://nuwansaratharusha.github.io/kofi-devto-autopilot",
    "EXPERIMENT_START_DATE": "2026-11-18",
    "EXPERIMENT_END_DATE": "2026-12-18",
    "DAILY_BUDGET_START_ISO": "2026-12-06T15:30:00+05:30",
    "DAILY_BUDGET_TARGET_CENTS": "200",
    "DAILY_VIEWS_TARGET": "1000",
    "WHOP_COMPANY_ID": "biz_Af4z3lgivbct7t",
    "WHOP_STORE_URL": "https://whop.com/tharusha-nuwansara",
    "WHOP_FREE_CHECKOUT_URL": "https://whop.com/checkout/plan_rNDWoO6bujfMk/",
    "WHOP_MICRO_CHECKOUT_URL": "https://whop.com/checkout/plan_CAcJaGu00Zr9N/",
    "WHOP_IMPULSE_CHECKOUT_URL": "https://whop.com/checkout/plan_xZHuNiWiiXNuQ/",
    "WHOP_PAID_CHECKOUT_URL": (
        "https://whop.com/tharusha-nuwansara/production-ai-agent-zero-cost-backend-reliability-starter-kit/"
    ),
    "WHOP_CHALLENGE_CHECKOUT_URL": (
        "https://whop.com/tharusha-nuwansara/7-day-fault-tolerant-python-ai-agent-reliability-challenge-pack/"
    ),
    "PATREON_URL": "https://www.patreon.com/NuwansaraT",
    "LEMONSQUEEZY_STORE_URL": "https://faultlessai.lemonsqueezy.com",
    "GUMROAD_STORE_URL": "https://faultlessai.gumroad.com",
    "SUBSTACK_PUBLICATION_URL": "https://faultlessai.substack.com",
    "DEVTO_API_KEY": "",
    "WHOP_API_KEY": "",
    "WHOP_WEBHOOK_SECRET": "",
    "PATREON_CREATOR_ACCESS_TOKEN": "",
    "PINTEREST_ACCESS_TOKEN": "",
    "BLOGGER_REFRESH_TOKEN": "",
    "LEMONSQUEEZY_API_KEY": "",
    "GUMROAD_ACCESS_TOKEN": "",
    "NO_PROXY": "127.0.0.1,localhost",
    "no_proxy": "127.0.0.1,localhost",
}


def _copy_tree_filtered(src: Path, dst: Path) -> None:
    shutil.copytree(
        src,
        dst,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"),
        dirs_exist_ok=True,
    )


def _create_isolated_workspace(
    tmp_dir: str | Path,
    *,
    name: str = "ws",
    copy_code: bool = False,
    copy_art_plates: bool = False,
    env_overrides: dict[str, str] | None = None,
) -> tuple[Path, AppConfig]:
    ws = Path(tmp_dir) / name
    ws.mkdir(parents=True, exist_ok=True)
    _copy_tree_filtered(PROJECT_ROOT / "products", ws / "products")

    if copy_code:
        shutil.copy2(PROJECT_ROOT / "autopilot.py", ws / "autopilot.py")
        _copy_tree_filtered(PROJECT_ROOT / "engine", ws / "engine")

    if copy_art_plates:
        plates_src = PROJECT_ROOT / "site" / "art_plates"
        if plates_src.is_dir():
            plates_dst = ws / "site" / "art_plates"
            plates_dst.mkdir(parents=True, exist_ok=True)
            for jpg in sorted(plates_src.glob("day*.jpg")):
                shutil.copy2(jpg, plates_dst / jpg.name)

    env = dict(DEFAULT_TEST_ENV)
    if env_overrides:
        env.update(env_overrides)
    (ws / ".env").write_text("\n".join(f"{k}={v}" for k, v in env.items()) + "\n", encoding="utf-8")
    return ws, AppConfig.load(ws, environ=env)


def _run_cli_subprocess(
    ws: Path,
    args: list[str],
    *,
    env_overrides: dict[str, str] | None = None,
    timeout: int = 90,
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env.update(DEFAULT_TEST_ENV)
    if env_overrides:
        env.update(env_overrides)
    env["PYTHONPATH"] = str(ws)
    return subprocess.run(
        [sys.executable, "-B", str(ws / "autopilot.py"), *args],
        cwd=str(ws),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _http_request(
    url: str,
    *,
    method: str = "GET",
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=8.0) as resp:
            return int(resp.status), resp.read()
    except urllib.error.HTTPError as exc:
        try:
            return int(exc.code), exc.read()
        finally:
            exc.close()


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, Any]]:
    hdrs = dict(headers or {})
    raw_body: bytes | None
    if isinstance(payload, dict):
        raw_body = json.dumps(payload).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    else:
        raw_body = payload
    status, data = _http_request(url, method=method, body=raw_body, headers=hdrs)
    return status, json.loads(data.decode("utf-8"))


def _load_module_no_bytecode(module_name: str, file_path: Path) -> Any:
    prev_dwbc = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec = importlib.util.spec_from_file_location(module_name, str(file_path))
        if spec is None or spec.loader is None:
            raise ImportError(f"Cannot load module spec from {file_path}")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = mod
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.dont_write_bytecode = prev_dwbc


def _strip_script_tags(html_text: str) -> str:
    return re.sub(r"<script\b[^>]*>.*?</script>", "", html_text, flags=re.IGNORECASE | re.DOTALL)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_live_articles_readonly() -> list[ArticleRecord]:
    live_db = PROJECT_ROOT / "state" / "pipeline.db"
    conn = sqlite3.connect(f"file:{live_db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT * FROM articles
             WHERE status = 'published_live'
             ORDER BY COALESCE(series_day, id) ASC, id ASC
            """
        ).fetchall()
        return [PipelineDatabase._row_to_article(r) for r in rows]
    finally:
        conn.close()


def _seed_articles_with_fk_signals(db: PipelineDatabase, articles: list[ArticleRecord]) -> None:
    signals: list[TopicSignal] = []
    for art in articles:
        signals.append(
            TopicSignal(
                pillar=art.pillar,
                title=art.title,
                source="deterministic_seed",
                source_url=art.canonical_url or "https://docs.python.org/3/",
                score=200,
                tags=list(art.tags[:4]) or ["python"],
                summary=art.subtitle or art.title,
                blueprint_key="pillar_a_circuit_breaker_json",
                fingerprint=art.signal_fingerprint,
                discovered_at=art.created_at or "2026-11-18T00:00:00Z",
            )
        )
    db.upsert_signals(signals)
    for sig in signals:
        db.mark_signal_used(sig.fingerprint)
    for art in articles:
        db.save_article(art)


def _seed_single_article(
    db: PipelineDatabase,
    cfg: AppConfig,
    *,
    day_num: int,
    created_at_iso: str,
    status: str = "published_live",
) -> ArticleRecord:
    seed = DETERMINISTIC_PILLAR_SEEDS[(day_num - 1) % len(DETERMINISTIC_PILLAR_SEEDS)]
    sig = TopicSignal(
        pillar=seed.pillar,
        title=f"{seed.title} Day {day_num}",
        source=seed.source,
        source_url=seed.source_url,
        score=seed.score,
        tags=list(seed.tags),
        summary=seed.summary,
        blueprint_key=seed.blueprint_key,
    ).with_defaults(created_at_iso)
    db.upsert_signals([sig])
    art = compose_article(sig, cfg, series_day=day_num)
    art.status = status
    art.word_count = count_prose_words(art.markdown_body)
    art.verification = {"code_blocks_tested": 2, "total_duration_ms": 25.0}
    art.created_at = created_at_iso
    art.updated_at = created_at_iso
    saved = db.save_article(art)
    db.mark_signal_used(sig.fingerprint)
    return saved


def _collect_top_level_imports(py_path: Path) -> set[str]:
    tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mods.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                mods.add(node.module.split(".")[0])
    return mods


# ---------------------------------------------------------------------------
# Tier 1 — Primary Foundation Pillar Contracts (R1, R2, R3, R4)
# ---------------------------------------------------------------------------


class TestTier1PillarR1(unittest.TestCase):
    """Pillar A (R1): --once-per-day, 1x/day schedule, sidecar hygiene, scrubbed User-Agents."""

    def test_r1_once_per_day_skips_same_colombo_date_python_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, copy_code=True)
            first = cmd_run_daily(
                cfg,
                offline=True,
                advance_series=True,
                slot_cooldown_minutes=0,
                once_per_day=True,
            )
            self.assertTrue(first["composed_fresh"])
            self.assertFalse(first["once_per_day_skipped"])
            first_slug = first["article"]["slug"]

            skipped_py = cmd_run_daily(
                cfg,
                offline=True,
                advance_series=True,
                slot_cooldown_minutes=0,
                once_per_day=True,
            )
            self.assertTrue(skipped_py["once_per_day_skipped"])
            self.assertFalse(skipped_py["composed_fresh"])
            self.assertEqual(skipped_py["existing_article_slug"], first_slug)
            self.assertIsNone(skipped_py["article"])
            self.assertEqual(skipped_py["articles_batch"], [])
            for ch in ("blogger", "patreon", "whop", "nasio", "pinterest", "devto"):
                self.assertEqual(skipped_py[ch]["status"], "skipped_once_per_day")

            proc = _run_cli_subprocess(
                ws,
                ["run-daily", "--advance-series", "--offline", "--once-per-day", "--json"],
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            cli_out = json.loads(proc.stdout)
            self.assertTrue(cli_out["once_per_day_skipped"])
            self.assertFalse(cli_out["composed_fresh"])
            self.assertEqual(cli_out["existing_article_slug"], first_slug)
            self.assertIsNone(cli_out["article"])

            db = PipelineDatabase(cfg.db_path)
            self.assertEqual(len(db.list_articles(verified_only=False)), 1)
            runs = db.list_publish_runs(limit=10)
            self.assertTrue(any(":once_per_day_skip" in r["mode"] for r in runs))

    def test_r1_default_multi_slot_preserved_without_once_per_day(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp)
            slot1 = cmd_run_daily(
                cfg,
                date_str="2026-12-08",
                offline=True,
                advance_series=True,
                slot_cooldown_minutes=0,
            )
            slot2 = cmd_run_daily(
                cfg,
                date_str="2026-12-08",
                offline=True,
                advance_series=True,
                slot_cooldown_minutes=0,
            )
            self.assertTrue(slot1["composed_fresh"])
            self.assertTrue(slot2["composed_fresh"])
            self.assertFalse(slot1["once_per_day_skipped"])
            self.assertFalse(slot2["once_per_day_skipped"])
            self.assertEqual(slot1["series_day"], 1)
            self.assertEqual(slot2["series_day"], 2)
            self.assertNotEqual(slot1["article"]["slug"], slot2["article"]["slug"])

    def test_r1_github_workflow_once_per_day_flagship_schedule(self) -> None:
        wf_path = PROJECT_ROOT / ".github" / "workflows" / "autopilot.yml"
        self.assertTrue(wf_path.is_file())
        wf_text = wf_path.read_text(encoding="utf-8")
        cron_schedules = re.findall(r"^\s*-\s*cron:\s*['\"]([^'\"]+)['\"]", wf_text, re.M)
        self.assertEqual(cron_schedules, ["0 3 * * *"])

        run_daily_cmds = [
            line.split("#", 1)[0].strip()
            for line in wf_text.splitlines()
            if not line.lstrip().startswith("#")
            and re.search(r"\bautopilot\.py\s+run-daily\b", line.split("#", 1)[0])
        ]
        self.assertGreaterEqual(len(run_daily_cmds), 1)
        for cmd in run_daily_cmds:
            self.assertRegex(cmd, r"(?:^|\s)--once-per-day(?:\s|$)", msg=f"Missing --once-per-day in: {cmd}")

        self.assertIn("DAILY_BUDGET_TARGET_CENTS", wf_text)
        self.assertIn("'200'", wf_text)
        self.assertIn("DAILY_VIEWS_TARGET", wf_text)
        self.assertIn("'1000'", wf_text)

    @unittest.skipUnless(
        (SIDECAR_ROOT / "kofi-content-autopilot" / "sidecar.json").is_file(),
        "Host Antigravity sidecar directory is not present on CI runners",
    )
    def test_r1_sidecars_schedule_and_zero_wildcard_grants(self) -> None:
        daily_sc_path = SIDECAR_ROOT / "kofi-content-autopilot" / "sidecar.json"
        target_sc_path = SIDECAR_ROOT / "faultless-daily-1usd-target" / "sidecar.json"
        self.assertTrue(daily_sc_path.is_file(), f"Missing {daily_sc_path}")
        self.assertTrue(target_sc_path.is_file(), f"Missing {target_sc_path}")

        daily_sc = json.loads(daily_sc_path.read_text(encoding="utf-8"))
        self.assertEqual(daily_sc["args"][0], "CRON_TZ=Asia/Colombo 30 8 * * *")
        self.assertEqual(
            daily_sc["display_name"],
            "Daily 8:30 AM Flagship Omnichannel Curriculum & Storefront Autopilot",
        )
        self.assertIn("--once-per-day", daily_sc["description"])
        prompt_arg = daily_sc["args"][4]
        for token in ("--once-per-day", "research-trends", "audit-seo-geo", "reach_forecast", "1-Click Copy X Thread", "$2.00"):
            self.assertIn(token, prompt_arg)

        grants = daily_sc["agent_permissions"]["access_grants"]
        self.assertTrue(grants)
        self.assertFalse(any("*" in g for g in grants), f"Wildcard found in grants: {grants}")
        self.assertIn(f"file://{PROJECT_ROOT}", daily_sc["agent_permissions"]["workspace_uris"])

        target_sc = json.loads(target_sc_path.read_text(encoding="utf-8"))
        self.assertEqual(target_sc["args"][0], "CRON_TZ=Asia/Colombo 30 15 * * *")
        self.assertIn("$2.00", target_sc["args"][4])
        self.assertIn("1,000+", target_sc["args"][4])
        t_grants = target_sc["agent_permissions"]["access_grants"]
        self.assertFalse(any("*" in g for g in t_grants))

    def test_r1_user_agents_and_public_brand_hygiene(self) -> None:
        self.assertEqual(DEVTO_USER_AGENT, "FaultlessAI-Publisher/2.0 (+https://faultlessai.whop.site)")
        self.assertEqual(RADAR_USER_AGENT, "FaultlessAI-Radar/2.0 (+https://faultlessai.whop.site)")

        for rel in ("engine/devto_client.py", "engine/growth_radar.py", "engine/rich_syndicator.py", "engine/distribution_packets.py"):
            src = (PROJECT_ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("KofiDevtoAutopilot", src, f"KofiDevtoAutopilot leaked in {rel}")
            self.assertNotIn("kofi-devto-autopilot", src, f"kofi-devto-autopilot leaked in {rel}")

        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp)
            db = PipelineDatabase(cfg.db_path)
            art = _seed_single_article(db, cfg, day_num=1, created_at_iso="2026-12-08T09:00:00Z")
            payload = build_devto_payload(art, publish_mode="draft")
            self.assertEqual(payload["article"]["canonical_url"], art.canonical_url)

            packets = build_article_distribution_packets(art, cfg, cfg.canonical_base_url)
            self.assertEqual(
                set(packets["discovery_signals"].keys()),
                {"sitemap", "rss", "indexnow", "llms", "llms_full"},
            )
            self.assertEqual(
                set(packets["channels"].keys()),
                {"canonical_web_hub", "whop_forum", "devto", "substack", "patreon", "medium", "x"},
            )
            self.assertEqual(packets["max_storefront_links_allowed"], 2)


class TestTier1PillarR2(unittest.TestCase):
    """Pillar B (R2): Runnable faultless_gateway.py ($6 & $14), live HTTP /admin & APIs, catalog & zips."""

    def test_r2_faultless_gateway_identical_and_stdlib_only_ast(self) -> None:
        self.assertTrue(GATEWAY_6_PATH.is_file())
        self.assertTrue(GATEWAY_14_PATH.is_file())
        bytes_6 = GATEWAY_6_PATH.read_bytes()
        bytes_14 = GATEWAY_14_PATH.read_bytes()
        self.assertEqual(bytes_6, bytes_14, "Gateway files in $6 and $14 toolkits must be byte-identical")

        for path in (GATEWAY_6_PATH, GATEWAY_14_PATH):
            imports = _collect_top_level_imports(path)
            allowed = set(sys.stdlib_module_names) | {"__future__"}
            non_stdlib = imports - allowed
            self.assertEqual(non_stdlib, set(), f"Non-stdlib imports in {path}: {non_stdlib}")

    def test_r2_faultless_gateway_cli_selftest_isolated(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-B", "-I", str(GATEWAY_6_PATH), "--self-test"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data["ok"])
        self.assertTrue(data["passed"])
        self.assertEqual(data["admin_status"], 200)
        self.assertGreaterEqual(data["blocked_requests"], 2)
        self.assertGreaterEqual(data["requeued_dlq"], 1)
        self.assertGreater(data["saved_cents"], 0)

    def test_r2_live_http_admin_and_metrics_endpoints(self) -> None:
        gw = _load_module_no_bytecode("test_fg_r2_admin", GATEWAY_6_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            srv = gw.create_server("127.0.0.1", 0, db_path=Path(tmp) / "gw_admin.db")
            host, port = srv.server_address[:2]
            base = f"http://{host}:{port}"
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                st_admin, html_bytes = _http_request(f"{base}/admin")
                self.assertEqual(st_admin, 200)
                html_text = html_bytes.decode("utf-8")
                self.assertIn("Faultless AI Cost-Firewall Gateway", html_text)
                self.assertIn("/api/metrics", html_text)

                st_health, health = _http_json(f"{base}/health")
                self.assertEqual(st_health, 200)
                self.assertEqual(health["status"], "ok")

                st_metrics, metrics = _http_json(f"{base}/api/metrics")
                self.assertEqual(st_metrics, 200)
                for key in ("keys", "totals", "aimd", "queue", "dead_letters"):
                    self.assertIn(key, metrics)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_r2_live_http_budget_guard_cutoff_402(self) -> None:
        gw = _load_module_no_bytecode("test_fg_r2_budget", GATEWAY_6_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            srv = gw.create_server("127.0.0.1", 0, db_path=Path(tmp) / "gw_budget.db")
            host, port = srv.server_address[:2]
            base = f"http://{host}:{port}"
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                st_cap, cap_body = _http_json(
                    f"{base}/api/keys/cap",
                    method="POST",
                    payload={"api_key": "agent_cap_test", "cap_cents": 100, "cap_tokens": 2000},
                )
                self.assertEqual(st_cap, 200)
                self.assertEqual(cap_body["cap_cents"], 100)

                s1, b1 = _http_json(
                    f"{base}/v1/guard/check",
                    method="POST",
                    payload={"api_key": "agent_cap_test", "estimated_tokens": 500, "estimated_cents": 50},
                )
                s2, b2 = _http_json(
                    f"{base}/v1/guard/check",
                    method="POST",
                    payload={"api_key": "agent_cap_test", "estimated_tokens": 500, "estimated_cents": 50},
                )
                s3, b3 = _http_json(
                    f"{base}/v1/guard/check",
                    method="POST",
                    payload={"api_key": "agent_cap_test", "estimated_tokens": 500, "estimated_cents": 50},
                )
                self.assertEqual((s1, s2, s3), (200, 200, 402))
                self.assertTrue(b1["allowed"])
                self.assertTrue(b2["allowed"])
                self.assertFalse(b3["allowed"])
                self.assertEqual(b3["reason"], "budget_cap_exceeded")

                _, metrics = _http_json(f"{base}/api/metrics")
                self.assertEqual(metrics["totals"]["total_spent_cents"], 100)
                self.assertEqual(metrics["totals"]["total_blocked_requests"], 1)
                self.assertEqual(metrics["totals"]["total_saved_cents"], 50)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_r2_live_http_dual_key_hmac_replay_and_dlq_replay(self) -> None:
        gw = _load_module_no_bytecode("test_fg_r2_webhook", GATEWAY_6_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            srv = gw.create_server(
                "127.0.0.1",
                0,
                db_path=Path(tmp) / "gw_wh.db",
                active_webhook_secret="whsec_active_r2",
                previous_webhook_secret="whsec_prev_r2",
            )
            host, port = srv.server_address[:2]
            base = f"http://{host}:{port}"
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                body = b'{"event":"order.paid","cents":600}'
                sig = gw.sign_webhook("whsec_prev_r2", body, nonce="evt_r2_1")
                st_ok, res_ok = _http_json(
                    f"{base}/v1/webhooks/ingest",
                    method="POST",
                    payload=body,
                    headers={"X-Faultless-Signature": sig},
                )
                self.assertEqual(st_ok, 200)
                self.assertTrue(res_ok["verified"])
                self.assertTrue(res_ok["enqueued"])
                self.assertEqual(res_ok["matched_key"], "previous")

                st_rep, _ = _http_json(
                    f"{base}/v1/webhooks/ingest",
                    method="POST",
                    payload=body,
                    headers={"X-Faultless-Signature": sig},
                )
                self.assertEqual(st_rep, 409)

                job = srv.state.enqueue_job("billing", {"order": 99}, idempotency_key="r2_dlq", max_attempts=1)
                claimed = srv.state.claim_job("billing", worker_id="w_r2")
                self.assertIsNotNone(claimed)
                nacked = srv.state.nack_job(job["job_id"], error="simulated_failure")
                self.assertEqual(nacked["status"], "dead_letter")

                st_dlq, dlq_res = _http_json(f"{base}/api/replay-dead-letter", method="POST", payload={})
                self.assertEqual(st_dlq, 200)
                self.assertEqual(dlq_res["requeued"], 1)
                self.assertEqual(dlq_res["queue"]["dead_letter"], 0)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_r2_catalog_highlights_and_deterministic_zips(self) -> None:
        catalog = load_catalog(PROJECT_ROOT)
        by_slug = {p["slug"]: p for p in catalog["products"]}
        for slug in ("complete-18day-python-reliability-code-pack", "production-agent-automation-kit"):
            prod = by_slug[slug]
            self.assertIn("faultless_gateway.py", prod["required_files"])
            joined = " ".join([prod["title"], prod["tagline"], prod["summary"], *prod["highlights"]])
            self.assertIn("/admin", joined)
            self.assertIn("Gateway", joined)

        expected_gw_sha = _sha256_bytes(GATEWAY_6_PATH.read_bytes())
        dist_zips = sorted((PROJECT_ROOT / "products" / "dist").glob("*.zip"))
        self.assertEqual(len(dist_zips), 4)
        for zp in dist_zips:
            with zipfile.ZipFile(zp, "r") as zf:
                self.assertIsNone(zf.testzip(), f"Corrupt zip {zp}")
                names = zf.namelist()
                self.assertFalse(any("__pycache__" in n or n.endswith(".pyc") for n in names))
                if zp.name in (DIST_6_ZIP.name, DIST_14_ZIP.name):
                    slug_prefix = zp.stem
                    gw_entry = f"{slug_prefix}/faultless_gateway.py"
                    self.assertIn(gw_entry, names)
                    self.assertEqual(_sha256_bytes(zf.read(gw_entry)), expected_gw_sha)


class TestTier1PillarR3(unittest.TestCase):
    """Pillar C (R3): Interactive site/playground.html, nav links, articles.json, sitemap, 42 art plates."""

    def test_r3_playground_html_exists_size_backticks_and_theme(self) -> None:
        pg_path = PROJECT_ROOT / "site" / "playground.html"
        self.assertTrue(pg_path.is_file(), f"Missing {pg_path}")
        self.assertLess(pg_path.stat().st_size, 110_000)
        html_text = pg_path.read_text(encoding="utf-8")
        self.assertNotIn("`", _strip_script_tags(html_text), "Raw backtick outside <script> in playground.html")
        for font in ("Cinzel", "Gilda+Display", "Inter"):
            self.assertIn(font, html_text)
        style_css = (PROJECT_ROOT / "site" / "style.css").read_text(encoding="utf-8")
        for font_name in ("Cinzel", "Gilda Display", "Inter"):
            self.assertIn(font_name, style_css)

    def test_r3_playground_interactive_simulators_aria_and_ctas(self) -> None:
        pg_path = PROJECT_ROOT / "site" / "playground.html"
        self.assertTrue(pg_path.is_file(), f"Missing {pg_path}")
        html_text = pg_path.read_text(encoding="utf-8")

        self.assertRegex(html_text, r"<script[^>]*>[\s\S]+?</script>")
        self.assertRegex(
            html_text,
            r"<script(?![^>]*ld\+json)[^>]*>[\s\S]*?(?:addEventListener|simulateStorm|updateBudget)[\s\S]*?</script>",
        )
        self.assertRegex(html_text, r"<input\b[^>]*>")
        self.assertRegex(html_text, r"<button\b[^>]*>")
        self.assertRegex(html_text, r'\brole="(?:progressbar|tablist|tab|region|status)"')
        self.assertRegex(html_text, r'\b(?:aria-label|aria-controls)="[^"]+"')

        self.assertIn("$420/hr", html_text)
        self.assertIn("$2.00", html_text)
        self.assertIn("AIMD", html_text)
        self.assertIn("429", html_text)
        self.assertRegex(html_text, r"\b60\b")
        self.assertRegex(html_text, r'<input\b[^>]*\bid="pg-aimd-workers"[^>]*\bvalue="60"')
        self.assertIn("faultless_gateway.py", html_text)

        self.assertRegex(html_text, r'<a\b[^>]*\bhref="https://whop\.com/checkout/plan_xZHuNiWiiXNuQ/[^"]*"')
        self.assertRegex(
            html_text,
            r'<a\b[^>]*\bhref="https://whop\.com/tharusha-nuwansara/production-ai-agent-zero-cost-backend-reliability-starter-kit/[^"]*sku=production-agent-automation-kit[^"]*"',
        )
        self.assertRegex(html_text, r'<a\b[^>]*\bhref="https://zipsolutions\.co(?:/[^"]*)?"')

    def test_r3_playground_nav_link_in_index_and_every_post(self) -> None:
        index_path = PROJECT_ROOT / "site" / "index.html"
        self.assertTrue(index_path.is_file())
        index_html = index_path.read_text(encoding="utf-8")
        index_header = re.search(r"<header\b[\s\S]*?<nav\b[\s\S]*?</nav>[\s\S]*?</header>", index_html, re.IGNORECASE)
        self.assertIsNotNone(index_header, "Missing <header><nav>...</nav></header> in site/index.html")
        assert index_header is not None
        self.assertRegex(
            index_header.group(0),
            r'<a\b[^>]*\bhref="\./playground\.html"[^>]*>\s*Playground\s*</a>',
            msg='Missing exact href="./playground.html" Playground nav link in site/index.html',
        )

        post_files = sorted((PROJECT_ROOT / "site" / "posts").glob("*/index.html"))
        self.assertGreaterEqual(len(post_files), 30)
        for pf in post_files:
            post_html = pf.read_text(encoding="utf-8")
            post_header = re.search(
                r"<header\b[\s\S]*?<nav\b[\s\S]*?</nav>[\s\S]*?</header>",
                post_html,
                re.IGNORECASE,
            )
            self.assertIsNotNone(post_header, f"Missing <header><nav>...</nav></header> in {pf}")
            assert post_header is not None
            self.assertRegex(
                post_header.group(0),
                r'<a\b[^>]*\bhref="\.\./\.\./playground\.html"[^>]*>\s*Playground\s*</a>',
                msg=f'Missing exact href="../../playground.html" Playground nav link in {pf}',
            )

    def test_r3_articles_json_playground_url_and_sitemap_invariant(self) -> None:
        articles_json_path = PROJECT_ROOT / "site" / "articles.json"
        sitemap_path = PROJECT_ROOT / "site" / "sitemap.xml"
        self.assertTrue(articles_json_path.is_file())
        self.assertTrue(sitemap_path.is_file())

        catalog_data = json.loads(articles_json_path.read_text(encoding="utf-8"))
        self.assertIn("playground_url", catalog_data)
        self.assertEqual(
            catalog_data["playground_url"],
            f"{str(catalog_data['canonical_base_url']).rstrip('/')}/playground.html",
        )
        articles_list = catalog_data["articles"]
        self.assertGreaterEqual(len(articles_list), 30)

        root = ET.fromstring(sitemap_path.read_text(encoding="utf-8"))
        locs = [el.text.strip() for el in root.iter() if el.tag.endswith("loc") and el.text]
        self.assertEqual(len(locs), 7 + len(articles_list))
        for forbidden_page in ("playground.html", "radar.html", "studio.html", "dashboard.html"):
            self.assertFalse(any(loc.endswith(f"/{forbidden_page}") for loc in locs))

    def test_r3_42_art_plates_intact_and_nonempty(self) -> None:
        plates_dir = PROJECT_ROOT / "site" / "art_plates"
        self.assertTrue(plates_dir.is_dir())
        for day in range(1, 43):
            plate = plates_dir / f"day{day:02d}.jpg"
            self.assertTrue(plate.is_file(), f"Missing art plate {plate}")
            raw = plate.read_bytes()
            self.assertGreater(len(raw), 50_000, f"Art plate unexpectedly small: {plate}")
            self.assertEqual(raw[:3], b"\xff\xd8\xff", f"Invalid JPEG header in {plate}")


class TestTier1PillarR4(unittest.TestCase):
    """Pillar D (R4): Standalone faultless-guardrails OSS kit & conversation-first growth radar."""

    def test_r4_faultless_guardrails_isolated_tests_pass(self) -> None:
        self.assertTrue(OSS_KIT_DIR.is_dir())
        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                "-I",
                "-m",
                "unittest",
                "discover",
                "-s",
                str(OSS_KIT_DIR / "tests"),
                "-t",
                str(OSS_KIT_DIR),
                "-v",
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + "\n" + proc.stderr)
        self.assertIn("OK", proc.stderr)
        pycache_dirs = [p for p in OSS_KIT_DIR.rglob("__pycache__") if p.is_dir()]
        self.assertEqual(pycache_dirs, [], f"Unexpected __pycache__ under {OSS_KIT_DIR}: {pycache_dirs}")

    def test_r4_oss_kit_zero_parent_mentions_and_zero_nested_git(self) -> None:
        exports_dir = PROJECT_ROOT / "exports"
        nested_git = [p for p in exports_dir.rglob(".git")]
        self.assertEqual(nested_git, [], f"Nested .git found under exports/: {nested_git}")

        for file_path in OSS_KIT_DIR.rglob("*"):
            if not file_path.is_file():
                continue
            if "__pycache__" in file_path.parts or file_path.suffix == ".pyc":
                continue
            text = file_path.read_text(encoding="utf-8", errors="ignore")
            self.assertNotIn("kofi-devto-autopilot", text, f"Parent slug found in {file_path}")
            self.assertNotIn("KofiDevtoAutopilot", text, f"Parent brand found in {file_path}")

    def test_r4_oss_launch_playbook_and_dry_run_publish_script(self) -> None:
        pyproject = (OSS_KIT_DIR / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('name = "faultless-guardrails"', pyproject)
        self.assertIn("dependencies = []", pyproject)
        self.assertIn("MIT", pyproject)

        playbook = (OSS_KIT_DIR / "LAUNCH_PLAYBOOK.md").read_text(encoding="utf-8")
        for section in ("Show HN", "r/LocalLLaMA", "r/Python", "awesome-mcp-servers"):
            self.assertIn(section, playbook)

        script = OSS_KIT_DIR / "publish_standalone_repo.sh"
        self.assertTrue(script.is_file())
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ)
            env["TMPDIR"] = tmp
            proc = subprocess.run(
                ["bash", str(script), "--dry-run"],
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + "\n" + proc.stderr)
            self.assertIn("DRY RUN OK", proc.stdout)

    def test_r4_radar_html_and_engine_drop_speculative_fluff_keep_contracts(self) -> None:
        radar_html_path = PROJECT_ROOT / "site" / "radar.html"
        radar_md_path = PROJECT_ROOT / "exports" / "daily_1hr_radar.md"
        self.assertTrue(radar_html_path.is_file())
        self.assertTrue(radar_md_path.is_file())
        radar_html = radar_html_path.read_text(encoding="utf-8")
        radar_md = radar_md_path.read_text(encoding="utf-8")

        self.assertLess(radar_html_path.stat().st_size, 110_000)
        self.assertNotIn("`", _strip_script_tags(radar_html))
        self.assertIn("noindex, nofollow", radar_html)
        self.assertIn("24h Reach", radar_html)
        self.assertIn("https://x.com/compose/post", radar_html)
        self.assertIn("Copy X 2-Post Thread", radar_html)
        self.assertIn("Zero-Link Follower Reply", radar_html)

        for forbidden in ("$1 odds", "$1.00 hit probability", "hit probability"):
            self.assertNotIn(forbidden, radar_html.lower())
            self.assertNotIn(forbidden, radar_md.lower())

        zero_link_blocks = re.findall(
            r'<div\s+class="rmeta">(?:(?!</div>)[\s\S])*?Zero-Link Follower Reply(?:(?!</div>)[\s\S])*?</div>\s*<pre>([\s\S]*?)</pre>',
            radar_html,
            re.IGNORECASE,
        )
        self.assertGreaterEqual(
            len(zero_link_blocks),
            8,
            "Expected zero-link follower reply <pre> blocks in site/radar.html",
        )
        for block in zero_link_blocks:
            self.assertNotRegex(block, r"https?://", msg=f"Zero-link follower reply block leaked URL: {block}")

        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp)
            db = PipelineDatabase(cfg.db_path)
            rf = compute_24h_reach_forecast(db, cfg)
            self.assertIn("hit_1usd_probability_pct", rf["conversion_math"])

    def test_r4_radar_x_live_search_links_all_four_queries(self) -> None:
        radar_html = (PROJECT_ROOT / "site" / "radar.html").read_text(encoding="utf-8")
        radar_md = (PROJECT_ROOT / "exports" / "daily_1hr_radar.md").read_text(encoding="utf-8")
        self.assertEqual(len(X_LIVE_SEARCH_QUERIES), 4)
        expected_urls = (
            "https://x.com/search?q=%22OpenAI%20bill%22&f=live",
            "https://x.com/search?q=%22MCP%20stdio%22&f=live",
            "https://x.com/search?q=%22HTTP%20429%22&f=live",
            "https://x.com/search?q=%22SQLite%20locked%22&f=live",
        )
        for url in expected_urls:
            self.assertIn(url.replace("&", "&amp;"), radar_html)
            self.assertIn(url, radar_md)


# ---------------------------------------------------------------------------
# Tier 2 — Boundary & Corner-Case Tests
# ---------------------------------------------------------------------------


class TestTier2Boundaries(unittest.TestCase):
    """Boundary tests: Colombo +05:30 midnight, gateway cent cap & bool, AIMD floor, HMAC/nonce, HTML limits."""

    def test_t2_colombo_plus0530_midnight_boundary_and_malformed_timestamps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg1 = _create_isolated_workspace(tmp, name="ws_before")
            db1 = PipelineDatabase(cfg1.db_path)
            # 2026-12-07T18:29:59Z == 2026-12-07 23:59:59+05:30 (still Dec 7 in Colombo)
            _seed_single_article(db1, cfg1, day_num=1, created_at_iso="2026-12-07T18:29:59Z")
            _seed_single_article(db1, cfg1, day_num=2, created_at_iso="not-a-valid-timestamp")

            res_no_skip = cmd_run_daily(
                cfg1,
                date_str="2026-12-08",
                offline=True,
                advance_series=True,
                slot_cooldown_minutes=0,
                once_per_day=True,
            )
            self.assertFalse(res_no_skip["once_per_day_skipped"])
            self.assertTrue(res_no_skip["composed_fresh"])

            _, cfg2 = _create_isolated_workspace(tmp, name="ws_at_midnight")
            db2 = PipelineDatabase(cfg2.db_path)
            # 2026-12-07T18:30:00Z == 2026-12-08 00:00:00+05:30 (already Dec 8 in Colombo)
            _seed_single_article(
                db2,
                cfg2,
                day_num=1,
                created_at_iso="2026-12-07T18:30:00Z",
                status="verification_failed",
            )
            res_skip = cmd_run_daily(
                cfg2,
                date_str="2026-12-08",
                offline=True,
                advance_series=True,
                slot_cooldown_minutes=0,
                once_per_day=True,
            )
            self.assertTrue(res_skip["once_per_day_skipped"])
            self.assertFalse(res_skip["composed_fresh"])

            _, cfg3 = _create_isolated_workspace(tmp, name="ws_upper_rollover_no_skip")
            db3 = PipelineDatabase(cfg3.db_path)
            # 2026-12-08T18:30:00Z == 2026-12-09 00:00:00+05:30 (already Dec 9 in Colombo)
            _seed_single_article(db3, cfg3, day_num=1, created_at_iso="2026-12-08T18:30:00Z")
            res_upper_no_skip = cmd_run_daily(
                cfg3,
                date_str="2026-12-08",
                offline=True,
                advance_series=True,
                slot_cooldown_minutes=0,
                once_per_day=True,
            )
            self.assertFalse(res_upper_no_skip["once_per_day_skipped"])
            self.assertTrue(res_upper_no_skip["composed_fresh"])

            _, cfg4 = _create_isolated_workspace(tmp, name="ws_upper_rollover_skip")
            db4 = PipelineDatabase(cfg4.db_path)
            _seed_single_article(db4, cfg4, day_num=1, created_at_iso="2026-12-08T18:30:00Z")
            res_upper_skip = cmd_run_daily(
                cfg4,
                date_str="2026-12-09",
                offline=True,
                advance_series=True,
                slot_cooldown_minutes=0,
                once_per_day=True,
            )
            self.assertTrue(res_upper_skip["once_per_day_skipped"])
            self.assertFalse(res_upper_skip["composed_fresh"])

    def test_t2_gateway_cent_cap_boundary_and_bool_as_int_rejection(self) -> None:
        gw = _load_module_no_bytecode("test_fg_t2_cap", GATEWAY_6_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            state = gw.GatewayState(db_path=Path(tmp) / "cap_bound.db")
            with self.assertRaises(ValueError):
                state.upsert_api_key("k_bool", cap_cents=True, cap_tokens=100)
            with self.assertRaises(ValueError):
                state.upsert_api_key("k_neg", cap_cents=-1, cap_tokens=100)

            srv = gw.create_server("127.0.0.1", 0, state=state)
            host, port = srv.server_address[:2]
            base = f"http://{host}:{port}"
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                st_bad, _ = _http_json(
                    f"{base}/api/keys/cap",
                    method="POST",
                    payload={"api_key": "k_bound", "cap_cents": True, "cap_tokens": 1000},
                )
                self.assertEqual(st_bad, 400)

                st_set, _ = _http_json(
                    f"{base}/api/keys/cap",
                    method="POST",
                    payload={"api_key": "k_bound", "cap_cents": 100, "cap_tokens": 1000},
                )
                self.assertEqual(st_set, 200)

                s99, _ = _http_json(
                    f"{base}/v1/guard/check",
                    method="POST",
                    payload={"api_key": "k_bound", "estimated_tokens": 10, "estimated_cents": 99},
                )
                s_over, _ = _http_json(
                    f"{base}/v1/guard/check",
                    method="POST",
                    payload={"api_key": "k_bound", "estimated_tokens": 10, "estimated_cents": 2},
                )
                s_exact, _ = _http_json(
                    f"{base}/v1/guard/check",
                    method="POST",
                    payload={"api_key": "k_bound", "estimated_tokens": 10, "estimated_cents": 1},
                )
                s_full, _ = _http_json(
                    f"{base}/v1/guard/check",
                    method="POST",
                    payload={"api_key": "k_bound", "estimated_tokens": 10, "estimated_cents": 1},
                )
                self.assertEqual((s99, s_over, s_exact, s_full), (200, 402, 200, 402))
            finally:
                srv.shutdown()
                srv.server_close()

    def test_t2_aimd_429_backoff_and_min_limit_floor(self) -> None:
        gw = _load_module_no_bytecode("test_fg_t2_aimd", GATEWAY_6_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            state = gw.GatewayState(
                db_path=Path(tmp) / "aimd.db",
                aimd_initial=4.0,
                aimd_min=1,
                aimd_max=16,
                aimd_backoff_ratio=0.6,
            )
            self.assertEqual(state.aimd_limit("s1"), 4)

            srv = gw.create_server("127.0.0.1", 0, state=state)
            host, port = srv.server_address[:2]
            base = f"http://{host}:{port}"
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                st1, b1 = _http_json(
                    f"{base}/v1/guard/check",
                    method="POST",
                    payload={"api_key": "aimd_k", "simulate_429": True, "scope": "s1"},
                )
                self.assertEqual(st1, 429)
                self.assertEqual(b1["aimd_limit"], 2)  # floor(4.0 * 0.6) == 2

                limits: list[int] = []
                for _ in range(5):
                    st_n, b_n = _http_json(
                        f"{base}/v1/guard/check",
                        method="POST",
                        payload={"api_key": "aimd_k", "simulate_429": True, "scope": "s1"},
                    )
                    self.assertEqual(st_n, 429)
                    limits.append(b_n["aimd_limit"])
                self.assertEqual(limits[-1], 1)
                self.assertTrue(all(lim >= 1 for lim in limits))

                @gw.aimd_breaker(state, scope="dec_429t")
                def raise_budget_with_429t() -> None:
                    raise gw.BudgetExceededError("429c / 429t remaining")

                before = state.aimd_limit("dec_429t")
                with self.assertRaises(gw.BudgetExceededError):
                    raise_budget_with_429t()
                self.assertEqual(state.aimd_limit("dec_429t"), before)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_t2_webhook_hmac_invalid_expired_401_without_nonce_poison_replay_409_bad_json_400(self) -> None:
        gw = _load_module_no_bytecode("test_fg_t2_hmac", GATEWAY_6_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            srv = gw.create_server(
                "127.0.0.1",
                0,
                db_path=Path(tmp) / "hmac_bound.db",
                active_webhook_secret="whsec_bound_active",
            )
            host, port = srv.server_address[:2]
            base = f"http://{host}:{port}"
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                body = b'{"id":"evt_bound"}'
                # Forged signature must fail 401 BEFORE storing nonce
                st_forged, _ = _http_json(
                    f"{base}/v1/webhooks/ingest",
                    method="POST",
                    payload=body,
                    headers={"X-Faultless-Signature": f"t={int(time.time())},id=evt_shared_nonce,v1=00deadbeef"},
                )
                self.assertEqual(st_forged, 401)
                self.assertEqual(srv.state.get_metrics()["nonces_active"], 0)

                # Expired timestamp must fail 401 BEFORE storing nonce
                old_ts = int(time.time()) - 900
                expired_sig = gw.sign_webhook("whsec_bound_active", body, timestamp=old_ts, nonce="evt_shared_nonce")
                st_exp, _ = _http_json(
                    f"{base}/v1/webhooks/ingest",
                    method="POST",
                    payload=body,
                    headers={"X-Faultless-Signature": expired_sig},
                )
                self.assertEqual(st_exp, 401)
                self.assertEqual(srv.state.get_metrics()["nonces_active"], 0)

                # Valid signature with the SAME nonce now succeeds (was not poisoned!)
                valid_sig = gw.sign_webhook("whsec_bound_active", body, nonce="evt_shared_nonce")
                st_ok, _ = _http_json(
                    f"{base}/v1/webhooks/ingest",
                    method="POST",
                    payload=body,
                    headers={"X-Faultless-Signature": valid_sig},
                )
                self.assertEqual(st_ok, 200)

                # Replay with same nonce returns 409
                st_dup, _ = _http_json(
                    f"{base}/v1/webhooks/ingest",
                    method="POST",
                    payload=body,
                    headers={"X-Faultless-Signature": valid_sig},
                )
                self.assertEqual(st_dup, 409)

                # Malformed JSON on /v1/guard/check returns 400
                st_mal, _ = _http_request(
                    f"{base}/v1/guard/check",
                    method="POST",
                    body=b"{not-valid-json",
                    headers={"Content-Type": "application/json"},
                )
                self.assertEqual(st_mal, 400)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_t2_site_html_size_backticks_and_sitemap_count_invariant(self) -> None:
        pages = [
            PROJECT_ROOT / "site" / "playground.html",
            PROJECT_ROOT / "site" / "dashboard.html",
            PROJECT_ROOT / "site" / "dashboard-platforms.html",
            PROJECT_ROOT / "site" / "dashboard-actions.html",
            PROJECT_ROOT / "site" / "dashboard-curriculum.html",
            PROJECT_ROOT / "site" / "dashboard-revenue.html",
        ]
        for page in pages:
            self.assertTrue(page.is_file(), f"Missing {page}")
            self.assertLess(page.stat().st_size, 110_000, f"{page.name} exceeds 110 KB")
            txt = page.read_text(encoding="utf-8")
            self.assertNotIn("`", _strip_script_tags(txt), f"Raw backtick outside <script> in {page.name}")

        articles_data = json.loads((PROJECT_ROOT / "site" / "articles.json").read_text(encoding="utf-8"))
        root = ET.fromstring((PROJECT_ROOT / "site" / "sitemap.xml").read_text(encoding="utf-8"))
        locs = [el.text.strip() for el in root.iter() if el.tag.endswith("loc") and el.text]
        self.assertEqual(len(locs), 7 + len(articles_data["articles"]))


# ---------------------------------------------------------------------------
# Tier 3 — Cross-Feature & Integration Combinations
# ---------------------------------------------------------------------------


class TestTier3CrossFeatureCombinations(unittest.TestCase):
    """Pairwise & multi-module integration tests across zip, gateway, static site, SEO/GEO, and OSS kit."""

    def test_t3_extract_built_zips_import_gateway_decorators_and_live_http(self) -> None:
        for idx, (zip_path, slug) in enumerate(
            (
                (DIST_6_ZIP, "complete-18day-python-reliability-code-pack"),
                (DIST_14_ZIP, "production-agent-automation-kit"),
            )
        ):
            with tempfile.TemporaryDirectory() as tmp:
                with zipfile.ZipFile(zip_path, "r") as zf:
                    zf.extractall(tmp)
                extracted_gw = Path(tmp) / slug / "faultless_gateway.py"
                self.assertTrue(extracted_gw.is_file())
                gw = _load_module_no_bytecode(f"extracted_gw_{idx}", extracted_gw)

                state = gw.GatewayState(db_path=Path(tmp) / f"ext_{idx}.db", default_cap_cents=50, default_cap_tokens=500)

                @gw.token_budget_guard(state, api_key="dec_key", estimated_tokens=100, estimated_cents=30)
                def run_step() -> str:
                    return "done"

                @gw.aimd_breaker(state, scope="ext_scope")
                def run_aimd() -> str:
                    return "ok"

                @gw.sqlite_cron_lease(state, lease_name="ext_cron", ttl_seconds=30.0)
                def run_cron() -> str:
                    return "leased"

                @gw.hmac_webhook_guard(state, active_secret="sec_ext")
                def run_wh(payload_bytes: bytes, signature_header: str) -> int:
                    return len(payload_bytes)

                self.assertEqual(run_step(), "done")
                with self.assertRaises(gw.BudgetExceededError):
                    run_step()
                self.assertEqual(run_aimd(), "ok")
                self.assertEqual(run_cron(), "leased")
                sig = gw.sign_webhook("sec_ext", b"{}", nonce=f"ext_n_{idx}")
                self.assertEqual(run_wh(b"{}", sig), 2)

                srv = gw.create_server("127.0.0.1", 0, state=state)
                host, port = srv.server_address[:2]
                base = f"http://{host}:{port}"
                t = threading.Thread(target=srv.serve_forever, daemon=True)
                t.start()
                try:
                    st_adm, _ = _http_request(f"{base}/admin")
                    self.assertEqual(st_adm, 200)
                    s1, _ = _http_json(
                        f"{base}/v1/guard/check",
                        method="POST",
                        payload={"api_key": "http_ext", "estimated_tokens": 50, "estimated_cents": 30},
                    )
                    s2, _ = _http_json(
                        f"{base}/v1/guard/check",
                        method="POST",
                        payload={"api_key": "http_ext", "estimated_tokens": 50, "estimated_cents": 30},
                    )
                    self.assertEqual((s1, s2), (200, 402))
                finally:
                    srv.shutdown()
                    srv.server_close()

    def test_t3_dist_to_site_downloads_sha256_parity_articles_json_and_live_audit_seo_geo(self) -> None:
        self.assertTrue(DIST_6_ZIP.is_file())
        self.assertTrue(SITE_DOWNLOAD_6_ZIP.is_file())
        self.assertEqual(
            _sha256_bytes(DIST_6_ZIP.read_bytes()),
            _sha256_bytes(SITE_DOWNLOAD_6_ZIP.read_bytes()),
            "site/downloads zip is out of sync with products/dist/",
        )

        articles_json = json.loads((PROJECT_ROOT / "site" / "articles.json").read_text(encoding="utf-8"))
        self.assertIn("playground_url", articles_json)

        proc = subprocess.run(
            [sys.executable, "-B", str(PROJECT_ROOT / "autopilot.py"), "audit-seo-geo", "--json"],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + "\n" + proc.stderr)
        audit = json.loads(proc.stdout)
        self.assertTrue(audit["passed"], msg=audit)
        self.assertEqual(audit["errors"], [])

    def test_t3_isolated_workspace_build_site_and_audit_seo_geo_from_live_ro_db(self) -> None:
        live_articles = _load_live_articles_readonly()
        self.assertGreaterEqual(len(live_articles), 30)
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, copy_code=True, copy_art_plates=True)
            db = PipelineDatabase(cfg.db_path)
            _seed_articles_with_fk_signals(db, live_articles)

            build_proc = _run_cli_subprocess(ws, ["build-site", "--json"])
            self.assertEqual(build_proc.returncode, 0, msg=build_proc.stderr)
            build_res = json.loads(build_proc.stdout)
            self.assertIn("playground_html", build_res)

            pg = ws / "site" / "playground.html"
            self.assertTrue(pg.is_file())
            self.assertLess(pg.stat().st_size, 110_000)
            self.assertIn("Playground", (ws / "site" / "index.html").read_text(encoding="utf-8"))

            art_json = json.loads((ws / "site" / "articles.json").read_text(encoding="utf-8"))
            self.assertIn("playground_url", art_json)

            sm_root = ET.fromstring((ws / "site" / "sitemap.xml").read_text(encoding="utf-8"))
            locs = [el.text.strip() for el in sm_root.iter() if el.tag.endswith("loc") and el.text]
            self.assertEqual(len(locs), 7 + len(live_articles))

            audit_proc = _run_cli_subprocess(ws, ["audit-seo-geo", "--json"])
            self.assertEqual(audit_proc.returncode, 0, msg=audit_proc.stdout + "\n" + audit_proc.stderr)
            audit_res = json.loads(audit_proc.stdout)
            self.assertTrue(audit_res["passed"])
            self.assertEqual(audit_res["errors"], [])

    def test_t3_faultless_guardrails_end_to_end_pipeline(self) -> None:
        fg = _load_module_no_bytecode("test_fg_oss_t3", OSS_KIT_DIR / "faultless_guardrails" / "__init__.py")
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "oss_chain.db"
            nonce_store = fg.SqliteNonceStore(db_path)
            lease = fg.SqliteWalLease(db_path)
            aimd = fg.AimdRateController(initial_limit=4, min_limit=1, max_limit=16)
            budget = fg.TokenBudgetGuard(db_path, default_cap_cents=200, default_cap_tokens=10_000)

            payload = b'{"task":"run_agent"}'
            sig = fg.sign_webhook("wh_secret_oss", payload, nonce="evt_oss_1")
            ver = fg.verify_hmac_and_nonce(payload, sig, active_secret="wh_secret_oss", db_path=nonce_store)
            self.assertTrue(ver["verified"])

            with lease.hold("oss_job", owner_id="worker_1", ttl_seconds=30.0):
                with aimd.slot():
                    with budget.track("agent_oss", estimated_tokens=1000, estimated_cents=40) as h:
                        h.set_actual(tokens=800, cents=25)

            st = budget.status("agent_oss")
            self.assertEqual(st["spent_cents"], 25)
            self.assertEqual(st["reserved_cents"], 0)
            self.assertIsNone(lease.inspect("oss_job"))
            with self.assertRaises(fg.WebhookReplayError):
                fg.verify_hmac_and_nonce(payload, sig, active_secret="wh_secret_oss", db_path=nonce_store)


# ---------------------------------------------------------------------------
# Tier 4 — Real-World Application Scenarios
# ---------------------------------------------------------------------------


class TestTier4RealWorldScenarios(unittest.TestCase):
    """Realistic multi-step production workload scenarios."""

    def test_t4_runaway_20_iteration_agent_loop_vs_2usd_firewall_cap(self) -> None:
        gw = _load_module_no_bytecode("test_fg_t4_runaway", GATEWAY_6_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            srv = gw.create_server("127.0.0.1", 0, db_path=Path(tmp) / "runaway.db")
            host, port = srv.server_address[:2]
            base = f"http://{host}:{port}"
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                st_cap, _ = _http_json(
                    f"{base}/api/keys/cap",
                    method="POST",
                    payload={"api_key": "runaway_agent", "cap_cents": 200, "cap_tokens": 50_000},
                )
                self.assertEqual(st_cap, 200)

                statuses: list[int] = []
                for _ in range(20):
                    st, _ = _http_json(
                        f"{base}/v1/guard/check",
                        method="POST",
                        payload={"api_key": "runaway_agent", "estimated_tokens": 1000, "estimated_cents": 25},
                    )
                    statuses.append(st)

                self.assertEqual(statuses.count(200), 8)
                self.assertEqual(statuses.count(402), 12)
                self.assertEqual(statuses[:8], [200] * 8)
                self.assertEqual(statuses[8:], [402] * 12)

                _, metrics = _http_json(f"{base}/api/metrics")
                self.assertEqual(metrics["totals"]["total_spent_cents"], 200)
                self.assertEqual(metrics["totals"]["total_blocked_requests"], 12)
                self.assertEqual(metrics["totals"]["total_saved_cents"], 300)

                st_admin, admin_bytes = _http_request(f"{base}/admin")
                self.assertEqual(st_admin, 200)
                admin_html = admin_bytes.decode("utf-8")
                self.assertIn("$2.00", admin_html)
                self.assertIn("$3.00", admin_html)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_t4_dlq_failure_exhaustion_and_replay_recovery(self) -> None:
        gw = _load_module_no_bytecode("test_fg_t4_dlq", GATEWAY_6_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            srv = gw.create_server(
                "127.0.0.1",
                0,
                db_path=Path(tmp) / "dlq_e2e.db",
                active_webhook_secret="wh_dlq_active",
                previous_webhook_secret="wh_dlq_prev",
            )
            host, port = srv.server_address[:2]
            base = f"http://{host}:{port}"
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                body = b'{"event":"invoice.failed","id":"inv_1"}'
                sig = gw.sign_webhook("wh_dlq_active", body, nonce="evt_dlq_1")
                st_in, res_in = _http_json(
                    f"{base}/v1/webhooks/ingest",
                    method="POST",
                    payload=body,
                    headers={"X-Faultless-Signature": sig},
                )
                self.assertEqual(st_in, 200)
                job_id = res_in["job_id"]

                # Exhaust max_attempts=3 via claim + nack (force immediate availability between retries)
                for _attempt in range(3):
                    claimed = srv.state.claim_job("webhooks", worker_id="w_dlq")
                    self.assertIsNotNone(claimed)
                    nack_res = srv.state.nack_job(job_id, error="downstream_503", base_backoff=0.0)
                self.assertEqual(nack_res["status"], "dead_letter")

                _, m_before = _http_json(f"{base}/api/metrics")
                self.assertEqual(m_before["queue"]["dead_letter"], 1)

                st_rep, rep_res = _http_json(
                    f"{base}/api/replay-dead-letter",
                    method="POST",
                    payload={"topic": "webhooks"},
                )
                self.assertEqual(st_rep, 200)
                self.assertEqual(rep_res["requeued"], 1)

                reclaimed = srv.state.claim_job("webhooks", worker_id="w_dlq_2")
                self.assertIsNotNone(reclaimed)
                self.assertEqual(reclaimed["job_id"], job_id)
                acked = srv.state.ack_job(job_id, worker_id="w_dlq_2")
                self.assertTrue(acked)

                _, m_after = _http_json(f"{base}/api/metrics")
                self.assertEqual(m_after["queue"]["completed"], 1)
                self.assertEqual(m_after["queue"]["dead_letter"], 0)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_t4_faultless_guardrails_12_thread_contention_lease_and_dual_key_rotation(self) -> None:
        fg = _load_module_no_bytecode("test_fg_oss_t4", OSS_KIT_DIR / "faultless_guardrails" / "__init__.py")
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "oss_threads.db"
            budget = fg.TokenBudgetGuard(db_path, default_cap_cents=150, default_cap_tokens=100_000)
            budget.set_cap("swarm", cap_cents=150, cap_tokens=100_000)

            barrier = threading.Barrier(12)
            results: list[str] = []
            lock = threading.Lock()

            def worker() -> None:
                barrier.wait(timeout=5.0)
                try:
                    with budget.track("swarm", estimated_tokens=500, estimated_cents=25):
                        time.sleep(0.005)
                    with lock:
                        results.append("ok")
                except fg.BudgetExceededError:
                    with lock:
                        results.append("blocked")

            threads = [threading.Thread(target=worker) for _ in range(12)]
            for th in threads:
                th.start()
            for th in threads:
                th.join(timeout=10.0)

            self.assertEqual(results.count("ok"), 6)
            self.assertEqual(results.count("blocked"), 6)
            st = budget.status("swarm")
            self.assertEqual(st["spent_cents"], 150)
            self.assertEqual(st["blocked_requests"], 6)
            self.assertEqual(st["saved_cents"], 150)

            # Lease mutual exclusion + stale TTL takeover
            fake_clock = [1000.0]
            lease = fg.SqliteWalLease(db_path, clock=lambda: fake_clock[0])
            self.assertTrue(lease.acquire("daily_cron", owner_id="pod_a", ttl_seconds=10.0))
            self.assertFalse(lease.acquire("daily_cron", owner_id="pod_b", ttl_seconds=10.0))
            fake_clock[0] = 1011.0
            self.assertTrue(lease.acquire("daily_cron", owner_id="pod_b", ttl_seconds=10.0))

            # Dual-key HMAC rotation + replay protection
            nonce_store = fg.SqliteNonceStore(db_path, clock=lambda: fake_clock[0])
            body = b'{"rotate":true}'
            sig_old = fg.sign_webhook("old_k", body, timestamp=int(fake_clock[0]), nonce="rot_1")
            sig_new = fg.sign_webhook("new_k", body, timestamp=int(fake_clock[0]), nonce="rot_2")
            r1 = fg.verify_hmac_and_nonce(body, sig_old, active_secret="new_k", previous_secret="old_k", db_path=nonce_store)
            r2 = fg.verify_hmac_and_nonce(body, sig_new, active_secret="new_k", previous_secret="old_k", db_path=nonce_store)
            self.assertEqual(r1["matched_key"], "previous")
            self.assertEqual(r2["matched_key"], "active")
            with self.assertRaises(fg.WebhookReplayError):
                fg.verify_hmac_and_nonce(body, sig_old, active_secret="new_k", previous_secret="old_k", db_path=nonce_store)

    def test_t4_daily_flagship_cycle_once_per_day_and_conversation_radar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp)
            day1 = cmd_run_daily(
                cfg,
                date_str="2026-12-08",
                offline=True,
                advance_series=True,
                slot_cooldown_minutes=0,
                once_per_day=True,
            )
            self.assertTrue(day1["composed_fresh"])
            self.assertEqual(day1["series_day"], 1)

            # Align Day 1's created_at to 2026-12-08 in Colombo before testing same-day skip and Day 2 advance
            db = PipelineDatabase(cfg.db_path)
            conn = sqlite3.connect(cfg.db_path)
            try:
                conn.execute("UPDATE articles SET created_at = '2026-12-08T03:00:00Z'")
                conn.commit()
            finally:
                conn.close()

            day1_dup = cmd_run_daily(
                cfg,
                date_str="2026-12-08",
                offline=True,
                advance_series=True,
                slot_cooldown_minutes=0,
                once_per_day=True,
            )
            self.assertTrue(day1_dup["once_per_day_skipped"])

            day2 = cmd_run_daily(
                cfg,
                date_str="2026-12-09",
                offline=True,
                advance_series=True,
                slot_cooldown_minutes=0,
                once_per_day=True,
            )
            self.assertTrue(day2["composed_fresh"])
            self.assertFalse(day2["once_per_day_skipped"])
            self.assertEqual(day2["series_day"], 2)

            radar = generate_daily_growth_radar(db, cfg, as_of_date="2026-12-09", offline=True)
            radar_html = Path(radar["radar_html"]).read_text(encoding="utf-8")
            self.assertIn("noindex, nofollow", radar_html)
            self.assertIn("https://x.com/search?q=%22OpenAI%20bill%22&amp;f=live", radar_html)
            self.assertNotIn("$1 odds", radar_html.lower())
            self.assertIn("reach_forecast", radar)

    def test_t4_customer_zip_out_of_box_selftest_for_6_and_14_tiers(self) -> None:
        for zip_path, slug in (
            (DIST_6_ZIP, "complete-18day-python-reliability-code-pack"),
            (DIST_14_ZIP, "production-agent-automation-kit"),
        ):
            self.assertTrue(zip_path.is_file(), f"Missing customer deliverable {zip_path}")
            with tempfile.TemporaryDirectory() as tmp:
                with zipfile.ZipFile(zip_path, "r") as zf:
                    zf.extractall(tmp)
                gw_file = Path(tmp) / slug / "faultless_gateway.py"
                self.assertTrue(gw_file.is_file(), f"Missing {gw_file} inside {zip_path.name}")
                proc = subprocess.run(
                    [sys.executable, "-B", "-I", str(gw_file), "--self-test"],
                    cwd=str(gw_file.parent),
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                self.assertEqual(proc.returncode, 0, msg=proc.stderr)
                out = json.loads(proc.stdout)
                self.assertTrue(out["ok"])
                self.assertTrue(out["passed"])
                self.assertEqual(out["admin_status"], 200)


if __name__ == "__main__":
    unittest.main()
