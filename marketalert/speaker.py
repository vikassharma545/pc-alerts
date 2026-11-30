"""Voice output: renders announcements to WAV once, then plays them on the
chosen speaker regardless of which device Windows treats as default.

Rendering uses the System.Speech synthesiser via PowerShell (reliable and
already present on Windows); playback goes through sounddevice so a specific
output device can be targeted, with graceful fallbacks when it is unavailable.
"""
import hashlib
import os
import re
import subprocess
import wave

CHIME = [(880, 120), (1175, 160)]   # short rising two-note attention chime


def _norm(name):
    return "".join((name or "").lower().split())


def pick_output_device(devices, target):
    """Index of the output device matching `target`, or None.

    Matches on substring either way because the MME host API truncates device
    names to 31 characters; prefers WASAPI entries for their full names.
    """
    t = _norm(target)
    if not t:
        return None
    best, best_score = None, -1
    for d in devices:
        if d.get("max_output_channels", 0) < 1:
            continue
        n = _norm(d.get("name"))
        if not n or (n not in t and t not in n):
            continue
        score = len(n) + (1000 if "wasapi" in _norm(d.get("hostapi_name")) else 0)
        if score > best_score:
            best, best_score = d["index"], score
    return best


# Windows endpoint properties as pycaw keys them: PKEY_AudioEndpoint_FormFactor
# and DEVPKEY_Device_EnumeratorName (the bus: USB, HDAUDIO, BTHENUM...).
FORM_FACTOR = "{1DA5D803-D492-4EDD-8C23-E0C0FFEE7F0E} 0"
ENUMERATOR = "{A45C254E-DF1C-4EFD-8020-67D146A850E0} 24"
# Speakers, line out, then a wired headphone jack - which often has the
# speakers plugged into it. Order is preference.
SPEAKER_FORMS = (1, 2, 3)


def active_outputs():
    """Connected output endpoints as dicts: name, bus, form, device."""
    import warnings
    from pycaw.constants import DEVICE_STATE, EDataFlow
    from pycaw.pycaw import AudioUtilities
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        found = AudioUtilities.GetAllDevices(EDataFlow.eRender.value,
                                             DEVICE_STATE.ACTIVE.value)
        outputs = []
        for d in found:
            props = getattr(d, "properties", None) or {}
            outputs.append({"name": d.FriendlyName or "",
                            "bus": str(props.get(ENUMERATOR) or "").upper(),
                            "form": props.get(FORM_FACTOR), "device": d})
        return outputs


def choose_speaker(outputs, configured):
    """Name of the output to speak on: the configured one while it is
    connected, else any connected speaker, else "" (the Windows default).

    Bluetooth is never chosen automatically - it is how earbuds connect, and
    some call themselves speakers - and neither is a monitor's HDMI audio,
    which usually has nothing to play through. Naming one in config.json
    still works.
    """
    listed = [{"index": o["name"], "name": o["name"], "max_output_channels": 1}
              for o in outputs]
    if pick_output_device(listed, configured) is not None:
        return configured
    speakers = [o for o in outputs
                if o["form"] in SPEAKER_FORMS and not o["bus"].startswith("BTH")]
    if not speakers:
        return ""
    return min(speakers, key=lambda o: (SPEAKER_FORMS.index(o["form"]), o["name"]))["name"]


_CHOSEN = None   # speaker last logged as chosen, so each change is logged once


def resolve_device(target, refresh=False, log=None):
    """Index of the speaker to use for `target`, or None. refresh=True
    re-enumerates the hardware so devices connected after startup are
    picked up."""
    global _CHOSEN
    import sounddevice as sd
    try:
        target = choose_speaker(active_outputs(), target)
    except Exception:
        pass                     # endpoint query failed: go by the name alone
    if log and target != _CHOSEN:
        _CHOSEN = target
        log(f"speaker: {target or 'Windows default output'}")
    if refresh:
        # Separate attempts: after one failed re-init _terminate() raises,
        # and sharing a try with it skipped _initialize() for good.
        for step in (sd._terminate, sd._initialize):
            try:
                step()
            except Exception:
                pass
    hostapis = sd.query_hostapis()
    devices = [
        {"index": i, "name": d["name"],
         "hostapi_name": hostapis[d["hostapi"]]["name"],
         "max_output_channels": d["max_output_channels"]}
        for i, d in enumerate(sd.query_devices())
    ]
    return pick_output_device(devices, target)


