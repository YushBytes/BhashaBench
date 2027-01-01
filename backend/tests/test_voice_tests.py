"""Voice bots tested through the free speech tools on this machine.

The real `voice_service` server, adapters, WebSocket bot and run engine, with
one stand-in: instead of Piper and Whisper, a tone whose length says which
sentence it is. The words cross every hop as sound and nothing else.
"""

from __future__ import annotations

import asyncio
import io
import math
import struct
import threading
import wave
from collections.abc import Iterator
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.caller.analysis import names_another_time
from app.core.config import Settings
from app.models import Project
from app.speech.errors import SpeechProviderUnavailableError
from app.speech.models import AudioConfig, SpeechRequest
from app.speech.providers.local import LocalSynthesisProvider
from app.transcription.errors import MalformedProviderResponseError, ProviderUnavailableError
from app.transcription.models import AudioEncoding, TranscriptionRequest
from app.transcription.providers.local import LocalTranscriptionProvider
from reference_bot.app import BotConfig, create_app
from reference_bot.responder import Rule, Script, load_path
from reference_bot.speaking import as_typed
from tests.socket_server import serve, unused_port
from tests.test_bot_tests import (  # noqa: F401 - `executor` and `project` are fixtures
    API,
    SCRIPT,
    TOKEN,
    _connect,
    _Executor,
    _finish,
    _start,
    executor,
    project,
)
from voice_service.hindi import as_written
from voice_service.server import as_said, broken_at, build_server

FRAME = 0.02


