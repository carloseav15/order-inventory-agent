"""Settings, read from environment variables or a local .env file."""

from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    watsonx_api_key: SecretStr = SecretStr("")
    watsonx_project_id: str = ""
    watsonx_url: str = "https://us-south.ml.cloud.ibm.com"
    watsonx_model_id: str = "ibm/granite-4-h-small"
    database_path: Path = Path("demo.db")

    @property
    def watsonx_ready(self) -> bool:
        return bool(self.watsonx_api_key.get_secret_value() and self.watsonx_project_id)
