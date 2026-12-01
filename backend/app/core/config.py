from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

# <repo root>; /srv in the Docker image.
ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://bamba:bamba@localhost:5432/bamba_guide_studio"
    # Production passes the raw password separately; URL.create handles @, %, /, etc.
    db_password: SecretStr | None = None
    db_host: str = "localhost"
    db_port: int = 5432
    db_user: str = "bamba"
    db_name: str = "bamba_guide_studio"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # At startup, import approved guides from this folder that Studio does not hold yet.
    load_published_guides: bool = True
    # Publish writes approved guides here, and links each one from guides_dir.
    published_guides_dir: Path = ROOT / "exports" / "curated_poems"
    guides_dir: Path = ROOT / "guides" / "json"
    # Publish writes approved Journeys here; startup and Refresh load them back.
    published_journeys_dir: Path = ROOT / "exports" / "journeys"
    # Journey drafts and their cover images. Refresh adds new ones from here.
    journeys_dir: Path = ROOT / "guides" / "journeys"
    # Enable only on the authoritative Hetzner instance, never an editorial laptop.
    content_sync_enabled: bool = False
    content_repository: str = "git@github.com:jetridl/bamba-content.git"
    content_branch: str = "main"
    content_sync_dir: Path = ROOT / ".content-publisher"
    # Optional local bamba-content/inputs for development. Never enables publishing.
    # Production Refresh fetches inputs from content_repository when sync is enabled.
    content_inputs_dir: Path | None = None
    content_sync_interval_seconds: int = 60
    content_git_timeout_seconds: int = 30
    content_git_name: str = "Bamba Studio"
    content_git_email: str = "studio@bambapoetry.app"

    # Sign-in. "cloudflare": every /api request carries a Cloudflare Access token,
    # checked against the team's keys and the Access application's AUD tag.
    # "dev": no Cloudflare, for a laptop and the tests; never on the server.
    auth_mode: str = "cloudflare"
    # The Zero Trust team domain, for example bamba.cloudflareaccess.com.
    cf_access_team_domain: str = ""
    # The Access application's Application Audience (AUD) tag.
    cf_access_aud: str = ""
    # Comma-separated emails that are always admins, so the Studio can never lock them out.
    studio_admin_emails: str = ""
    # In dev mode, the signed-in admin. A request may name another user with X-Studio-Dev-User.
    dev_user_email: str = "admin@localhost"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("content_inputs_dir", mode="before")
    @classmethod
    def blank_input_directory(cls, value: object) -> object:
        return None if value == "" else value

    @property
    def admin_emails(self) -> set[str]:
        return {email.strip().lower() for email in self.studio_admin_emails.split(",") if email.strip()}

    @property
    def database_connection_url(self) -> URL | str:
        if self.db_password is None:
            return self.database_url
        return URL.create(
            "postgresql+psycopg",
            username=self.db_user,
            password=self.db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )


settings = Settings()
