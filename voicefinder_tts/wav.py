"""Raw PCM from a Voicefinder WAV response, read as it arrives.

The API returns a complete RIFF/WAVE file. Besides ``fmt `` and ``data`` it carries a ``C2PA``
chunk with the audio's Content Credentials, usually after the samples, so stripping a fixed
44-byte header would play that manifest as noise. The parser walks the chunks and returns only
the bytes inside ``data``, always in whole 16-bit samples.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

_RIFF_HEADER = 12
_CHUNK_HEADER = 8
_WAVE_FORMAT_PCM = 1
_WAVE_FORMAT_EXTENSIBLE = 0xFFFE
# WAVE_FORMAT_EXTENSIBLE names the codec in its SubFormat GUID; this one is integer PCM.
_KSDATAFORMAT_SUBTYPE_PCM = bytes.fromhex("0100000000001000800000aa00389b71")
# A ``data`` size of 0 or 0xFFFFFFFF means "unknown": read until the end of the body.
_UNKNOWN_SIZES = (0, 0xFFFFFFFF)


class WavFormatError(ValueError):
    """The response is not a 16-bit PCM WAV file, or it ended early."""


@dataclass(frozen=True)
class WavFormat:
    sample_rate: int
    channels: int


class WavPcmParser:
    """Feed it the HTTP body chunk by chunk; it returns the PCM each chunk completes."""

    def __init__(self) -> None:
        self._buf = bytearray()
        self._header_done = False
        self._data_left: int | None = None
        self._data_size_known = False
        self._skip_left = 0
        self._done = False
        self._carry = b""
        self.format: WavFormat | None = None

    def feed(self, chunk: bytes) -> bytes:
        if self._done:
            return b""
        self._buf.extend(chunk)
        out = bytearray()
        while True:
            if not self._header_done:
                if len(self._buf) < _RIFF_HEADER:
                    break
                if self._buf[0:4] != b"RIFF" or self._buf[8:12] != b"WAVE":
                    raise WavFormatError("the response is not a RIFF/WAVE file")
                del self._buf[:_RIFF_HEADER]
                self._header_done = True
                continue
            if self._data_left is not None:
                take = min(self._data_left, len(self._buf))
                out.extend(self._buf[:take])
                del self._buf[:take]
                self._data_left -= take
                if self._data_left == 0:
                    # Whatever follows the samples (the C2PA manifest…) is metadata.
                    self._done = True
                    self._buf.clear()
                break
            if self._skip_left:
                take = min(self._skip_left, len(self._buf))
                del self._buf[:take]
                self._skip_left -= take
                if self._skip_left:
                    break
                continue
            if len(self._buf) < _CHUNK_HEADER:
                break
            chunk_id = bytes(self._buf[0:4])
            (size,) = struct.unpack("<I", self._buf[4:8])
            padded = size + (size & 1)
            if chunk_id == b"fmt ":
                if size < 16:
                    raise WavFormatError("the WAV fmt chunk is too short")
                if len(self._buf) < _CHUNK_HEADER + padded:
                    break
                tag, channels, rate, _, _, bits = struct.unpack("<HHIIHH", self._buf[8:24])
                if tag == _WAVE_FORMAT_EXTENSIBLE:
                    if size < 40 or bytes(self._buf[32:48]) != _KSDATAFORMAT_SUBTYPE_PCM:
                        raise WavFormatError("the WAV audio is not PCM")
                elif tag != _WAVE_FORMAT_PCM:
                    raise WavFormatError("the WAV audio is not PCM")
                if bits != 16:
                    raise WavFormatError("the WAV audio is not 16-bit")
                self.format = WavFormat(sample_rate=rate, channels=channels)
                del self._buf[: _CHUNK_HEADER + padded]
                continue
            if chunk_id == b"data":
                if self.format is None:
                    raise WavFormatError("the WAV data chunk comes before the fmt chunk")
                del self._buf[:_CHUNK_HEADER]
                self._data_size_known = size not in _UNKNOWN_SIZES
                self._data_left = size if self._data_size_known else 1 << 62
                continue
            del self._buf[:_CHUNK_HEADER]
            self._skip_left = padded
        return self._whole_samples(bytes(out))

    def _whole_samples(self, pcm: bytes) -> bytes:
        pcm = self._carry + pcm
        cut = len(pcm) - (len(pcm) % 2)
        self._carry = pcm[cut:]
        return pcm[:cut]

    def finish(self) -> None:
        """Check, once the body has ended, that all the announced audio arrived."""
        if self._done:
            return
        if self._data_left is None:
            raise WavFormatError("the WAV body ended before its audio")
        if self._data_size_known and self._data_left > 0:
            raise WavFormatError(f"the WAV body ended {self._data_left} bytes before the end of its audio")


def pcm_from_wav(wav: bytes) -> tuple[bytes, WavFormat]:
    """The PCM samples and format of a complete WAV file."""
    parser = WavPcmParser()
    pcm = parser.feed(wav)
    parser.finish()
    assert parser.format is not None
    return pcm, parser.format
