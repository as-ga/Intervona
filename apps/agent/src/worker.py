"""Run the LiveKit voice worker and persist results through the agent API."""

from __future__ import annotations

from livekit.agents import (
    AgentSession,
    JobContext,
    JobProcess,
    WorkerOptions,
    cli,
    metrics,
)

from core.config import get_settings
from core.deps import build_deps
from core.logging import get_logger
from core.tracing import add_event, start_trace
from live import state
from live.director import Director
from live.flusher import TranscriptFlusher
from live.guard import SessionGuard
from live.guard import wrap_up_line as guard_wrap_up_line
from live.interviewer import Interviewer
from live.socratic import SocraticCoach
from live.state import InterviewUserdata
from shared_models import InterviewContext, RoomMetadata, ScoreRequest

log = get_logger(__name__)


def wire_audio_path_logging(ctx: JobContext, session) -> None:
    """INFO-level tracing of the candidate→agent audio path."""

    def _kind(pub) -> str:
        return str(getattr(pub, "kind", "?"))

    @ctx.room.on("participant_connected")
    def _on_participant(p) -> None:
        log.info("audio-path: participant connected identity=%s", p.identity)

    @ctx.room.on("track_published")
    def _on_published(pub, p) -> None:
        log.info("audio-path: track PUBLISHED kind=%s muted=%s by %s",
                 _kind(pub), getattr(pub, "muted", "?"), p.identity)

    @ctx.room.on("track_subscribed")
    def _on_subscribed(track, pub, p) -> None:
        log.info("audio-path: track SUBSCRIBED kind=%s from %s",
                 _kind(pub), p.identity)

    @ctx.room.on("track_muted")
    def _on_muted(p, pub) -> None:
        log.info("audio-path: track MUTED kind=%s by %s",
                 _kind(pub), p.identity)

    @ctx.room.on("track_unmuted")
    def _on_unmuted(p, pub) -> None:
        log.info("audio-path: track UNMUTED kind=%s by %s",
                 _kind(pub), p.identity)

    for p in ctx.room.remote_participants.values():
        pubs = {sid: _kind(pub) for sid, pub in p.track_publications.items()}
        log.info("audio-path: already present identity=%s tracks=%s",
                 p.identity, pubs)

    @session.on("user_state_changed")
    def _on_user_state(ev) -> None:
        log.info("audio-path: user state -> %s", getattr(ev, "new_state", ev))

    @session.on("user_input_transcribed")
    def _on_user_transcribed(ev) -> None:
        log.info("audio-path: user transcript final=%s len=%d",
                 getattr(ev, "is_final", "?"), len(getattr(ev, "transcript", "") or ""))


def wire_transcript_capture(
    session, userdata: InterviewUserdata, *, tag_questions: bool = True
) -> None:
    """Capture committed candidate and interviewer turns."""

    @session.on("conversation_item_added")
    def _on_item(ev) -> None:
        item = ev.item
        role = getattr(item, "role", None)
        text = getattr(item, "text_content", None)
        if role in ("user", "assistant") and text:
            # Trace turn metadata without storing spoken text.
            add_event("turn", {"role": role, "chars": len(text)})
            if tag_questions:
                state.add_turn(userdata, role, text)
            else:
                userdata.transcript.append({"role": role, "text": text})


_STT_LANG = {"en": "en", "hinglish": "hi"}
_TTS_LANG = {"en": "en", "hinglish": "hi"}


def _stt_lang(language: str, mixed: bool) -> str:
    return "multi" if mixed else _STT_LANG.get(language, "en")


def _deepgram_stt(lang: str, model: str, api_key=None):
    """Return a configured deepgram.STT instance with tuned params for each language tier."""
    from livekit.plugins import deepgram

    is_nova3 = model == "nova-3"
    kwargs = dict(  # noqa: C408 - kwargs dict is mutated/expanded below; dict() reads better here
        language=lang,
        model=model,
        punctuate=True,
        filler_words=True,
        vad_events=True,
        numerals=is_nova3,
        smart_format=True,
        endpointing_ms=25 if is_nova3 else 300,
    )
    if api_key is not None:
        kwargs["api_key"] = api_key
    return deepgram.STT(**kwargs)


