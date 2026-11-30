from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./data/app.db"
    public_base_url: str = "https://raspberrypi-fred.taile1c444.ts.net:8443"
    static_dir: str = "../frontend/dist"
    enable_scheduler: bool = True

    # Strava-API-Apps; ein Profil ohne eigene App nutzt die der anderen Person
    strava_frederik_client_id: str = ""
    strava_frederik_client_secret: str = ""
    strava_hannah_client_id: str = ""
    strava_hannah_client_secret: str = ""

    anthropic_api_key: str = ""

    # Google-Kalender über ein Service-Konto, mit dem der Kalender geteilt ist
    google_calendar_id: str = ""
    google_service_account_file: str = "/data/google-service-account.json"

    def _own_strava_app(self, slug: str) -> tuple[str, str] | None:
        cid = getattr(self, f"strava_{slug}_client_id", "")
        secret = getattr(self, f"strava_{slug}_client_secret", "")
        return (cid, secret) if cid and secret else None

    def strava_credentials(self, slug: str) -> tuple[str, str] | None:
        """Eigene Strava-App des Profils, sonst die App der anderen Person mitnutzen.

        Für eine eigene App braucht man ein Strava-Abo; zum Autorisieren einer fremden
        App nicht. Eine App kann bis zu 10 Athleten bedienen.
        """
        return self._own_strava_app(slug) or next(
            (c for other in ("frederik", "hannah") if (c := self._own_strava_app(other))), None
        )


settings = Settings()
