import queue
import threading
from collections import deque

import numpy as np
import sounddevice as sd
import torch
from faster_whisper import WhisperModel
from silero_vad import load_silero_vad, VADIterator

from stt.base import TranscriptEvent, TranscriptCallback

SAMPLE_RATE = 16000
BLOCK = 512                                    # size Silero expects (32 ms)
PARTIAL_EVERY = SAMPLE_RATE                    # re-transcribe every 1s of speech
MAX_SAMPLES = SAMPLE_RATE * 6
PRE_ROLL = 10                                  # blocks kept before speech starts


class WhisperListener:
    def __init__(self, on_transcript: TranscriptCallback, model_size: str = "base.en",
                 device: str = "cpu", compute_type: str = "int8",
                 input_device: int | None = None):
        self.on_transcript = on_transcript
        self.input_device = input_device
        self._stop_event = threading.Event()
        self._audio_queue: queue.Queue[np.ndarray] = queue.Queue()
        self._thread: threading.Thread | None = None

        print(f"Loading Whisper ({model_size} on {device})...")
        self.model = WhisperModel(model_size, device=device, compute_type=compute_type)
        self.vad = VADIterator(load_silero_vad(onnx=True), sampling_rate=SAMPLE_RATE,
                               min_silence_duration_ms=500)

    def _audio_callback(self, indata, frames, time_info, status):
        if status:
            print(f"[Audio status] {status}")
        self._audio_queue.put(indata[:, 0].copy())

    def _transcribe(self, blocks, is_final):
        try:
            segments, _ = self.model.transcribe(
                np.concatenate(blocks), language="en", beam_size=1,
                condition_on_previous_text=False)
            text = " ".join(
                s.text.strip() for s in segments
                if not (s.no_speech_prob > 0.6 and s.avg_logprob < -1.0)).strip()
            if text:
                self.on_transcript(TranscriptEvent(
                    text=text, is_final=is_final, source="whisper"))
        except Exception as e:
            print(f"[Whisper] {e}")

    def _run_loop(self):
        pre_roll = deque(maxlen=PRE_ROLL)
        speech, talking, new_samples = [], False, 0
        self.vad.reset_states()

        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                            blocksize=BLOCK, device=self.input_device,
                            callback=self._audio_callback):
            print("[Whisper] Listening...")
            while not self._stop_event.is_set():
                try:
                    chunk = self._audio_queue.get(timeout=0.5)
                except queue.Empty:
                    continue

                event = self.vad(torch.from_numpy(chunk)) or {}
                if not talking:
                    pre_roll.append(chunk)
                    if "start" in event:
                        talking, speech, new_samples = True, list(pre_roll), 0
                    continue

                speech.append(chunk)
                new_samples += len(chunk)

                if "end" in event:
                    self._transcribe(speech, True)
                    talking, speech = False, []
                    pre_roll.clear()
                elif len(speech) * BLOCK >= MAX_SAMPLES:
                    self._transcribe(speech, True)
                    speech = speech[-SAMPLE_RATE // BLOCK:]  # keep 1s overlap
                    new_samples = 0
                elif new_samples >= PARTIAL_EVERY and self._audio_queue.qsize() < 10:
                    # Interim text; skipped when the CPU is falling behind.
                    self._transcribe(speech, False)
                    new_samples = 0

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._audio_queue = queue.Queue()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=10)
