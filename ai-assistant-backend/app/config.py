from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    db_server: str = "localhost\\SQLEXPRESS"
    db_database: str = "LottoTry"
    db_schema: str = "dbo"
    db_driver: str = "ODBC Driver 17 for SQL Server"
    db_auth: str = "windows"  # windows | sql
    db_username: str = ""
    db_password: str = ""
    db_encrypt: str = "yes"
    db_trust_server_certificate: str = "yes"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000"
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-chat"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def sqlalchemy_url(self) -> URL:
        query = {
            "driver": self.db_driver,
            "Encrypt": self.db_encrypt,
            "TrustServerCertificate": self.db_trust_server_certificate,
        }
        if self.db_auth.lower() == "windows":
            query["Trusted_Connection"] = "yes"
            return URL.create(
                "mssql+pyodbc", host=self.db_server, database=self.db_database, query=query
            )
        if self.db_auth.lower() == "sql":
            if not self.db_username:
                raise ValueError("DB_USERNAME is required when DB_AUTH=sql")
            return URL.create(
                "mssql+pyodbc", username=self.db_username, password=self.db_password,
                host=self.db_server, database=self.db_database, query=query
            )
        raise ValueError("DB_AUTH must be either 'windows' or 'sql'")

    @property
    def allowed_origins(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