def _local_whisper_stt(settings, language: str, mixed: bool, vad=None):
    """Use VAD to segment audio for the non-streaming Whisper API."""
    from livekit.agents import stt as agents_stt
    from livekit.plugins import openai

    return agents_stt.StreamAdapter(
        stt=openai.STT(
            model=settings.whisper_model,
            language=_STT_LANG.get(language, "en"),
            detect_language=mixed,
            base_url=settings.whisper_base_url,
            # The OpenAI plugin still requires a nonempty key.
            api_key=settings.local_api_key,
        ),
        vad=vad or build_vad(),
    )


def build_stt(settings, language="en", mixed=False, vad=None):
    lang = _stt_lang(language, mixed)
    if _provider(settings, "stt") in _LOCAL_STT:
        return _local_whisper_stt(settings, language, mixed, vad=vad)
    model = "nova-3" if lang in ("en", "multi") else "nova-2"
    provider = _provider(settings, "stt")
    if provider == "deepgram" and settings.deepgram_api_key:
        return _deepgram_stt(lang, model, api_key=settings.deepgram_api_key)
    if provider == "soniox" and settings.soniox_api_key:
        from livekit.plugins import soniox

        return soniox.STT(api_key=settings.soniox_api_key)
    log.warning(
        "build_stt: no configured STT provider/key; using Deepgram default")
    return _deepgram_stt(lang, model)


def _require_live_providers(settings) -> None:
    """Fail fast when a selected real live provider is missing its credential."""
    missing: list[str] = []
    llm = (settings.llm_provider or "").lower()
    if llm == "gemini" and not settings.gemini_api_key:
        missing.append("GEMINI_API_KEY (LLM_PROVIDER=gemini)")
    elif llm == "openai" and not settings.openai_api_key:
        missing.append("OPENAI_API_KEY (LLM_PROVIDER=openai)")
    stt = (settings.stt_provider or "").lower()
    if stt == "deepgram" and not settings.deepgram_api_key:
        missing.append("DEEPGRAM_API_KEY (STT_PROVIDER=deepgram)")
    elif stt == "soniox" and not settings.soniox_api_key:
        missing.append("SONIOX_API_KEY (STT_PROVIDER=soniox)")
    tts = (settings.tts_provider or "").lower()
    if tts == "cartesia" and not settings.cartesia_api_key:
        missing.append("CARTESIA_API_KEY (TTS_PROVIDER=cartesia)")
    elif tts == "elevenlabs" and not settings.elevenlabs_api_key:
        missing.append("ELEVENLABS_API_KEY (TTS_PROVIDER=elevenlabs)")
    missing.extend(_unreachable_local_providers(settings))
    if missing:
        raise RuntimeError(
            "Live interview cannot start — missing provider credentials: "
            + "; ".join(missing)
        )


_LOCAL_LLM = frozenset({"ollama", "vllm", "llamacpp", "lmstudio", "local"})
_LOCAL_STT = frozenset(
    {"whisper", "faster-whisper", "qwen3-asr", "qwen-asr", "speaches", "local"})
_LOCAL_TTS = frozenset({"kokoro", "local"})

_LOCAL_PROVIDERS = {
    "llm_provider": (_LOCAL_LLM, "ollama_base_url", "OLLAMA_BASE_URL"),
    "stt_provider": (_LOCAL_STT, "whisper_base_url", "WHISPER_BASE_URL"),
    "tts_provider": (_LOCAL_TTS, "kokoro_base_url", "KOKORO_BASE_URL"),
}


def _provider(settings, stage: str) -> str:
    """Normalized provider value for a stage."""
    return (getattr(settings, f"{stage}_provider", "") or "").strip().lower()


def _unreachable_local_providers(settings) -> list[str]:
    """Local providers have no credential — an unreachable server is the failure."""
    import httpx

    problems: list[str] = []
    for field, (accepted, url_field, env_name) in _LOCAL_PROVIDERS.items():
        stage = field.removesuffix("_provider")
        selected = _provider(settings, stage)
        if selected not in accepted:
            continue
        base = (getattr(settings, url_field, "") or "").rstrip("/")
        if not base:
            problems.append(f"{env_name} ({field.upper()}={selected})")
            continue
        try:
            httpx.get(f"{base}/models",
                      timeout=settings.local_probe_timeout_sec)
        except Exception as exc:  # noqa: BLE001 - any failure to reach it is fatal
            # Only transport failures make a provider unreachable.
            problems.append(
                f"{env_name}={base} unreachable ({type(exc).__name__}: {exc})")
    return problems


