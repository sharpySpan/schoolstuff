import argparse
import logging
import os
import random
import threading
import time
from dataclasses import dataclass
from typing import Dict, Optional, Sequence

import numpy as np

LOGGER = logging.getLogger("mapper")
BUTTON_ORDER     = ["A", "B", "X", "Y", "UP", "DOWN", "LEFT", "RIGHT", "START"]
KEYBOARD_BUTTONS = ["x", "z", "a", "s", "i", "k", "j", "l", "enter"]
FREQUENT_KEYS = ["i", "x"]
RARE_KEYS     = ["enter", "a", "s", "k", "z"]
NORMAL_KEYS   = ["i", "x", "j", "l"]
CMD_FILE   = r"C:\Users\yoran\PycharmProjects\SCRIPTING\LiveCodingPokemonVIsual\cmd.txt"
READY_FILE = r"C:\Users\yoran\PycharmProjects\SCRIPTING\LiveCodingPokemonVIsual\ready.txt"


@dataclass
class Config:
    min_freq:         float = 10.0
    max_freq:         float = 15000.0
    noise_floor:      float = 0.01
    hold_seconds:     float = 0.12
    rotation_seconds: float = 1.0
    min_confidence:   float = 1.0

def dominant_frequency(samples, sample_rate, min_freq, max_freq) -> Optional[float]:
    if samples.size == 0:
        return None
    mono     = samples if samples.ndim == 1 else np.mean(samples, axis=1)
    window   = np.hanning(len(mono))
    spectrum = np.abs(np.fft.rfft(mono * window))
    freqs    = np.fft.rfftfreq(len(mono), d=1.0 / sample_rate)
    valid    = np.where((freqs >= min_freq) & (freqs <= max_freq))[0]
    if len(valid) == 0:
        return None
    return float(freqs[valid[np.argmax(spectrum[valid])]])


def peak_energy(samples, sample_rate, min_freq, max_freq) -> float:
    if samples.size == 0:
        return 0.0
    mono     = samples if samples.ndim == 1 else np.mean(samples, axis=1)
    window   = np.hanning(len(mono))
    spectrum = np.abs(np.fft.rfft(mono * window))
    freqs    = np.fft.rfftfreq(len(mono), d=1.0 / sample_rate)
    valid    = np.where((freqs >= min_freq) & (freqs <= max_freq))[0]
    if len(valid) == 0:
        return 0.0
    vs = spectrum[valid]
    return float(np.max(vs) / (np.mean(vs) + 1e-9))


def get_key_weight(key_name: str) -> float:
    if key_name in FREQUENT_KEYS:
        return 0.7
    elif key_name in RARE_KEYS:
        return 1.5
    return 1.0

class Mapper:
    def __init__(self, freqs: Sequence[float], rotation_secs: float):
        self.freqs          = list(freqs)
        self.rotation_secs  = rotation_secs
        self._current_order = list(BUTTON_ORDER)
        random.shuffle(self._current_order)

    def reshuffle(self):
        random.shuffle(self._current_order)
        LOGGER.info("Reshuffled! New mapping: %s",
                    ", ".join(f"{f:.0f}Hz->{b}" for f, b in zip(self.freqs, self._current_order)))

    def get_button(self, freq: float) -> str:
        idx = min(range(len(self.freqs)), key=lambda i: abs(self.freqs[i] - freq))
        return self._current_order[idx % len(self._current_order)]

