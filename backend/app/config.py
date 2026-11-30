from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./data/app.db"
    public_base_url: str = "https://raspberrypi-fred.taile1c444.ts.net:8443"
    static_dir: str = "../frontend/dist"
    enable_scheduler: bool = True

    # Eine Strava-API-App pro Profil (Strava erlaubt neuen Apps nur einen Athleten)
    strava_frederik_client_id: str = ""
    strava_frederik_client_secret: str = ""
    strava_hannah_client_id: str = ""
    strava_hannah_client_secret: str = ""

    anthropic_api_key: str = ""

    def strava_credentials(self, slug: str) -> tuple[str, str] | None:
        cid = getattr(self, f"strava_{slug}_client_id", "")
        secret = getattr(self, f"strava_{slug}_client_secret", "")
        return (cid, secret) if cid and secret else None


settings = Settings()
