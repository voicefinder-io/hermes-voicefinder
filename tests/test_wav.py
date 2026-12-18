import pytest

from conftest import build_wav, chunk
from voicefinder.voicefinder_tts.wav import WavFormatError, WavPcmParser, pcm_from_wav

PCM = bytes(range(256)) * 8
C2PA = chunk(b"C2PA", b"\x01" * 301)


def test_skips_c2pa_chunk_after_samples():
    pcm, fmt = pcm_from_wav(build_wav(PCM, extra_after=C2PA))
    assert pcm == PCM
    assert (fmt.sample_rate, fmt.channels) == (24000, 1)


def test_skips_chunks_before_fmt_and_data():
    wav = build_wav(PCM, extra_before=chunk(b"LIST", b"x" * 7), extra_after=C2PA)
    assert pcm_from_wav(wav)[0] == PCM


@pytest.mark.parametrize("size", [1, 3, 7, 64])
def test_byte_by_byte_feeding_keeps_whole_samples(size):
    wav = build_wav(PCM, extra_after=C2PA)
    parser = WavPcmParser()
    out = bytearray()
    for i in range(0, len(wav), size):
        piece = parser.feed(wav[i:i + size])
        assert len(piece) % 2 == 0
        out.extend(piece)
    parser.finish()
    assert bytes(out) == PCM


def test_unknown_data_size_reads_to_end():
    assert pcm_from_wav(build_wav(PCM, data_size=0xFFFFFFFF))[0] == PCM


def test_truncated_body_is_an_error():
    wav = build_wav(PCM)
    with pytest.raises(WavFormatError, match="before the end of its audio"):
        pcm_from_wav(wav[:-100])


def test_rejects_non_wav_and_non_16_bit():
    with pytest.raises(WavFormatError):
        pcm_from_wav(b"ID3" + b"\x00" * 64)
    wav = bytearray(build_wav(PCM))
    wav[34:36] = (24).to_bytes(2, "little")  # bits per sample
    with pytest.raises(WavFormatError, match="16-bit"):
        pcm_from_wav(bytes(wav))
