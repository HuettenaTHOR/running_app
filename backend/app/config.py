from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./data/app.db"
    public_base_url: str = "https://raspberrypi-fred.taile1c444.ts.net:8443"
    static_dir: str = "../frontend/dist"


settings = Settings()
