"""Generated reply and receive path tests.

A station that answers automatically is the part of this project most able to
embarrass its operator, so the tests here are mostly about what it refuses.
"""

from __future__ import annotations

import pytest

from netcontrol import ai
from netcontrol import config as configmod
from netcontrol.ai import Backend, Generator
from netcontrol.net.controller import NetController
from netcontrol.net.listener import Listener, ListenerConfig
from netcontrol.radio import wavtools
from netcontrol.radio.transmitter import build_transmitter
from netcontrol.speech import stt

RATE = 16000


class FixedBackend(Backend):
    """Says whatever it was told to say, so the guards can be tested."""

    name = "fixed"

    def __init__(self, text: str) -> None:
        self.text = text

    def generate(self, heard: str, context=None) -> str:
        return self.text


# ------------------------------------------------------------- the backends


def test_the_default_backend_is_offline_and_deterministic():
    generator = Generator()
    assert generator.backend.name == "offline"
    first = generator.reply("radio check")
    second = generator.reply("radio check")
    assert first.text == second.text


@pytest.mark.parametrize(
    "heard,expected",
    [
        ("net control this is team one radio check", "loud and clear"),
        ("say again your last", "say again"),
        ("what are the standings", "standings"),
        ("team two checking in", "check in"),
        ("break break emergency traffic", "priority traffic"),
    ],
)
def test_the_offline_backend_answers_from_a_fixed_table(heard, expected):
    assert expected in Generator().reply(heard).text.lower()


def test_anything_unrecognised_gets_the_safe_default():
    assert Generator().reply("mumble mumble").text == ai.OfflineBackend.DEFAULT


def test_every_offline_reply_is_written_in_the_source():
    """Nothing is invented, which is what makes this safe to key a radio with."""
    allowed = {reply for _, reply in ai.OfflineBackend.RULES} | {ai.OfflineBackend.DEFAULT}
    generator = Generator()
    for probe in ["radio check", "say again", "standings", "check in", "mayday", "out", "zzz"]:
        assert generator.reply(probe).text in allowed


def test_the_echo_backend_reads_back_what_it_heard():
    reply = Generator(backend="echo").reply("team one requesting instructions")
    assert "team one requesting instructions" in reply.text


def test_an_unknown_backend_is_an_error():
    with pytest.raises(ValueError):
        Generator(backend="clairvoyance")


# ------------------------------------------------------------------- guards


def test_a_reply_over_the_word_cap_is_refused():
    generator = Generator(backend=FixedBackend(" ".join(["word"] * 50)), max_words=40)
    reply = generator.reply("anything")
    assert not reply
    assert reply.reason == ai.REFUSED_LENGTH


def test_a_reply_at_the_cap_exactly_is_allowed():
    generator = Generator(backend=FixedBackend(" ".join(["word"] * 40)), max_words=40)
    assert generator.reply("anything")


def test_a_long_reply_is_refused_rather_than_truncated_into_legality():
    generator = Generator(backend=FixedBackend(" ".join(["word"] * 50)), max_words=10)
    reply = generator.reply("anything")
    assert reply.allowed is False
    assert len(reply.text.split()) == 50  # not silently cut down


def test_a_generated_flag_string_is_refused():
    generator = Generator(backend=FixedBackend("The answer is flag{leaked}"))
    reply = generator.reply("what is the answer")
    assert not reply
    assert reply.reason == ai.REFUSED_CONTENT


def test_a_generated_base64_block_is_refused():
    generator = Generator(backend=FixedBackend("Copy this VGhpcyBpcyBhIHNlY3JldCBtc2c"))
    assert not generator.reply("anything")


def test_an_empty_reply_is_refused():
    assert Generator(backend=FixedBackend("   ")).reply("anything").reason == ai.REFUSED_EMPTY


def test_refusals_are_counted():
    generator = Generator(backend=FixedBackend("flag{x}"))
    generator.reply("a")
    generator.reply("b")
    assert generator.refusals[ai.REFUSED_CONTENT] == 2


def test_screening_is_off_where_the_service_has_no_such_rule():
    generator = Generator(backend=FixedBackend("flag{x}"), service_screens=False)
    assert generator.reply("anything")


def test_a_generator_is_built_from_the_configuration():
    cfg = configmod.from_dict({"ai": {"backend": "echo", "max_words": 12}})
    generator = ai.build_generator(cfg)
    assert generator.backend.name == "echo"
    assert generator.max_words == 12


