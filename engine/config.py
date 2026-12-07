"""Zero-dependency runtime configuration loader (.env + environment variables)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional


DEFAULT_SUBSTACK_PUBLICATION_URL = "https://faultlessai.substack.com"
DEFAULT_X_PROFILE_URL = "https://x.com"


def _clean_public_whop_url(raw_val: str) -> str:
    """Sanitize a public Whop checkout/product URL, rejecting seller `/dashboard/` links."""
    val = str(raw_val or "").strip()
    if not val:
        return ""
    low = val.lower()
    if "/dashboard/" in low or not low.startswith("https://"):
        return ""
    trimmed = val.rstrip("/")
    if "whop.com/" in low:
        after_host = trimmed.split("://", 1)[1].split("/", 1)
        path_segs = [s for s in (after_host[1].split("/") if len(after_host) > 1 else []) if s]
        if len(path_segs) >= 2:
            return trimmed + "/"
    return trimmed


def parse_dotenv_file(env_path: Path) -> dict[str, str]:
    """Parse a `.env` file safely without executing shell syntax."""
    values: dict[str, str] = {}
    if not env_path.is_file():
        return values
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and ((val[0] == val[-1] == '"') or (val[0] == val[-1] == "'")):
            val = val[1:-1]
        if key:
            values[key] = val
    return values


@dataclass(frozen=True)
class AppConfig:
    project_root: Path
    db_path: Path
    site_dir: Path
    exports_dir: Path
    dist_dir: Path
    devto_api_key: str
    publish_mode: str  # "draft" | "live"
    kofi_profile_url: str
    primary_store_url: str
    mirror_store_url: str
    canonical_base_url: str
    author_name: str
    timezone: str
    brand_name: str = "Faultless AI"
    devto_organization_id: Optional[int] = None
    lemonsqueezy_store_url: str = ""
    lemonsqueezy_api_key: str = ""
    lemonsqueezy_store_id: str = ""
    gumroad_store_url: str = ""
    gumroad_access_token: str = ""
    blogger_blog_id: str = ""
    blogger_client_id: str = ""
    blogger_client_secret: str = ""
    blogger_refresh_token: str = ""
    blogger_publish_mode: str = "draft"  # "draft" | "live"
    pinterest_access_token: str = ""
    pinterest_board_id: str = ""
    patreon_url: str = ""
    patreon_creator_access_token: str = ""
    patreon_campaign_id: str = ""
    patreon_client_id: str = ""
    patreon_client_secret: str = ""
    patreon_creator_refresh_token: str = ""
    whop_company_id: str = ""
    whop_store_url: str = ""
    whop_free_checkout_url: str = ""
    whop_micro_checkout_url: str = ""
    whop_impulse_checkout_url: str = ""
    whop_paid_checkout_url: str = ""
    whop_challenge_checkout_url: str = ""
    whop_affiliate_handle: str = ""
    whop_api_key: str = ""
    whop_webhook_secret: str = ""
    whop_forum_experience_id: str = ""
    whop_chat_experience_id: str = ""
    nasio_store_url: str = ""
    nasio_webhook_secret: str = ""
    substack_publication_url: str = ""
    x_profile_url: str = ""
    experiment_start_date: str = "2026-11-18"
    experiment_end_date: str = "2026-12-18"
    daily_budget_start_iso: str = "2026-12-06T15:30:00+05:30"
    daily_budget_target_cents: int = 100
    daily_views_target: int = 1000
    daily_budget_cutoff_hour: int = 15
    daily_budget_cutoff_minute: int = 30

    @property
    def whop_dashboard_url(self) -> str:
        cid = self.whop_company_id.strip() or "biz_Af4z3lgivbct7t"
        return f"https://whop.com/dashboard/{cid}/"

    @property
    def is_legacy_nasio_mode(self) -> bool:
        """True only when legacy NASIO_STORE_URL is set without any Whop configuration."""
        return bool(
            self.nasio_store_url
            and not (
                self.whop_company_id
                or self.whop_store_url
                or self.whop_free_checkout_url
                or self.whop_paid_checkout_url
                or self.whop_challenge_checkout_url
                or self.whop_api_key
                or self.whop_webhook_secret
                or self.whop_forum_experience_id
                or self.whop_chat_experience_id
            )
        )

    @property
    def free_checkout_url(self) -> str:
        return (
            self.whop_free_checkout_url
            or self.whop_store_url
            or self.nasio_store_url
            or self.gumroad_store_url
            or self.patreon_url
            or self.lemonsqueezy_store_url
            or self.primary_store_url
            or self.mirror_store_url
            or self.kofi_profile_url
        )

    @property
    def micro_checkout_url(self) -> str:
        return self.whop_micro_checkout_url or self.impulse_checkout_url

    @property
    def impulse_checkout_url(self) -> str:
        return (
            self.whop_impulse_checkout_url
            or self.whop_paid_checkout_url
            or self.whop_store_url
            or self.paid_checkout_url
        )

    @property
    def paid_checkout_url(self) -> str:
        return (
            self.whop_paid_checkout_url
            or self.whop_store_url
            or self.nasio_store_url
            or self.patreon_url
            or self.lemonsqueezy_store_url
            or self.gumroad_store_url
            or self.mirror_store_url
            or self.primary_store_url
            or self.kofi_profile_url
        )

    @property
    def challenge_checkout_url(self) -> str:
        if self.is_legacy_nasio_mode:
            return self.nasio_store_url or self.patreon_url or self.paid_checkout_url
        return (
            self.whop_challenge_checkout_url
            or self.whop_store_url
            or self.patreon_url
            or self.paid_checkout_url
        )

    @classmethod
    def load(
        cls,
        project_root: Optional[Path] = None,
        *,
        environ: Optional[Mapping[str, str]] = None,
        db_path: Optional[Path] = None,
    ) -> "AppConfig":
        root = (project_root or Path(__file__).resolve().parent.parent).resolve()
        file_vals = parse_dotenv_file(root / ".env")
        env_map = dict(file_vals)
        source_env = os.environ if environ is None else environ
        for k, v in source_env.items():
            if v is not None:
                env_map[k] = v

        raw_mode = env_map.get("PUBLISH_MODE", "draft").strip().lower()
        publish_mode = "live" if raw_mode == "live" else "draft"

        raw_blogger_mode = env_map.get("BLOGGER_PUBLISH_MODE", "draft").strip().lower()
        blogger_publish_mode = "live" if raw_blogger_mode == "live" else "draft"

        canonical_base = (
            env_map.get(
                "CANONICAL_BASE_URL",
                "https://nuwansaratharusha.github.io/kofi-devto-autopilot",
            )
            .strip()
            .rstrip("/")
            or "https://nuwansaratharusha.github.io/kofi-devto-autopilot"
        )
        raw_whop_store = env_map.get("WHOP_STORE_URL", "").strip().rstrip("/")
        raw_whop_cid = env_map.get("WHOP_COMPANY_ID", "").strip()
        # Guard against accidentally pasting the seller-only `/dashboard/biz_...` URL into WHOP_STORE_URL
        if "/dashboard/" in raw_whop_store.lower():
            if not raw_whop_cid:
                for seg in raw_whop_store.split("/"):
                    if seg.startswith("biz_"):
                        raw_whop_cid = seg
                        break
            whop_store = ""
        else:
            whop_store = raw_whop_store
        whop_free_url = _clean_public_whop_url(env_map.get("WHOP_FREE_CHECKOUT_URL", ""))
        whop_micro_url = _clean_public_whop_url(env_map.get("WHOP_MICRO_CHECKOUT_URL", ""))
        whop_impulse_url = _clean_public_whop_url(env_map.get("WHOP_IMPULSE_CHECKOUT_URL", ""))
        whop_paid_url = _clean_public_whop_url(env_map.get("WHOP_PAID_CHECKOUT_URL", ""))
        whop_challenge_url = _clean_public_whop_url(env_map.get("WHOP_CHALLENGE_CHECKOUT_URL", ""))
        if whop_store and not (
            whop_free_url and whop_micro_url and whop_impulse_url and whop_paid_url and whop_challenge_url
        ):
            prov_manifest = root / "exports" / "storefront" / "whop_provisioned_catalog.json"
            if prov_manifest.is_file():
                try:
                    raw_prov = json.loads(prov_manifest.read_text(encoding="utf-8"))
                except (OSError, ValueError, TypeError):
                    raw_prov = {}
                if isinstance(raw_prov, Mapping) and raw_prov.get("status") == "provisioned":
                    m_cid = str(raw_prov.get("company_id") or "").strip()
                    if not raw_whop_cid or not m_cid or m_cid == raw_whop_cid:
                        tip_obj = raw_prov.get("supporter_tip_plan")
                        if isinstance(tip_obj, Mapping) and not whop_micro_url:
                            whop_micro_url = _clean_public_whop_url(str(tip_obj.get("checkout_url") or ""))
                        for item in raw_prov.get("products_provisioned") or []:
                            if not isinstance(item, Mapping):
                                continue
                            sku = str(item.get("sku") or "").strip()
                            c_url = _clean_public_whop_url(str(item.get("checkout_url") or ""))
                            p_url = _clean_public_whop_url(str(item.get("product_url") or ""))
                            if sku == "free-idempotent-cron-mini-kit" and not whop_free_url:
                                whop_free_url = c_url or p_url
                            elif sku == "complete-18day-python-reliability-code-pack" and not whop_impulse_url:
                                whop_impulse_url = c_url or p_url
                            elif sku == "production-agent-automation-kit" and not whop_paid_url:
                                whop_paid_url = p_url or c_url
                            elif sku == "nasio-7day-ai-automation-challenge-pack" and not whop_challenge_url:
                                whop_challenge_url = p_url or c_url

        nasio_store = env_map.get("NASIO_STORE_URL", "").strip().rstrip("/")
        patreon_store = env_map.get("PATREON_URL", "").strip().rstrip("/")
        kofi_profile = (
            env_map.get("KOFI_PROFILE_URL", "").strip().rstrip("/")
            or patreon_store
            or whop_store
            or nasio_store
            or canonical_base
        )
        primary_store = (
            env_map.get("PRIMARY_STORE_URL", "").strip().rstrip("/")
            or whop_store
            or nasio_store
            or env_map.get("LEMONSQUEEZY_STORE_URL", "").strip().rstrip("/")
            or patreon_store
            or env_map.get("GUMROAD_STORE_URL", "").strip().rstrip("/")
            or canonical_base
        )
        mirror_store = env_map.get("MIRROR_STORE_URL", "").strip().rstrip("/")
        lemonsqueezy_store = env_map.get("LEMONSQUEEZY_STORE_URL", "").strip().rstrip("/")
        gumroad_store = env_map.get("GUMROAD_STORE_URL", "").strip().rstrip("/")

        raw_aff_handle = env_map.get("WHOP_AFFILIATE_HANDLE", "").strip().lstrip("@")
        if not raw_aff_handle:
            aff_file = root / "products" / "affiliate_partners.json"
            if aff_file.is_file():
                try:
                    aff_obj = json.loads(aff_file.read_text(encoding="utf-8"))
                except (OSError, ValueError, TypeError):
                    aff_obj = {}
                if isinstance(aff_obj, Mapping):
                    raw_aff_handle = str(aff_obj.get("affiliate_handle") or "").strip().lstrip("@")

        raw_org_id = env_map.get("DEVTO_ORGANIZATION_ID", "").strip()
        devto_org_id: Optional[int] = int(raw_org_id) if raw_org_id.isdigit() and int(raw_org_id) > 0 else None

        raw_substack_default = DEFAULT_SUBSTACK_PUBLICATION_URL if environ is None else ""
        substack_pub_url = env_map.get("SUBSTACK_PUBLICATION_URL", raw_substack_default).strip().rstrip("/")

        raw_x_url = env_map.get("X_PROFILE_URL", DEFAULT_X_PROFILE_URL).strip().rstrip("/")
        if raw_x_url and not raw_x_url.startswith(("http://", "https://")):
            raw_x_url = f"https://x.com/{raw_x_url.lstrip('@')}"
        x_profile_url = raw_x_url or DEFAULT_X_PROFILE_URL

        raw_budget_cents = env_map.get("DAILY_BUDGET_TARGET_CENTS", "100").strip()
        budget_cents = int(raw_budget_cents) if raw_budget_cents.isdigit() and int(raw_budget_cents) > 0 else 100
        raw_views_target = env_map.get("DAILY_VIEWS_TARGET", "1000").strip()
        views_target = int(raw_views_target) if raw_views_target.isdigit() and int(raw_views_target) > 0 else 1000
        raw_cut_hr = env_map.get("DAILY_BUDGET_CUTOFF_HOUR", "15").strip()
        cut_hr = int(raw_cut_hr) if raw_cut_hr.isdigit() and 0 <= int(raw_cut_hr) <= 23 else 15
        raw_cut_min = env_map.get("DAILY_BUDGET_CUTOFF_MINUTE", "30").strip()
        cut_min = int(raw_cut_min) if raw_cut_min.isdigit() and 0 <= int(raw_cut_min) <= 59 else 30
        budget_start_iso = (
            env_map.get("DAILY_BUDGET_START_ISO", "2026-12-06T15:30:00+05:30").strip()
            or "2026-12-06T15:30:00+05:30"
        )

        return cls(
            project_root=root,
            db_path=db_path or (root / "state" / "pipeline.db"),
            site_dir=root / "site",
            exports_dir=root / "exports",
            dist_dir=root / "products" / "dist",
            devto_api_key=env_map.get("DEVTO_API_KEY", "").strip(),
            publish_mode=publish_mode,
            kofi_profile_url=kofi_profile,
            primary_store_url=primary_store,
            mirror_store_url=mirror_store,
            canonical_base_url=canonical_base,
            author_name=env_map.get("AUTHOR_NAME", "Tharusha Nuwansara").strip() or "Tharusha Nuwansara",
            brand_name=env_map.get("BRAND_NAME", "Faultless AI").strip() or "Faultless AI",
            devto_organization_id=devto_org_id,
            timezone=env_map.get("TIMEZONE", "Asia/Colombo").strip() or "Asia/Colombo",
            lemonsqueezy_store_url=lemonsqueezy_store,
            lemonsqueezy_api_key=env_map.get("LEMONSQUEEZY_API_KEY", "").strip(),
            lemonsqueezy_store_id=env_map.get("LEMONSQUEEZY_STORE_ID", "").strip(),
            gumroad_store_url=gumroad_store,
            gumroad_access_token=env_map.get("GUMROAD_ACCESS_TOKEN", "").strip(),
            blogger_blog_id=env_map.get("BLOGGER_BLOG_ID", "").strip(),
            blogger_client_id=env_map.get("BLOGGER_CLIENT_ID", "").strip(),
            blogger_client_secret=env_map.get("BLOGGER_CLIENT_SECRET", "").strip(),
            blogger_refresh_token=env_map.get("BLOGGER_REFRESH_TOKEN", "").strip(),
            blogger_publish_mode=blogger_publish_mode,
            pinterest_access_token=env_map.get("PINTEREST_ACCESS_TOKEN", "").strip(),
            pinterest_board_id=env_map.get("PINTEREST_BOARD_ID", "").strip(),
            patreon_url=patreon_store,
            patreon_creator_access_token=env_map.get("PATREON_CREATOR_ACCESS_TOKEN", "").strip(),
            patreon_campaign_id=env_map.get("PATREON_CAMPAIGN_ID", "").strip(),
            patreon_client_id=env_map.get("PATREON_CLIENT_ID", "").strip(),
            patreon_client_secret=env_map.get("PATREON_CLIENT_SECRET", "").strip(),
            patreon_creator_refresh_token=env_map.get("PATREON_CREATOR_REFRESH_TOKEN", "").strip(),
            whop_company_id=raw_whop_cid,
            whop_store_url=whop_store,
            whop_free_checkout_url=whop_free_url,
            whop_micro_checkout_url=whop_micro_url,
            whop_impulse_checkout_url=whop_impulse_url,
            whop_paid_checkout_url=whop_paid_url,
            whop_challenge_checkout_url=whop_challenge_url,
            whop_affiliate_handle=raw_aff_handle,
            whop_api_key=env_map.get("WHOP_API_KEY", "").strip(),
            whop_webhook_secret=env_map.get("WHOP_WEBHOOK_SECRET", "").strip(),
            whop_forum_experience_id=env_map.get("WHOP_FORUM_EXPERIENCE_ID", "").strip(),
            whop_chat_experience_id=env_map.get("WHOP_CHAT_EXPERIENCE_ID", "").strip(),
            nasio_store_url=nasio_store,
            nasio_webhook_secret=env_map.get("NASIO_WEBHOOK_SECRET", "").strip(),
            substack_publication_url=substack_pub_url,
            x_profile_url=x_profile_url,
            experiment_start_date=env_map.get("EXPERIMENT_START_DATE", "2026-11-18").strip() or "2026-11-18",
            experiment_end_date=env_map.get("EXPERIMENT_END_DATE", "2026-12-18").strip() or "2026-12-18",
            daily_budget_start_iso=budget_start_iso,
            daily_budget_target_cents=budget_cents,
            daily_views_target=views_target,
            daily_budget_cutoff_hour=cut_hr,
            daily_budget_cutoff_minute=cut_min,
        )