def build_llm(settings):
    provider = _provider(settings, "llm")
    if provider in _LOCAL_LLM:
        from livekit.plugins import openai

        model = settings.ollama_model_live or settings.ollama_model
        if settings.ollama_model_live:
            log.info(
                "build_llm: local live tier — turn path on %r (prep/scoring stays on %r)",
                settings.ollama_model_live,
                settings.ollama_model,
            )
        return openai.LLM(
            model=model,
            base_url=settings.ollama_base_url,
            api_key=settings.local_api_key,
            # Disable Qwen reasoning on live turns to reduce response latency.
            reasoning_effort="none",
            max_completion_tokens=512,
        )
    if provider == "openai" and settings.openai_api_key:
        from livekit.plugins import openai

        return openai.LLM(model=settings.openai_model, api_key=settings.openai_api_key)
    if provider == "gemini" and settings.gemini_api_key:
        from livekit.plugins import google

        return google.LLM(model=settings.gemini_model_live, api_key=settings.gemini_api_key)
    log.warning(
        "build_llm: no configured LLM provider/key; using OpenAI default")
    from livekit.plugins import openai

    return openai.LLM()


_CARTESIA_LANGS = {"en", "es", "fr", "de", "ja", "zh",
                   "pt", "hi", "it", "ko", "nl", "pl", "ru", "sv", "tr"}


_KOKORO_VOICE = {
    "en": "af_heart",
    "hinglish": "hf_alpha",
}


def _local_kokoro_tts(settings, language="en"):
    """Adapt non-streaming Kokoro audio for LiveKit."""
    from livekit.agents import tts as agents_tts
    from livekit.plugins import openai
    from livekit.plugins.openai.tts import AUDIO_STREAM_MODELS

    # Use an audio-stream model ID so the plugin reads PCM instead of SSE.
    model = settings.kokoro_model
    if model not in AUDIO_STREAM_MODELS:
        log.warning(
            "build_tts: KOKORO_MODEL=%r is outside %s, which would produce SILENT "
            "audio with no error; using 'tts-1' instead (kokoro-fastapi ignores "
            "the model name).",
            model,
            sorted(AUDIO_STREAM_MODELS),
        )
        model = "tts-1"

    voice = settings.kokoro_voice or _KOKORO_VOICE.get(language, "af_heart")

    return agents_tts.StreamAdapter(
        tts=openai.TTS(
            model=model,
            voice=voice,
            base_url=settings.kokoro_base_url,
            api_key=settings.local_api_key,
            response_format=settings.kokoro_response_format,
        )
    )


def build_tts(settings, language="en"):
    lang = _TTS_LANG.get(language, "en")
    provider = _provider(settings, "tts")
    needs_non_cartesia = language not in _CARTESIA_LANGS

    if provider in _LOCAL_TTS:
        if language in _KOKORO_VOICE or settings.kokoro_voice:
            return _local_kokoro_tts(settings, language)
        log.warning(
            "build_tts: Kokoro has no voice for %r; falling back to a cloud voice. "
            "Set KOKORO_VOICE to force a specific one.",
            language,
        )

    if (provider == "elevenlabs" or needs_non_cartesia) and settings.elevenlabs_api_key:
        from livekit.plugins import elevenlabs

        return elevenlabs.TTS(
            api_key=settings.elevenlabs_api_key,
            model=settings.elevenlabs_model,
            voice_id="EXAVITQu4vr4xnSDxMaL",
            language=lang,
        )

    if needs_non_cartesia and provider != "elevenlabs" and settings.gemini_api_key:
        from livekit.plugins.google.beta import GeminiTTS

        log.info(
            "build_tts: %r unsupported by Cartesia; using Gemini TTS fallback", language)
        return GeminiTTS(model=settings.gemini_tts_model, api_key=settings.gemini_api_key)

    if provider == "cartesia" and settings.cartesia_api_key:
        from livekit.plugins import cartesia

        return cartesia.TTS(api_key=settings.cartesia_api_key, language=lang)
    log.warning(
        "build_tts: no configured TTS provider/key; using Cartesia default")
    from livekit.plugins import cartesia

    return cartesia.TTS(language=lang)