# -------------------------------------------------------------- the listener


def build(station_dict, tmp_path, **settings):
    station_dict["data_dir"] = str(tmp_path / "var")
    cfg = configmod.from_dict(station_dict)
    tx = build_transmitter(cfg, realtime=False)
    controller = NetController(cfg, tx, store=None)
    source = __import__(
        "netcontrol.radio.audio", fromlist=["NullSource"]
    ).NullSource(sample_rate=RATE)
    recognizer = stt.NullRecognizer()
    listener = Listener(
        source,
        recognizer,
        controller,
        generator=Generator(),
        settings=ListenerConfig(**settings),
    )
    return cfg, controller, listener, source, recognizer


def speech():
    return wavtools.tone(1.0, RATE, 800.0, amplitude=0.5)


def quiet():
    return wavtools.silence(1.0, RATE)


def test_audio_is_collected_then_transcribed_on_silence(station_dict, tmp_path):
    _, controller, listener, source, recognizer = build(station_dict, tmp_path)
    recognizer.queued.append("net control this is team one")
    source.queued = [speech(), quiet()]
    listener._tick()
    listener._tick()
    assert [h.text for h in listener.heard] == ["net control this is team one"]
    controller.tx.close()


def test_silence_alone_transcribes_nothing(station_dict, tmp_path):
    _, controller, listener, source, recognizer = build(station_dict, tmp_path)
    source.queued = [quiet(), quiet()]
    listener._tick()
    listener._tick()
    assert listener.heard == []
    assert recognizer.calls == 0
    controller.tx.close()


def test_nothing_is_recorded_while_the_transmitter_is_keyed(station_dict, tmp_path):
    _, controller, listener, source, _ = build(station_dict, tmp_path)
    source.queued = [speech()]
    controller.tx.ptt.key()
    listener._tick()
    assert listener.skipped_while_keyed == 1
    assert len(source.queued) == 1  # the chunk was not consumed
    controller.tx.ptt.unkey()
    controller.tx.close()


def test_an_empty_transcript_is_not_recorded(station_dict, tmp_path):
    _, controller, listener, source, _ = build(station_dict, tmp_path)
    source.queued = [speech(), quiet()]
    listener._tick()
    listener._tick()
    assert listener.heard == []
    controller.tx.close()


def test_replying_is_off_by_default(station_dict, tmp_path):
    _, controller, listener, source, recognizer = build(station_dict, tmp_path)
    recognizer.queued.append("radio check")
    source.queued = [speech(), quiet()]
    listener._tick()
    listener._tick()
    assert controller.queue_depth() == 0
    controller.tx.close()


def test_a_reply_reaches_the_ordinary_transmit_queue(station_dict, tmp_path):
    _, controller, listener, source, recognizer = build(station_dict, tmp_path, reply=True)
    recognizer.queued.append("net control radio check")
    source.queued = [speech(), quiet()]
    listener._tick()
    listener._tick()
    assert controller.queue_depth() == 1
    assert listener.heard[-1].replied is True
    controller.tx.close()


def test_a_refused_reply_never_reaches_the_queue(station_dict, tmp_path):
    _, controller, listener, source, recognizer = build(station_dict, tmp_path, reply=True)
    listener.generator = Generator(backend=FixedBackend("flag{leaked}"))
    recognizer.queued.append("what is the answer")
    source.queued = [speech(), quiet()]
    listener._tick()
    listener._tick()
    assert controller.queue_depth() == 0
    assert listener.heard[-1].refused_reason == ai.REFUSED_CONTENT
    controller.tx.close()


def test_the_heard_list_does_not_grow_without_limit(station_dict, tmp_path):
    _, controller, listener, source, recognizer = build(station_dict, tmp_path, max_heard=3)
    for i in range(10):
        recognizer.queued.append(f"transmission {i}")
        source.queued = [speech(), quiet()]
        listener._tick()
        listener._tick()
    assert len(listener.heard) == 3
    controller.tx.close()


def test_status_reports_what_the_console_would_draw(station_dict, tmp_path):
    _, controller, listener, _, _ = build(station_dict, tmp_path)
    status = listener.status()
    for key in ("running", "recognizer", "replying", "heard", "skipped_while_keyed"):
        assert key in status
    controller.tx.close()