class _Tones:
    """Each new sentence gets the next length, 100 ms and up."""

    def __init__(self) -> None:
        self.said: list[str] = []

    def speak(self, text: str, language: str, rate: int, speed: float = 1) -> bytes:
        if text not in self.said:
            self.said.append(text)
        count = round(rate * FRAME * (5 + self.said.index(text)))
        tone = [int(8000 * math.sin(2 * math.pi * 440 * n / rate)) for n in range(count)]
        out = io.BytesIO()
        with wave.open(out, "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(rate)
            handle.writeframes(struct.pack(f"<{count}h", *tone))
        return out.getvalue()

    def listen(self, audio: bytes, language: str) -> str:
        with wave.open(io.BytesIO(audio)) as handle:
            seconds = handle.getnframes() / handle.getframerate()
        return self.said[round(seconds / FRAME) - 5]


ENGLISH = {"en-IN": "whisper-small"}
BOTH = {**ENGLISH, "hi-IN": "indicconformer-hi"}


@pytest.fixture
def tools(request: pytest.FixtureRequest) -> Iterator[str]:
    """Hindi is optional, so a computer has it only when a test asks for it."""
    tones = _Tones()
    languages = getattr(request, "param", ENGLISH)
    server = build_server(("127.0.0.1", 0), tones.speak, tones.listen, languages)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.fixture
def settings(settings: Settings, tools: str) -> Settings:
    return settings.model_copy(
        update={
            "bot_http_allow_loopback": True,
            "speech_provider": "local",
            "transcription_provider": "local",
            "local_voice_url": tools,
        }
    )


def _voice(client: TestClient, project: Project, url: str, **body: Any) -> str:  # noqa: F811
    link = url.replace("http://", "ws://") + "/v1/voice"
    return _connect(client, project, link, protocol="ws_voice", **body)


class TestAVoiceBot:
    def test_is_spoken_with_and_its_flaw_is_found(
        self,
        api_client: TestClient,
        executor: _Executor,  # noqa: F811
        project: Project,  # noqa: F811
        tools: str,
    ) -> None:
        config = BotConfig(token=TOKEN, script=load_path(str(SCRIPT)), voice_service_url=tools)
        with serve(create_app(config)) as url:
            started = _start(api_client, _voice(api_client, project, url))
            assert started.status_code == 202, started.text
            done = _finish(api_client, started.json()["id"])
        assert (done["passed"], done["failed"], done["unjudged"]) == (3, 1, 0), done["cases"]
        assert [c["case"] for c in done["cases"] if c["status"] == "failed"] == ["vague"]
        assert done["voice"] is True
        assert done["reply_time"]["replies"] > 10
        assert any("mishears" in line for line in done["not_checked"])
        assert not any("typed text" in line for line in done["not_checked"])

        run = done["cases"][0]["run_id"]
        said = api_client.get(f"{API}/test-runs/{run}/turns").text
        assert "David Thomas" in said and "Rahul" not in said
        report = api_client.get(f"{API}/test-runs/{run}/report").json()["run"]
        assert report["bot_audio_externally_received"] is True
        assert (report["stt_provider"], report["tts_provider"]) == ("local", "local")
        recording = api_client.get(f"{API}/test-runs/{run}/recording/audio")
        assert recording.content[:4] == b"RIFF"

    def test_can_be_called_on_a_worse_line_and_compared(
        self,
        api_client: TestClient,
        executor: _Executor,  # noqa: F811
        project: Project,  # noqa: F811
        tools: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        spoken_at: list[float] = []
        real = LocalSynthesisProvider.synthesise

        async def listening(self: LocalSynthesisProvider, request: SpeechRequest) -> Any:
            result = await real(self, request)
            spoken_at.append(result.speed)
            return result

        monkeypatch.setattr(LocalSynthesisProvider, "synthesise", listening)
        config = BotConfig(token=TOKEN, script=load_path(str(SCRIPT)), voice_service_url=tools)
        with serve(create_app(config)) as url:
            bot = _voice(api_client, project, url)
            start = f"{API}/bot-integrations/{bot}/tests"
            noisy = api_client.post(start, json={"languages": ["en-IN"], "condition": "noisy_line"})
            first = _finish(api_client, noisy.json()["id"])
            again = {"retest_of": first["id"], "only_not_passed": True}
            same_line = _finish(api_client, api_client.post(start, json=again).json()["id"])
            fast = {**again, "condition": "fast_speech"}
            spoken_at.clear()
            other = _finish(api_client, api_client.post(start, json=fast).json()["id"])
        assert (first["condition"], first["passed"], first["failed"]) == ("noisy_line", 3, 1)
        run = api_client.get(f"{API}/test-runs/{first['cases'][0]['run_id']}/report").json()["run"]
        assert run["noise_profile"] == "moderate_background_noise"
        assert same_line["condition"] == "noisy_line"
        assert (other["condition"], other["changes"]["previous_condition"]) == (
            "fast_speech",
            "noisy_line",
        )
        assert set(spoken_at) == {1.3}

    def test_a_text_bot_has_no_line_to_change(
        self,
        api_client: TestClient,
        project: Project,  # noqa: F811
    ) -> None:
        bot = _connect(api_client, project, "http://127.0.0.1:9")
        refused = api_client.post(
            f"{API}/bot-integrations/{bot}/tests",
            json={"languages": ["en-IN"], "condition": "noisy_line"},
        )
        assert refused.status_code == 422
        assert "only a voice bot" in refused.json()["error"]["message"]

    @pytest.mark.parametrize("tools", [BOTH], indirect=True)
    def test_is_spoken_with_in_hindi_when_the_files_are_there(
        self,
        api_client: TestClient,
        executor: _Executor,  # noqa: F811
        project: Project,  # noqa: F811
        tools: str,
    ) -> None:
        config = BotConfig(token=TOKEN, script=load_path(str(SCRIPT)), voice_service_url=tools)
        with serve(create_app(config)) as url:
            started = _start(api_client, _voice(api_client, project, url), "hi-IN")
            assert started.status_code == 202, started.text
            done = _finish(api_client, started.json()["id"])
        assert done["languages"] == ["hi-IN"]
        assert len(done["cases"]) == 4 and done["unjudged"] == 0, done["cases"]
        turns = api_client.get(f"{API}/test-runs/{done['cases'][0]['run_id']}/turns").text
        assert "राहुल शर्मा" in turns and "David" not in turns

    def test_that_books_the_wrong_time_is_caught(
        self,
        api_client: TestClient,
        executor: _Executor,  # noqa: F811
        project: Project,  # noqa: F811
        tools: str,
    ) -> None:
        script = Script(rules=(Rule("Your appointment is booked for tomorrow at 3 PM."),))
        with serve(
            create_app(BotConfig(token=TOKEN, script=script, voice_service_url=tools))
        ) as url:
            started = _start(api_client, _voice(api_client, project, url))
            done = _finish(api_client, started.json()["id"])
        assert done["failed"] == 4
        assert [f["title"] for f in done["findings"]] == ["Booked the wrong time"]

    def test_is_refused_plainly_when_it_cannot_be_tested(
        self,
        api_client: TestClient,
        executor: _Executor,  # noqa: F811
        project: Project,  # noqa: F811
        settings: Settings,
    ) -> None:
        bot = _connect(api_client, project, "ws://127.0.0.1:9", protocol="ws_voice")
        hindi = _connect(
            api_client,
            project,
            "ws://127.0.0.1:9",
            protocol="ws_voice",
            name="asks in Hindi",
            facts=[{"question": "फ़ीस कितनी है?", "answer": "500"}],
        )
        for refused in (_start(api_client, bot, "en-IN", "hi-IN"), _start(api_client, hindi)):
            assert refused.status_code == 422
            assert "only speak English" in refused.json()["error"]["message"]
        settings.local_voice_url = f"http://127.0.0.1:{unused_port()}"
        assert "not running" in _start(api_client, bot).json()["error"]["message"]
        settings.speech_provider = "fake"
        assert "not switched on" in _start(api_client, bot).json()["error"]["message"]


class TestTheAdapters:
    async def _speak(self, url: str) -> Any:
        provider = LocalSynthesisProvider(base_url=url, timeout_seconds=5)
        try:
            return await provider.synthesise(
                SpeechRequest(
                    text="Hello", language="en-IN", audio=AudioConfig(sample_rate_hz=8000)
                )
            )
        finally:
            await provider.close()

    async def _hear(self, url: str, audio: bytes, language: str = "en-IN") -> Any:
        provider = LocalTranscriptionProvider(base_url=url, timeout_seconds=5)
        try:
            return await provider.transcribe_batch(
                TranscriptionRequest(audio=audio, language=language, encoding=AudioEncoding.WAV)
            )
        finally:
            await provider.close()

    def test_words_survive_the_round_trip(self, tools: str) -> None:
        spoken = asyncio.run(self._speak(tools))
        assert spoken.sample_rate_hz == 8000
        heard = asyncio.run(self._hear(tools, spoken.audio))
        assert (heard.text, heard.confidence) == ("Hello", None)
        with pytest.raises(MalformedProviderResponseError, match="only en-IN"):
            asyncio.run(self._hear(tools, spoken.audio, "hi-IN"))

    def test_tools_that_are_not_running_are_our_failure(self, tools: str) -> None:
        audio = asyncio.run(self._speak(tools)).audio
        nowhere = f"http://127.0.0.1:{unused_port()}"
        with pytest.raises(SpeechProviderUnavailableError, match="not running"):
            asyncio.run(self._speak(nowhere))
        with pytest.raises(ProviderUnavailableError, match="not running"):
            asyncio.run(self._hear(nowhere, audio))

    def test_the_practice_bot_reads_a_time_as_whisper_writes_it(self) -> None:
        heard = "You are saying it is tomorrow at 8 p.m. Is that correct?"
        reply = load_path(str(SCRIPT)).respond(as_typed(heard))
        assert reply.text == "Yes, see you tomorrow."

    def test_a_long_number_is_said_digit_by_digit(self) -> None:
        assert as_said("On 9876501234 at 10 AM.") == "On 9 8 7 6 5 0 1 2 3 4 at 10 AM."

    @pytest.mark.parametrize(
        ("heard", "written"),
        [
            ("कल सुबह दस बजे का अपॉंटमेंट बुक हो गया है", "कल सुबह 10 बजे का अपॉइंटमेंट बुक हो गया है।"),
            ("कल शाम पाच बजे", "कल शाम 5 बजे।"),
            ("सुबह साढ़े नौ से शाम छह बजे तक", "सुबह 9:30 से शाम 6 बजे तक।"),
            ("पौने ग्यारह बजे", "10:45 बजे।"),
            ("डेढ़ बजे", "1:30 बजे।"),
            ("सुबह दस बजकर तीस मिनट पर", "सुबह 10:30 बजे पर।"),
            ("वह नौ आठ सात छ पांच शून्य एक दो तीन चार है", "वह 9876501234 है।"),
            ("फ़ीस एक हजार पांच सौ रूपये है", "फ़ीस 1500 रुपये है।"),
            ("साढ़े तीन सौ रुपए और दो दिन", "350 रुपये और 2 दिन।"),
            ("पाच लोगों के लिए", "पाँच लोगों के लिए।"),
            ("एक मिनट, नंबर बता दो", "एक मिनट, नंबर बता दो।"),
            ("आपका नाम क्या है", "आपका नाम क्या है?"),
            ("आप कह रहे हैं कल सुबह दस बजे सही है", "आप कह रहे हैं कल सुबह 10 बजे सही है?"),
            ("जी हां यह सही है", "जी हां यह सही है।"),
            ("", ""),
        ],
    )
    def test_spoken_hindi_is_read_as_if_typed(self, heard: str, written: str) -> None:
        assert as_written(heard) == written

    @pytest.mark.parametrize("pause", [" ", "\n"])
    def test_a_wrong_time_does_not_hide_in_the_question_after_it(self, pause: str) -> None:
        heard = f"कल सुबह नौ बजे का अपॉंटमेंट बुक हो गया है{pause}क्या मैं और कुछ मदद कर सकता हूं"
        assert names_another_time(as_written(heard), "सुबह 10 बजे")

    def test_a_pause_ends_a_sentence_between_words(self) -> None:
        tokens = [" जी", " हां", " क", "ल", " आइए"]
        assert broken_at(tokens, [0.1, 0.4, 1.4, 1.6, 1.9], [0.6]) == " जी हां\nकल आइए"
        assert broken_at(tokens, [0.1, 0.4, 0.7, 0.9, 1.2], []) == " जी हां कल आइए"

    def test_the_speech_server_refuses_what_it_cannot_use(self, tools: str) -> None:
        with httpx2.Client(base_url=tools, trust_env=False) as client:
            assert client.post("/speak", content=b"[]").status_code == 422
            racing = {"text": "Hi", "language": "en-IN", "speed": 9}
            assert client.post("/speak", json=racing).status_code == 422
            assert client.post("/speak", json={"text": "", "language": "en-IN"}).status_code == 422
            assert client.post("/listen", content=b"x").status_code == 422
            assert client.post("/other", content=b"x").status_code == 404

    def test_the_tools_must_be_on_this_machine(self) -> None:
        with pytest.raises(ValueError, match="LOCAL_VOICE_URL"):
            Settings(_env_file=None, local_voice_url="https://speech.example.com")