_EOU_MODEL_LANGS = frozenset(
    {"en", "es", "fr", "de", "it", "pt", "nl", "zh", "ja", "ko", "id", "tr", "ru"}
)


def build_turn_handling(language: str = "en") -> dict:
    """Use semantic turn detection when available, with a silence-based fallback."""
    handling: dict = {"interruption": {"min_words": 3}}
    if language in _EOU_MODEL_LANGS:
        try:
            from livekit.plugins.turn_detector.multilingual import (
                MultilingualModel,
            )

            handling["turn_detection"] = MultilingualModel()
            return handling
        except Exception:  # noqa: BLE001 - optional model; fall through to endpointing
            log.warning(
                "build_turn_handling: turn-detector unavailable; using endpointing")
    handling["endpointing"] = {"min_delay": 1.2, "max_delay": 4.0}
    return handling


def build_room_options(settings):
    """Enable noise cancellation only for supported LiveKit Cloud sessions."""
    url = settings.livekit_url or ""
    if not settings.enable_bvc or "livekit.cloud" not in url:
        return None
    try:
        from livekit.agents.voice.room_io import AudioInputOptions, RoomOptions
        from livekit.plugins import noise_cancellation

        return RoomOptions(audio_input=AudioInputOptions(noise_cancellation=noise_cancellation.BVC()))
    except Exception:  # noqa: BLE001 - optional plugin; raw audio still works
        log.warning(
            "build_room_options: noise-cancellation unavailable; using raw mic audio")
        return None


def build_conn_options(settings):
    """Widen the SDK's 10s per-request ceiling when a local model is selected."""
    if not any(
        _provider(settings, stage) in accepted
        for stage, accepted in (("llm", _LOCAL_LLM), ("stt", _LOCAL_STT), ("tts", _LOCAL_TTS))
    ):
        return None

    from livekit.agents import APIConnectOptions
    from livekit.agents.voice.agent_session import SessionConnectOptions

    opts = APIConnectOptions(
        timeout=settings.local_provider_timeout_sec, max_retry=1)
    log.info(
        "build_conn_options: local provider selected; per-request timeout %.0fs",
        settings.local_provider_timeout_sec,
    )
    return SessionConnectOptions(
        stt_conn_options=opts, llm_conn_options=opts, tts_conn_options=opts
    )


def build_vad(proc: JobProcess | None = None):
    """Return the Silero VAD, preferring the prewarmed per-process instance."""
    if proc is not None and "vad" in proc.userdata:
        return proc.userdata["vad"]
    from livekit.plugins import silero

    return silero.VAD.load()


def prewarm(proc: JobProcess) -> None:
    """Load the VAD model once per job process (LiveKit prewarm best practice)."""
    from livekit.plugins import silero

    proc.userdata["vad"] = silero.VAD.load()


def _api_base(settings) -> str:
    """Base URL for the prep/score API: AGENT_API_URL, else same-host default."""
    return (settings.agent_api_url or f"http://localhost:{settings.agent_api_port}").rstrip("/")


def _internal_headers(settings) -> dict[str, str]:
    """Auth header for the agent API's guarded write endpoints when configured."""
    secret = getattr(settings, "internal_api_secret", None)
    return {"X-Internal-Secret": secret} if secret else {}


def _session_id_from_room(ctx: JobContext) -> str:
    """Derive the session id for this job."""
    job_metadata = getattr(getattr(ctx, "job", None), "metadata", None)
    if job_metadata:
        try:
            return RoomMetadata.model_validate_json(job_metadata).session_id
        except Exception as exc:  # noqa: BLE001 - tolerate malformed metadata
            log.warning(
                "worker: bad job metadata, trying room metadata (%s)", exc)
    metadata = getattr(ctx.room, "metadata", None)
    if metadata:
        try:
            return RoomMetadata.model_validate_json(metadata).session_id
        except Exception as exc:  # noqa: BLE001 - tolerate malformed metadata
            log.warning("worker: bad room metadata, using room name (%s)", exc)
    return ctx.room.name


