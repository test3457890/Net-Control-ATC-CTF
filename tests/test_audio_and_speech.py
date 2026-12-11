"""Audio and speech tests.

The tone backend matters more than it looks. It is what lets the interlocks and
the identification timer be tested for real on a machine with no sound card, so
its durations have to be right.
"""

from __future__ import annotations

import array

import pytest

from netcontrol.radio import wavtools
from netcontrol.speech import phonetics, stt
from netcontrol.speech.tts import CachingSpeaker, ToneSpeaker, build_speaker

RATE = 16000


# ------------------------------------------------------------------ wavtools


def test_silence_has_the_length_asked_for():
    clip = wavtools.silence(1.5, RATE)
    assert clip.seconds == pytest.approx(1.5, abs=0.01)
    assert clip.peak() == 0


def test_a_tone_is_the_length_asked_for_and_not_silent():
    clip = wavtools.tone(0.5, RATE, 1000.0)
    assert clip.seconds == pytest.approx(0.5, abs=0.01)
    assert clip.peak() > 1000


def test_a_tone_ramps_rather_than_clicking():
    clip = wavtools.tone(0.2, RATE, 1000.0)
    assert abs(clip.samples[0]) < 100
    assert abs(clip.samples[-1]) < 1000


def test_joining_clips_adds_their_lengths():
    joined = wavtools.concat(
        [wavtools.silence(0.2, RATE), wavtools.tone(0.3, RATE), wavtools.silence(0.1, RATE)]
    )
    assert joined.seconds == pytest.approx(0.6, abs=0.02)


def test_joining_clips_of_different_rates_is_an_error():
    with pytest.raises(ValueError):
        wavtools.concat([wavtools.silence(0.1, 16000), wavtools.silence(0.1, 22050)])


def test_joining_nothing_is_an_error():
    with pytest.raises(ValueError):
        wavtools.concat([])


def test_gain_clips_rather_than_wrapping():
    loud = wavtools.tone(0.1, RATE, 1000.0, amplitude=0.9).gained(10.0)
    assert loud.peak() <= wavtools.FULL_SCALE


def test_normalizing_brings_the_peak_to_a_known_level():
    quiet = wavtools.tone(0.2, RATE, 1000.0, amplitude=0.02)
    assert quiet.normalized(0.9).peak() == pytest.approx(0.9 * wavtools.FULL_SCALE, rel=0.02)


def test_normalizing_silence_does_not_divide_by_zero():
    assert wavtools.silence(0.1, RATE).normalized().peak() == 0


def test_a_clip_round_trips_through_a_file(tmp_path):
    original = wavtools.tone(0.3, RATE, 800.0)
    path = original.write(tmp_path / "out.wav")
    back = wavtools.read_wav(path)
    assert back.sample_rate == RATE
    assert back.seconds == pytest.approx(original.seconds, abs=0.01)


def test_reading_resamples_when_asked(tmp_path):
    path = wavtools.tone(0.4, 22050, 800.0).write(tmp_path / "out.wav")
    back = wavtools.read_wav(path, resample_to=8000)
    assert back.sample_rate == 8000
    assert back.seconds == pytest.approx(0.4, abs=0.02)


def test_wav_bytes_carry_a_riff_header():
    assert wavtools.tone(0.1, RATE).to_wav_bytes()[:4] == b"RIFF"


def test_a_clip_has_to_be_sixteen_bit():
    with pytest.raises(ValueError):
        wavtools.Clip(array.array("i", [1, 2, 3]), RATE)


# --------------------------------------------------------------------- Morse


def test_morse_produces_audio():
    clip = wavtools.morse("KD7XYZ", RATE, wpm=20)
    assert clip.seconds > 0.5
    assert clip.peak() > 1000


def test_morse_speed_changes_the_length():
    slow = wavtools.morse("TEST", RATE, wpm=10)
    fast = wavtools.morse("TEST", RATE, wpm=30)
    assert slow.seconds > fast.seconds * 2


def test_morse_of_nothing_is_empty():
    assert len(wavtools.morse("", RATE).samples) == 0


def test_unknown_characters_are_skipped_rather_than_raising():
    assert wavtools.morse("A#B", RATE).seconds > 0


# ----------------------------------------------------------------- phonetics


def test_a_call_sign_is_always_spelled():
    spoken = phonetics.callsign_spoken("KD7XYZ")
    assert "Kilo" in spoken and "Seven" in spoken and "Zulu" in spoken


def test_nine_is_spoken_as_niner():
    assert "Niner" in phonetics.say_number(9)


def test_numbers_are_read_digit_by_digit():
    assert phonetics.say_number(146) == "One Four Six"


def test_a_mixed_group_is_spelled_out():
    spoken = phonetics.readable("Your reference is AB12CD, acknowledge")
    assert "I spell" in spoken
    assert "Alfa, Bravo" in spoken


def test_an_ordinary_sentence_is_left_alone():
    text = "All stations this is net control standing by"
    assert phonetics.readable(text) == text


def test_a_sentence_initial_capital_is_not_spelled():
    # This was a real bug: "Your. I spell. Yankee, Oscar..." on every sentence.
    assert "I spell" not in phonetics.readable("Your report is copied")


def test_the_inserted_stop_does_not_double_up_punctuation():
    spoken = phonetics.readable("Reference AB12CD, acknowledge")
    assert ".," not in spoken