class Keyboard:
    def __init__(self, key_map: Dict[str, str], dry_run: bool = False,
                 cmd_file: str = CMD_FILE, ready_file: str = READY_FILE):
        self.dry_run    = dry_run
        self.cmd_file   = cmd_file
        self.ready_file = ready_file
        self.key_map    = key_map
        self.pressed: set = set()
        self._lock      = threading.Lock()

        if not dry_run:
            self._clear_cmd_file()
            self._wait_for_lua()

    def _clear_cmd_file(self):
        try:
            with open(self.cmd_file, "w"):
                pass
        except Exception as e:
            LOGGER.warning("Could not clear cmd file: %s", e)

    def _wait_for_lua(self, timeout: float = 30.0):
        LOGGER.info("Waiting for server.lua to be loaded in DeSmuME…")
        LOGGER.info("(Tools → Lua Scripting → New Lua Script Window → server.lua)")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if os.path.exists(self.ready_file):
                LOGGER.info("Lua server ready ✓")
                return
            time.sleep(0.5)
        LOGGER.warning("Timed out waiting for Lua — proceeding anyway.")

    def _append_cmd(self, line: str):
        try:
            with open(self.cmd_file, "a") as f:
                f.write(line + "\n")
        except Exception as e:
            LOGGER.warning("Could not write cmd file: %s", e)

    def press(self, btn: str) -> None:
        if btn in self.pressed:
            return
        self.pressed.add(btn)
        if self.dry_run:
            LOGGER.info("DRY-RUN  PRESS  %s", btn)
            return
        LOGGER.info("▶  PRESS   %s", btn)
        with self._lock:
            self._append_cmd(f"PRESS {btn}")

    def release(self, btn: str) -> None:
        if btn not in self.pressed:
            return
        self.pressed.discard(btn)
        if self.dry_run:
            LOGGER.info("DRY-RUN  RELEASE  %s", btn)
            return
        LOGGER.info("◀  RELEASE %s", btn)
        with self._lock:
            self._append_cmd(f"RELEASE {btn}")

    def press_button(self, btn: str, hold_ms: float = 120) -> None:
        self.press(btn)
        time.sleep(hold_ms / 1000.0)
        self.release(btn)

    def close(self) -> None:
        for btn in list(self.pressed):
            self.release(btn)
        time.sleep(0.1)
        self._clear_cmd_file()
        LOGGER.info("Keyboard closed.")


# ============================================================================
# PROCESSOR
# ============================================================================

class Processor:
    def __init__(self, mapper: Mapper, keyboard: Keyboard, config: Config,
                 key_map: Dict[str, str] = None):
        self.mapper         = mapper
        self.keyboard       = keyboard
        self.config         = config
        self.button_to_key  = key_map or {}
        self.pressed_button = None
        self.pressed_time   = 0
        self.lock           = threading.Lock()

    def process(self, audio_chunk, sample_rate):
        level = np.max(np.abs(audio_chunk)) if audio_chunk.size > 0 else 0
        if level < self.config.noise_floor:
            self.release_timeout(force=True)
            return
        energy = peak_energy(audio_chunk, sample_rate, self.config.min_freq, self.config.max_freq)
        if energy < self.config.min_confidence:
            self.release_timeout(force=True)
            return
        freq = dominant_frequency(audio_chunk, sample_rate, self.config.min_freq, self.config.max_freq)
        if freq is None:
            self.release_timeout(force=True)
            return
        btn        = self.mapper.get_button(freq)
        actual_key = self.button_to_key.get(btn, btn)
        key_weight = get_key_weight(actual_key)
        adj_conf   = self.config.min_confidence * key_weight
        LOGGER.debug("Level:%.6f  Energy:%.2f  Freq:%.0f  Btn:%s  Conf:%.2f  %s",
                     level, energy, freq, btn, adj_conf,
                     "PASS" if energy >= adj_conf else "FAIL")
        if energy >= adj_conf:
            self._press_button(btn)
        else:
            self.release_timeout(force=True)

    def _press_button(self, btn: str):
        with self.lock:
            if self.pressed_button == btn:
                self.pressed_time = time.time()
                return
            if self.pressed_button:
                self.keyboard.release(self.pressed_button)
            self.pressed_button = btn
            self.pressed_time   = time.time()
            self.keyboard.press(btn)
            self.mapper.reshuffle()

    def release_timeout(self, force: bool = False):
        with self.lock:
            if not self.pressed_button:
                return
            if force or (time.time() - self.pressed_time) >= self.config.hold_seconds:
                self.keyboard.release(self.pressed_button)
                self.pressed_button = None

    def tick(self):
        self.release_timeout(force=False)


# ============================================================================
# SYSTEM AUDIO CAPTURE
# ============================================================================

def find_loopback_device():
    import sounddevice as sd
    for idx, dev in enumerate(sd.query_devices()):
        name = dev.get('name', '').lower()
        if any(k in name for k in ['stereo mix', 'loopback', 'what u hear', 'wave out mix', 'system audio']):
            if dev.get('max_input_channels', 0) > 0:
                LOGGER.info("Loopback device: %s (index %d)", dev['name'], idx)
                return idx
    LOGGER.warning("No loopback device found. Available inputs:")
    for idx, dev in enumerate(sd.query_devices()):
        if dev.get('max_input_channels', 0) > 0:
            LOGGER.warning("  [%d] %s", idx, dev['nam   e'])
    return None


