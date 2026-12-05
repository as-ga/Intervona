"""Environment settings for providers, persistence, and the live worker."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    llm_provider: str = "mock"
    stt_provider: str = "mock"
    tts_provider: str = "mock"
    search_provider: str = "mock"

    gemini_model: str = "gemini-3.6-flash"
    gemini_model_live: str = "gemini-3.5-flash-lite"
    gemini_tts_model: str = "gemini-2.5-flash-preview-tts"
    openai_model: str = "gpt-5.1-mini"
    elevenlabs_model: str = "eleven_flash_v2_5"

    ollama_base_url: str = "http://localhost:11434/v1"
    ollama_model: str = "qwen3:1.7b"
    ollama_model_live: str = "qwen3:1.7b"
    whisper_base_url: str = "http://localhost:8001/v1"
    whisper_model: str = "Systran/faster-whisper-base"
    kokoro_base_url: str = "http://localhost:8880/v1"
    # tts-1 selects the plugin’s raw audio path for Kokoro.
    kokoro_model: str = "tts-1"
    # An empty value selects a voice by interview language.
    kokoro_voice: str = ""
    # Kokoro PCM must match the plugin’s 24 kHz decoder.
    kokoro_response_format: str = "pcm"
    local_api_key: str = "local"
    local_probe_timeout_sec: float = 2.0
    local_provider_timeout_sec: float = 20.0
    ollama_max_tokens: int = 1400

    gemini_api_key: str | None = None
    openai_api_key: str | None = None
    soniox_api_key: str | None = None
    deepgram_api_key: str | None = None
    cartesia_api_key: str | None = None
    elevenlabs_api_key: str | None = None
    tavily_api_key: str | None = None

    database_url: str | None = None

    livekit_url: str | None = None
    livekit_api_key: str | None = None
    livekit_api_secret: str | None = None
    # Match the agent name in the frontend LiveKit token.
    livekit_agent_name: str = "intervona-interviewer"

    internal_api_secret: str | None = None

    agent_api_port: int = 8000
    agent_api_url: str | None = None

    llm_call_timeout_sec: float = 120.0

    enable_adaptive_difficulty: bool = False

    enable_score_verifier: bool = False
    score_verifier_timeout_sec: float = 60.0

    # BVC can break mic capture in local arm64 containers.
    enable_bvc: bool = False

    max_interview_duration_sec: int = 1200  # 20 min wall-clock hard stop
    max_interview_turns: int = 80  # transcript turns hard stop

    # Leave enough time for the final transcript write.
    shutdown_process_timeout_sec: float = 60.0
    transcript_flush_interval_sec: float = 20.0  # Zero disables checkpoints.

    score_stage_timeout_sec: float = 300.0
    trace_enabled: bool = True
    trace_dir: str = ".intervona/traces"
    trace_include_prompts: bool = False  # Prompt previews may contain CV text.


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance loaded from env / ``.env``."""
    return Settings()
