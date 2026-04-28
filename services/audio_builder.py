"""
Audio Sequence Builder
Constructs the dual-language OTP playback list:
  [Local Greeting] + [Local Digits] + [English Greeting] + [English Digits]
"""
from pathlib import Path
import logging

log = logging.getLogger("audio_builder")

DIGITS_SUBDIR  = "digits"
LETTERS_SUBDIR = "letters"
ENGLISH_DIR    = Path("/var/lib/asterisk/sounds/en")


def build_playback_sequence(
    otp_code: str,
    lang_dir: str,
    greeting_file: str = "",
) -> list[str]:
    """
    Build ordered list of absolute .wav paths for Asterisk playback.

    Sequence:
      1. Local greeting WAV (if configured and exists)
      2. Local-language audio files for each OTP character
      3. English "your OTP is" greeting
      4. English audio files for each OTP character

    Args:
        otp_code:     The OTP string (digits/letters)
        lang_dir:     Absolute path to the local language sound dir
        greeting_file: Absolute path to local greeting WAV (optional)

    Returns:
        List of absolute .wav paths in playback order
    """
    local = Path(lang_dir)
    sequence: list[str] = []

    # Step 1 — Local language greeting
    if greeting_file:
        gpath = Path(greeting_file)
        if gpath.exists():
            sequence.append(str(gpath))
            log.debug(f"Added local greeting: {gpath}")
        else:
            log.warning(f"Greeting file not found: {gpath}")

    # Step 2 — Local language digit/letter audio
    local_audio = _resolve_char_audio(otp_code, local)
    sequence.extend(local_audio)
    log.debug(f"Added {len(local_audio)} local audio files")

    # Step 3 — English "your OTP is" announcement
    eng_intro_candidates = [
        ENGLISH_DIR / "your_otp_is.wav",
        ENGLISH_DIR / "your-otp-is.wav",
        ENGLISH_DIR / "otp_greeting.wav",
    ]
    for candidate in eng_intro_candidates:
        if candidate.exists():
            sequence.append(str(candidate))
            log.debug(f"Added English greeting: {candidate}")
            break

    # Step 4 — English digit/letter audio
    eng_audio = _resolve_char_audio(otp_code, ENGLISH_DIR)
    sequence.extend(eng_audio)
    log.debug(f"Added {len(eng_audio)} English audio files")

    log.info(f"Built playback sequence: {len(sequence)} files for OTP '{otp_code}'")
    return sequence


def _resolve_char_audio(code: str, base_dir: Path) -> list[str]:
    """
    Resolve each character in the OTP code to a WAV file path.

    Looks in:
      base_dir/digits/N.wav   for digit characters
      base_dir/letters/X.wav  for letter characters

    Skips characters with no matching file (logs a warning).
    """
    files: list[str] = []
    for char in code.upper():
        if char.isdigit():
            path = base_dir / DIGITS_SUBDIR / f"{char}.wav"
        elif char.isalpha():
            path = base_dir / LETTERS_SUBDIR / f"{char.lower()}.wav"
        else:
            # Skip hyphens, spaces, punctuation
            log.debug(f"Skipping non-alphanumeric char: '{char}'")
            continue

        if path.exists():
            files.append(str(path))
        else:
            log.warning(f"Audio file not found: {path}")

    return files


def sequence_to_asterisk_string(sequence: list[str]) -> str:
    """
    Convert list of .wav paths to Asterisk Playback() argument string.
    Asterisk uses '&' separator and no .wav extension.

    Example:
        ['/sounds/bn/digits/5.wav', '/sounds/en/digits/5.wav']
        → '/sounds/bn/digits/5&/sounds/en/digits/5'
    """
    return "&".join(p.removesuffix(".wav") for p in sequence)


def validate_sound_directory(lang_dir: str) -> dict:
    """
    Check a language sound directory for completeness.
    Returns report of missing files.
    """
    base = Path(lang_dir)
    report = {"path": lang_dir, "missing": [], "found": []}

    # Check digits 0-9
    for d in range(10):
        p = base / DIGITS_SUBDIR / f"{d}.wav"
        if p.exists():
            report["found"].append(str(p))
        else:
            report["missing"].append(str(p))

    # Check letters a-z
    for c in "abcdefghijklmnopqrstuvwxyz":
        p = base / LETTERS_SUBDIR / f"{c}.wav"
        if p.exists():
            report["found"].append(str(p))
        else:
            report["missing"].append(str(p))

    report["complete"] = len(report["missing"]) == 0
    return report