def resample(data, src_rate, dst_rate):
    """Linear resample - adequate for speech and tones, no extra dependency."""
    import numpy as np
    if src_rate == dst_rate or len(data) == 0:
        return data
    n = int(round(len(data) * dst_rate / src_rate))
    src_x = np.arange(len(data))
    dst_x = np.linspace(0, len(data) - 1, n)
    return np.interp(dst_x, src_x, data).astype(np.float32)


def boost(data, target_rms=0.30, peak=0.97, max_gain=12.0):
    """Make speech carry across a room.

    Synthesised speech has a low average level even when its peaks are high,
    so plain normalisation barely helps. This lifts the average level and uses
    a soft limiter (tanh) on the peaks, which raises loudness a lot more than
    peak normalisation without the harshness of hard clipping.
    """
    import numpy as np
    data = np.asarray(data, dtype=np.float32)
    if data.size == 0:
        return data
    rms = float(np.sqrt(np.mean(np.square(data))))
    if rms <= 0:
        return data
    gain = min(target_rms / rms, max_gain)
    out = np.tanh(data * gain)
    top = float(np.max(np.abs(out)))
    if top > 0:
        out *= peak / top
    return out.astype(np.float32)


def load_wav(path):
    """Read a PCM wav file as mono float32 in [-1, 1] plus its sample rate."""
    import numpy as np
    with wave.open(path, "rb") as w:
        channels, width, rate, frames = (w.getnchannels(), w.getsampwidth(),
                                         w.getframerate(), w.getnframes())
        raw = w.readframes(frames)
    if width != 2:
        raise ValueError(f"unsupported sample width: {width * 8} bit")
    data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    return data, rate