async def _load_context_via_api(session_id: str, settings) -> InterviewContext | None:
    """Fetch the prepped InterviewContext from the prep API over HTTP."""
    import httpx

    url = f"{_api_base(settings)}/api/session/{session_id}"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(url)  # GET read path is unguarded
    except Exception:
        log.exception("worker: failed to reach %s", url)
        return None
    if resp.status_code != 200:
        log.error("worker: GET %s -> %s", url, resp.status_code)
        return None
    view = resp.json()
    ctx_data = view.get("context")
    if not ctx_data:
        log.error("worker: session %s has no ready context", session_id)
        return None
    if view.get("scorecard") is not None:
        ctx_data = {**ctx_data, "scorecard": view["scorecard"]}
    return InterviewContext.model_validate(ctx_data)


async def _load_context_with_retry(session_id: str, settings, *, timeout_sec: float = 60.0) -> InterviewContext | None:
    """Wait for prep if the candidate enters before the plan is ready."""
    import asyncio

    import httpx

    deadline = asyncio.get_event_loop().time() + timeout_sec
    attempt = 0
    while True:
        attempt += 1
        try:
            ctx = await _load_context_via_api(session_id, settings)
        except (httpx.HTTPError, ValueError, KeyError):
            ctx = None
        if ctx is not None:
            if attempt > 1:
                log.info(
                    "worker: context for %s ready after %d attempts", session_id, attempt)
            return ctx
        if asyncio.get_event_loop().time() >= deadline:
            return None
        await asyncio.sleep(2.0)