class SystemAudioCapture:
    def __init__(self, device_idx=None, sample_rate=44100, blocksize=4096):
        import sounddevice as sd
        import queue
        self.sample_rate = sample_rate
        self.blocksize   = blocksize
        self.device_idx  = device_idx if device_idx is not None else find_loopback_device()
        self.audio_queue = queue.Queue(maxsize=10)
        if self.device_idx is None:
            raise RuntimeError("No loopback device. Enable 'Stereo Mix' in Windows sound settings.")
        self.stream     = None
        self.is_running = False

    def _audio_callback(self, indata, frames, time_info, status):
        try:
            self.audio_queue.put_nowait(indata.copy().astype(np.float32))
        except Exception:
            pass

    def start(self):
        import sounddevice as sd
        if self.is_running:
            return
        self.is_running = True
        self.stream = sd.InputStream(device=self.device_idx, samplerate=self.sample_rate,
                                     channels=2, blocksize=self.blocksize,
                                     callback=self._audio_callback, latency='low')
        self.stream.start()
        LOGGER.info("System audio capture started (device %d)", self.device_idx)

    def read_chunk(self):
        if not self.is_running:
            return None, 0
        try:
            chunk = self.audio_queue.get_nowait()
            return chunk, len(chunk)
        except Exception:
            return None, 0

    def stop(self):
        if self.stream:
            self.stream.stop()
            self.stream.close()
            self.is_running = False


# ============================================================================
# MAIN
# ============================================================================

def main():
    parser = argparse.ArgumentParser(description="Audio-reactive NDS mapper (system audio + Lua bridge)")
    parser.add_argument("--keys",             default=",".join(KEYBOARD_BUTTONS))
    parser.add_argument("--bins",             default="220,330,440,550,660,880")
    parser.add_argument("--rotation-seconds", type=float, default=8.0)
    parser.add_argument("--hold-seconds",     type=float, default=0.12)
    parser.add_argument("--min-freq",         type=float, default=120)
    parser.add_argument("--max-freq",         type=float, default=1500)
    parser.add_argument("--min-confidence",   type=float, default=0.01)
    parser.add_argument("--noise-floor",      type=float, default=0.0001)
    parser.add_argument("--cmd-file",         default=CMD_FILE)
    parser.add_argument("--ready-file",       default=READY_FILE)
    parser.add_argument("--loopback-device",  type=int)
    parser.add_argument("--dry-run",          action="store_true")
    parser.add_argument("--debug",            action="store_true")
    args = parser.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO, format="%(message)s")

    sr           = 44100
    system_audio = SystemAudioCapture(device_idx=args.loopback_device, sample_rate=sr, blocksize=4096)

    bins    = [float(x.strip()) for x in args.bins.split(",")]
    keys    = [x.strip()        for x in args.keys.split(",")]
    key_map = dict(zip(BUTTON_ORDER, keys))

    config = Config(
        min_freq         = args.min_freq,
        max_freq         = args.max_freq,
        noise_floor      = args.noise_floor,
        hold_seconds     = args.hold_seconds,
        rotation_seconds = args.rotation_seconds,
        min_confidence   = args.min_confidence,
    )

    mapper    = Mapper(bins, config.rotation_seconds)
    keyboard  = Keyboard(key_map, dry_run=args.dry_run,
                         cmd_file=args.cmd_file, ready_file=args.ready_file)
    processor = Processor(mapper, keyboard, config, key_map=key_map)

    LOGGER.info("Bins : %s", ", ".join(f"{b:.0f}" for b in bins))
    LOGGER.info("Keys : %s", ", ".join(keys))
    LOGGER.info("Min Confidence: %.4f  Noise Floor: %.6f", config.min_confidence, config.noise_floor)

    try:
        system_audio.start()
        LOGGER.info("Listening… (Ctrl+C to stop)")
        chunk_count = 0
        max_level   = 0.0
        while True:
            chunk, frames_read = system_audio.read_chunk()
            if chunk is not None and frames_read > 0:
                level     = np.max(np.abs(chunk))
                max_level = max(max_level, level)
                processor.process(chunk, sr)
                chunk_count += 1
                if chunk_count % 50 == 0:
                    energy = peak_energy(chunk, sr, config.min_freq, config.max_freq)
                    freq   = dominant_frequency(chunk, sr, config.min_freq, config.max_freq)
                    LOGGER.info("CHUNK #%d | Level:%.6f | Energy:%.4f | Freq:%s | Max:%.6f",
                                chunk_count, level, energy,
                                f"{freq:.0f}" if freq else "None", max_level)
            processor.tick()
            time.sleep(0.002)
    except KeyboardInterrupt:
        LOGGER.info("Stopped")
    except Exception as e:
        LOGGER.error("Error: %s", e)
        import traceback; traceback.print_exc()
    finally:
        keyboard.close()
        system_audio.stop()


if __name__ == "__main__":
    main()