def tone(freq, ms, rate):
    import numpy as np
    n = int(rate * ms / 1000)
    t = np.arange(n) / rate
    wave_ = 0.85 * np.sin(2 * np.pi * freq * t)
    fade = min(n // 10, 400)          # fade edges so tones do not click
    env = np.ones(n)
    env[:fade] = np.linspace(0, 1, fade)
    env[n - fade:] = np.linspace(1, 0, fade)
    return (wave_ * env).astype(np.float32)


def _ps_quote(value):
    """Escape a value for a PowerShell single-quoted string literal.

    Announcement text is data, not code: it comes from holidays.txt, from
    config.json and from --say. A single apostrophe ("New Year's Day") used
    to close the literal early, which killed the announcement and let the
    remainder of the value run as PowerShell.

    PowerShell also ends the literal on the typographic quotes ‘ ’ ‚ ‛, which
    names pasted from the web ("New Year’s Day") often contain, so each of
    those is doubled too. Doubling, not replacing: a path must survive intact.
    """
    return re.sub("['‘’‚‛]", r"\g<0>\g<0>", str(value))


def _speech_script(text, voice, path, rate_wpm=0):
    """The PowerShell one-liner that renders `text` to `path`."""
    return (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        + (f"try {{ $s.SelectVoice('{_ps_quote(voice)}') }} catch {{}}; "
           if voice else "")
        # Rate is numeric and unquoted, so it is coerced rather than escaped:
        # a non-numeric value in config.json raises here instead of reaching
        # the shell.
        + f"$s.Rate = {int(rate_wpm)}; "
        f"$s.SetOutputToWaveFile('{_ps_quote(path)}'); "
        f"$s.Speak('{_ps_quote(text)}'); "
        "$s.Dispose()"
    )


RENDER_TIMEOUT = 60      # a wedged synthesiser must not stall the whole loop


def render_wav(text, voice, path, rate_wpm=0):
    """Synthesise `text` to a wav file. Returns the path.

    Written to a temporary file and moved into place only once complete, so a
    render interrupted half-way (the installer force-stops this process, or
    the PC loses power) cannot leave a truncated file in the cache. A
    truncated file would otherwise be treated as a valid cache entry forever
    and silence that phrase for good.
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)
    partial = f"{path}.{os.getpid()}.part"
    script = _speech_script(text, voice, partial, rate_wpm)
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=RENDER_TIMEOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode != 0 or not os.path.exists(partial):
            raise RuntimeError(
                f"speech synthesis failed: {result.stderr.strip()[:200]}")
        if os.path.getsize(partial) == 0:
            raise RuntimeError("speech synthesis produced an empty file")
        os.replace(partial, path)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"speech synthesis timed out after {RENDER_TIMEOUT}s")
    finally:
        if os.path.exists(partial):
            try:
                os.remove(partial)
            except OSError:
                pass
    return path


def cache_path(folder, text, voice, rate_wpm=0):
    """Stable filename for a phrase, so re-rendering is skipped on restart.

    The rate is part of the key: without it, changing speech_rate reused the
    wav rendered at the old speed and the setting appeared to do nothing.
    """
    digest = hashlib.sha1(
        f"{voice}|{rate_wpm}|{text}".encode("utf-8")).hexdigest()[:16]
    return os.path.join(folder, f"{digest}.wav")


def _is_playable(path):
    """True if `path` is a wav this program can actually read back."""
    try:
        if os.path.getsize(path) == 0:
            return False
        data, _ = load_wav(path)
        return len(data) > 0
    except Exception:
        return False


def cached_wav(folder, text, voice, rate_wpm=0, render=None):
    """Path to a usable cached rendering of `text`, synthesising if needed.

    Existence alone is not proof of a good cache entry: a file damaged by an
    interrupted render would otherwise be trusted forever and silence that
    phrase for good, so an unreadable entry is discarded and rebuilt.
    """
    render = render or render_wav
    path = cache_path(folder, text, voice, rate_wpm)
    if os.path.exists(path):
        if _is_playable(path):
            return path
        try:
            os.remove(path)
        except OSError:
            pass
    render(text, voice, path, rate_wpm)
    return path


class VolumeFloor:
    """Holds the speaker between a floor and a ceiling while speaking, then
    puts it back.

    The floor makes a low or muted speaker audible. The ceiling (100% unless
    configured) tames a speaker that is too loud at the user's own level.
    Between the two the user's volume is left alone: routine announcements
    should be audible without being startling.
    """

    def __init__(self, get_endpoint, floor=0.5, log=print, ceiling=1.0):
        self.get_endpoint = get_endpoint
        self.floor = floor
        self.ceiling = ceiling
        self.log = log
        self.saved = None

    def raise_if_needed(self):
        """Bring the volume inside floor..ceiling (the ceiling wins a clash)."""
        try:
            vol = self.get_endpoint()
            level, muted = vol.GetMasterVolumeLevelScalar(), vol.GetMute()
            target = min(max(level, self.floor), self.ceiling)
            if target == level and not muted:
                return                      # already in range: leave it alone
            if self.saved is None:
                self.saved = (level, muted)
            vol.SetMute(0, None)
            vol.SetMasterVolumeLevelScalar(target, None)
        except Exception as e:
            self.log(f"volume adjust failed: {e}")

    def restore(self):
        if self.saved is None:
            return
        level, muted = self.saved
        self.saved = None
        try:
            vol = self.get_endpoint()
            vol.SetMasterVolumeLevelScalar(level, None)
            vol.SetMute(muted, None)
        except Exception as e:
            self.log(f"volume restore failed: {e}")


class Speaker:
    """Plays audio on the configured speaker, tolerating device changes."""

    def __init__(self, target, resolve=None, play=None, log=print):
        self.target = target
        self.resolve = resolve or (
            lambda refresh=False: resolve_device(self.target, refresh, self.log))
        self._play = play or self._play_array
        self.log = log

    def _play_array(self, data, rate, device):
        import sounddevice as sd
        info = sd.query_devices(kind="output") if device is None else sd.query_devices(device)
        dst_rate = int(info["default_samplerate"])
        sd.play(resample(data, rate, dst_rate), dst_rate, device=device, blocking=True)

    def _attempt(self, data, rate, device):
        try:
            self._play(data, rate, device)
            return True
        except Exception as e:
            self.log(f"playback on device {device} failed: {e}")
            return False

    def _resolve(self, refresh):
        # A lookup that raises (PortAudio mid re-init) must not skip the
        # default-output fallback in play().
        try:
            return self.resolve(refresh=refresh)
        except Exception as e:
            self.log(f"device lookup failed: {e}")
            return None

    def play(self, data, rate):
        """Try the speaker to use now, re-scan hardware, then the default output.

        Looked up every time (about 20 ms), never cached: the speaker follows
        what is connected, and VolumeFloor makes the same choice on its own,
        so both must see the same hardware.
        """
        device = self._resolve(False)
        if device is not None and self._attempt(data, rate, device):
            return True

        found = self._resolve(True)
        if found is not None:
            self.log(f"speaker output now on device {found}")
            if self._attempt(data, rate, found):
                return True

        # Configured speaker unreachable (unplugged, or hidden inside an RDP
        # session): being heard somewhere beats staying silent.
        return self._attempt(data, rate, None)