async def entrypoint(ctx: JobContext) -> None:
    settings = get_settings()
    deps = build_deps(settings)

    _require_live_providers(settings)

    await ctx.connect()
    session_id = _session_id_from_room(ctx)
    is_coaching = ctx.room.name == f"coach-{session_id}"

    interview_ctx = await _load_context_with_retry(session_id, settings)
    if interview_ctx is None:
        log.error(
            "worker: no InterviewContext for session %s; aborting", session_id)
        return

    userdata = InterviewUserdata(ctx=interview_ctx, session_id=session_id)

    lang_mode = interview_ctx.plan.language_mode

    _live_trace = start_trace(
        "coach" if is_coaching else "live",
        session_id=session_id,
        metadata={
            "language": lang_mode.primary,
            "questions": len(interview_ctx.plan.questions),
        },
    )
    _live_trace.__enter__()
    add_event("live.start", {"questions": len(interview_ctx.plan.questions)})
    vad = build_vad(ctx.proc)
    conn_options = build_conn_options(settings)
    session: AgentSession[InterviewUserdata] = AgentSession(
        userdata=userdata,
        stt=build_stt(settings, lang_mode.primary, lang_mode.mixed, vad=vad),
        llm=build_llm(settings),
        tts=build_tts(settings, lang_mode.primary),
        vad=vad,
        **({"conn_options": conn_options} if conn_options else {}),
        turn_handling=build_turn_handling(lang_mode.primary),
    )

    wire_transcript_capture(session, userdata)
    wire_audio_path_logging(ctx, session)

    director = Director(
        userdata, enable_adaptive=settings.enable_adaptive_difficulty
    )
    if not is_coaching:
        director.start()

    guard = SessionGuard(
        session,
        userdata,
        max_duration_sec=settings.max_interview_duration_sec,
        max_turns=settings.max_interview_turns,
        wrap_up_line=(
            ("Aaj ki practice yahin khatam karte hain." if lang_mode.primary == "hinglish"
             else "We're at time for this practice session. Let's wrap up here.")
            if is_coaching else guard_wrap_up_line(lang_mode.primary)
        ),
    )

    usage_collector = metrics.UsageCollector()

    @session.on("metrics_collected")
    def _on_metrics(ev) -> None:
        usage_collector.collect(ev.metrics)

    api_base = _api_base(settings)

    async def _persist_via_api(has_answers: bool) -> bool:
        """Persist the live result through the API process."""
        import httpx

        payload = {
            "context": userdata.ctx.model_dump(),
            "transcript": userdata.transcript,
            "status": None if has_answers else "no_answers",
        }
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(
                    f"{api_base}/api/session/{session_id}/live-result",
                    json=payload,
                    headers=_internal_headers(settings),
                )
            return resp.status_code == 200
        except Exception:
            log.exception("worker: live-result POST failed for %s", session_id)
            return False

    async def _flush_checkpoint(context, transcript: list[dict]) -> None:
        """Off-path partial persist for the TranscriptFlusher (non-terminal)."""
        import httpx

        payload = {
            "context": context.model_dump(),
            "transcript": transcript,
            "status": None,
        }
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.post(
                f"{api_base}/api/session/{session_id}/live-result",
                json=payload,
                headers=_internal_headers(settings),
            )

    flusher = TranscriptFlusher(
        userdata,
        _flush_checkpoint,
        interval_sec=settings.transcript_flush_interval_sec,
    )

    async def _persist_via_repo(has_answers: bool) -> bool:
        """Direct SQLAlchemy repository fallback."""
        try:
            await deps.repo.save_transcript(session_id, userdata.transcript)
        except Exception:
            log.exception("worker: save_transcript failed for %s", session_id)
        try:
            await deps.repo.save_context(session_id, userdata.ctx)
        except Exception:
            log.exception(
                "worker: save_context FAILED for %s — answers not persisted; "
                "skipping scoring to avoid a blank scorecard",
                session_id,
            )
            try:
                await deps.repo.update_status(session_id, "error")
            except Exception:
                log.exception(
                    "worker: update_status(error) failed for %s", session_id)
            return False
        if not has_answers:
            try:
                await deps.repo.update_status(session_id, "no_answers")
            except Exception:
                log.exception(
                    "worker: update_status(no_answers) failed for %s", session_id)
        return True

    async def _on_shutdown() -> None:
        try:
            add_event(
                "live.end",
                {
                    "turns": len(userdata.transcript),
                    "answers": len(
                        [a for a in userdata.ctx.answers if (
                            a.transcript or "").strip()]
                    ),
                },
            )
        finally:
            # Trace failures must not interrupt result persistence.
            try:
                _live_trace.__exit__(None, None, None)
            except Exception:
                log.exception(
                    "worker: live trace close failed for %s; continuing", session_id)

        # Stop checkpoint writes before saving the final result.
        await flusher.aclose()
        await guard.aclose()
        await director.aclose()

        try:
            summary = usage_collector.get_summary()
            log.info("worker: session %s usage: %s", session_id, summary)
        except Exception:
            log.exception("worker: usage summary failed for %s", session_id)

        if is_coaching:
            if userdata.transcript:
                await deps.repo.save_coach_transcript(session_id, userdata.transcript)
            return

        # Recover answers from the transcript when the model skipped save_answer.
        recovered = state.reconstruct_answers(userdata)
        if recovered:
            log.info(
                "worker: session %s recovered %d answer(s) from transcript",
                session_id,
                recovered,
            )

        # Empty transcripts do not count as answers.
        has_answers = any((a.transcript or "").strip()
                          for a in userdata.ctx.answers)

        # Scoring reads the saved answers through the API.
        persisted = await _persist_via_api(has_answers)
        if not persisted:
            persisted = await _persist_via_repo(has_answers)
        if not persisted or not has_answers:
            if not has_answers:
                log.info(
                    "worker: session %s has no answers; skipping scoring", session_id)
            return

        try:
            import httpx

            req = ScoreRequest(session_id=session_id)
            score_timeout = httpx.Timeout(10.0, read=600.0)
            async with httpx.AsyncClient(timeout=score_timeout) as client:
                await client.post(
                    f"{api_base}/api/score",
                    json=req.model_dump(),
                    headers=_internal_headers(settings),
                )
        except Exception:
            log.exception("worker: scoring trigger failed for %s", session_id)

    ctx.add_shutdown_callback(_on_shutdown)

    room_options = build_room_options(settings)
    start_kwargs = {
        "room_options": room_options} if room_options is not None else {}
    await session.start(
        agent=SocraticCoach(interview_ctx) if is_coaching else Interviewer(userdata),
        room=ctx.room,
        **start_kwargs,
    )

    guard.start()
    if not is_coaching:
        flusher.start()


def main() -> None:
    settings = get_settings()
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            prewarm_fnc=prewarm,
            ws_url=settings.livekit_url,
            api_key=settings.livekit_api_key,
            api_secret=settings.livekit_api_secret,
            # Match the worker name to the frontend token’s agent dispatch.
            agent_name=getattr(settings, "livekit_agent_name", None)
            or "intervona-interviewer",
            shutdown_process_timeout=settings.shutdown_process_timeout_sec,
        )
    )


if __name__ == "__main__":
    main()
