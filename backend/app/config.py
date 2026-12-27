from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    llm_model: str = "anthropic:claude-sonnet-5-5"
    ollama_base_url: str = "http://127.0.0.1:11434"
    database_url: str = ""  # empty -> a local SQLite file, handy for development
    cookie_secure: bool = False  # set to true when Koru is served over https
    web_dist: str = "../web/dist"  # built web app, served at / when it exists

    @property
    def sqlalchemy_url(self) -> str:
        if not self.database_url:
            return "sqlite:///./koru.db"
        for prefix in ("postgresql://", "postgres://"):
            if self.database_url.startswith(prefix):
                return "postgresql+psycopg://" + self.database_url.removeprefix(prefix)
        return self.database_url

    @property
    def is_postgres(self) -> bool:
        return self.sqlalchemy_url.startswith("postgresql")


settings = Settings()