def test_short_tokens_are_never_spelled():
    assert phonetics.needs_spelling("at") is False
    assert phonetics.needs_spelling("A1") is False


def test_a_flag_shaped_token_is_flagged_as_needing_spelling():
    assert phonetics.needs_spelling("kilo_hertz_group") is True


def test_estimating_length_scales_with_words():
    short = phonetics.estimate_seconds("one two three", 150)
    long = phonetics.estimate_seconds("one two three four five six", 150)
    assert long > short


# --------------------------------------------------------------------- speech


def test_the_tone_backend_is_always_available():
    from netcontrol.speech import tts

    assert "tone" in tts.available_backends()


def test_auto_picks_something_that_exists():
    speaker = build_speaker("auto", RATE, 150)
    assert speaker.name in {"tone", "espeak", "piper", "say", "pyttsx3"}


def test_an_unknown_backend_is_an_error():
    from netcontrol.errors import SpeechError

    with pytest.raises(SpeechError):
        build_speaker("mouth", RATE)


def test_the_tone_backend_produces_audio_of_plausible_length():
    speaker = ToneSpeaker(sample_rate=RATE, wpm=150)
    clip = speaker.synthesize("one two three four five six seven eight nine ten")
    # Ten words at 150 words per minute is four seconds.
    assert clip.seconds == pytest.approx(4.0, rel=0.2)


def test_speaking_rate_changes_the_length():
    slow = ToneSpeaker(sample_rate=RATE, wpm=80).synthesize("one two three four")
    fast = ToneSpeaker(sample_rate=RATE, wpm=200).synthesize("one two three four")
    assert slow.seconds > fast.seconds


def test_the_tone_backend_never_returns_nothing():
    assert ToneSpeaker(sample_rate=RATE).synthesize("").seconds > 0


def test_word_hashing_is_stable_across_calls():
    from netcontrol.speech.tts import hash_word

    assert hash_word("net") == hash_word("net")


# ---------------------------------------------------------------- the cache


def test_the_cache_stops_a_second_synthesis(tmp_path):
    speaker = CachingSpeaker(ToneSpeaker(sample_rate=RATE), cache_dir=tmp_path)
    speaker.synthesize("all stations")
    speaker.synthesize("all stations")
    assert speaker.misses == 1
    assert speaker.hits == 1


def test_different_text_is_a_different_cache_entry(tmp_path):
    speaker = CachingSpeaker(ToneSpeaker(sample_rate=RATE), cache_dir=tmp_path)
    speaker.synthesize("one")
    speaker.synthesize("two")
    assert speaker.misses == 2


def test_a_corrupt_cache_file_is_survived(tmp_path):
    speaker = CachingSpeaker(ToneSpeaker(sample_rate=RATE), cache_dir=tmp_path)
    speaker.synthesize("all stations")
    (tmp_path / f"{speaker.key('all stations')}.wav").write_bytes(b"not a wav file")
    assert speaker.synthesize("all stations").seconds > 0


def test_without_a_cache_directory_everything_is_a_miss():
    speaker = CachingSpeaker(ToneSpeaker(sample_rate=RATE), cache_dir=None)
    speaker.synthesize("x")
    speaker.synthesize("x")
    assert speaker.misses == 2


# ------------------------------------------------------------ silence gating


def test_silence_is_recognised_as_silence():
    assert stt.is_silent(wavtools.silence(0.5, RATE))


def test_a_tone_is_not_silence():
    assert not stt.is_silent(wavtools.tone(0.5, RATE, amplitude=0.5))


def test_a_recording_splits_into_its_transmissions():
    clip = wavtools.concat(
        [
            wavtools.silence(0.8, RATE),
            wavtools.tone(1.0, RATE, amplitude=0.5),
            wavtools.silence(1.0, RATE),
            wavtools.tone(1.0, RATE, amplitude=0.5),
            wavtools.silence(0.8, RATE),
        ]
    )
    assert len(stt.split_transmissions(clip)) == 2


def test_a_short_gap_does_not_split_one_transmission():
    clip = wavtools.concat(
        [
            wavtools.tone(0.8, RATE, amplitude=0.5),
            wavtools.silence(0.1, RATE),
            wavtools.tone(0.8, RATE, amplitude=0.5),
        ]
    )
    assert len(stt.split_transmissions(clip)) == 1


def test_a_brief_noise_burst_is_not_a_transmission():
    clip = wavtools.concat(
        [
            wavtools.silence(0.5, RATE),
            wavtools.tone(0.1, RATE, amplitude=0.5),
            wavtools.silence(1.0, RATE),
        ]
    )
    assert stt.split_transmissions(clip, min_speech_s=0.4) == []


def test_a_silent_recording_yields_nothing():
    assert stt.split_transmissions(wavtools.silence(3.0, RATE)) == []


def test_the_null_recognizer_returns_what_was_queued():
    recognizer = stt.NullRecognizer()
    recognizer.queued.append("net control this is team one")
    assert recognizer.transcribe(wavtools.silence(0.1, RATE)).startswith("net control")
    assert recognizer.transcribe(wavtools.silence(0.1, RATE)) == ""


def test_an_unknown_recognizer_is_an_error():
    with pytest.raises(ValueError):
        stt.build_recognizer("ears")
