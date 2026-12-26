#!/usr/bin/env python3
"""Validate locale completeness across ari-engine (and optionally sibling repos).

Canonical source of truth on the engine side is `SupportedLocale` in
`crates/ari-core/src/locale.rs`. Adding a variant there makes the Rust
compiler flag every exhaustive `match SupportedLocale::resolve(...)` across
the workspace; this script catches the remaining file- and crate-level pieces
that Rust's type checker cannot see (prompt markdown files, formatter tables,
`ari-voice` intercept arms, Piper voices, `welcome.rs` name patterns, and
optionally `ari-android` + `ari-skills` coverage).

Modes:
  python3 tools/check_locale_parity.py
      Validate every registered locale in ari-engine (for CI).

  python3 tools/check_locale_parity.py --cross-repo
      Also validate sibling ../ari-android and ../ari-skills repositories.

  python3 tools/check_locale_parity.py --cross-repo --target de
      Print a [DONE]/[TODO] readiness checklist for adding `de`, even before
      `de` is registered in `SupportedLocale` or `SupportedLocales.kt`.

Exit codes:
  0 — all hard checks passed (warnings allowed)
  1 — at least one hard check failed (or a --target locale has [TODO] items)
  2 — invalid usage or missing repository files
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

PROMPT_FILES = (
    "system.md",
    "system-small.md",
    "system-handoff.md",
    "system-small-handoff.md",
)

SUPPORTED_LOCALE_CODE_RE = re.compile(r'Self::[A-Za-z0-9_]+\s*=>\s*"([a-z]{2,3})"')
LOCALE_INFO_RE = re.compile(r'LocaleInfo\(\s*(?:code\s*=\s*)?"([a-z]{2,3})"')
FORMATTER_CODE_RE = re.compile(r'code:\s*"([a-z]{2,3})"')
PARAKEET_ARRAY_RE = re.compile(
    r"const\s+PARAKEET_LANGUAGES\s*:\s*\[&str;\s*\d+\]\s*=\s*\[(.*?)\];",
    re.DOTALL,
)
QUOTED_CODE_RE = re.compile(r'"([a-z]{2,3})"')
PIPER_LANG_RE = re.compile(r'language:\s*"([a-z]{2,3})"')
NAME_PATTERNS_RE = re.compile(r"NAME_PATTERNS\s*:\s*LazyLock<\[Regex;\s*(\d+)\]>")
FN_BODY_RE_TMPL = r"fn\s+{name}\s*\([^)]*\)[^{{]*\{{(.*?)\n\}}"


def extract_engine_locales(locale_rs: Path) -> list[str]:
    """Parse ordered ISO 639-1 codes from `SupportedLocale::code`."""
    if not locale_rs.is_file():
        print(f"ERROR: missing {locale_rs}", file=sys.stderr)
        sys.exit(2)
    text = locale_rs.read_text(encoding="utf-8")
    match = re.search(
        r"pub\s+const\s+fn\s+code\s*\(\s*self\s*\)\s*->\s*&'static\s+str\s*\{(.*?)\n\s*\}",
        text,
        re.DOTALL,
    )
    if not match:
        print(f"ERROR: could not parse SupportedLocale::code in {locale_rs}", file=sys.stderr)
        sys.exit(2)
    codes = SUPPORTED_LOCALE_CODE_RE.findall(match.group(1))
    if not codes:
        print(f"ERROR: no locale codes found in {locale_rs}", file=sys.stderr)
        sys.exit(2)
    return codes


def extract_android_locales(supported_locales_kt: Path) -> list[str]:
    """Parse ordered ISO 639-1 codes from Android's `SupportedLocales.entries`."""
    text = supported_locales_kt.read_text(encoding="utf-8")
    return LOCALE_INFO_RE.findall(text)


def extract_fn_body(text: str, fn_name: str) -> str:
    match = re.search(FN_BODY_RE_TMPL.format(name=re.escape(fn_name)), text, re.DOTALL)
    return match.group(1) if match else ""


def extract_parakeet_languages(stt_models_rs: Path) -> set[str]:
    if not stt_models_rs.is_file():
        return set()
    text = stt_models_rs.read_text(encoding="utf-8")
    match = PARAKEET_ARRAY_RE.search(text)
    if not match:
        return set()
    return set(QUOTED_CODE_RE.findall(match.group(1)))


def extract_piper_languages(tts_voices_rs: Path) -> set[str]:
    if not tts_voices_rs.is_file():
        return set()
    text = tts_voices_rs.read_text(encoding="utf-8")
    return set(PIPER_LANG_RE.findall(text))


def extract_name_pattern_count(welcome_rs: Path) -> int | None:
    if not welcome_rs.is_file():
        return None
    text = welcome_rs.read_text(encoding="utf-8")
    match = NAME_PATTERNS_RE.search(text)
    return int(match.group(1)) if match else None


def extract_formatter_codes(formatters_rs: Path) -> set[str]:
    if not formatters_rs.is_file():
        return set()
    return set(FORMATTER_CODE_RE.findall(formatters_rs.read_text(encoding="utf-8")))


def stt_coverage_note(locale: str, parakeet_langs: set[str]) -> str:
    if locale == "en":
        return "Kroko (streaming) + Parakeet Ultra"
    if locale in parakeet_langs:
        return "Parakeet Ultra (recommended) + Whisper Turbo"
    return "Whisper Turbo fallback (not in PARAKEET_LANGUAGES)"


def emit(status: str, label: str, detail: str = "") -> None:
    suffix = f" — {detail}" if detail else ""
    line = f"[{status}] {label}{suffix}"
    if "GITHUB_ACTIONS" in os.environ and status == "FAIL":
        print(f"::error::{label}{suffix}", file=sys.stderr)
    elif "GITHUB_ACTIONS" in os.environ and status == "WARN":
        print(f"::warning::{label}{suffix}")
    elif status in ("FAIL", "TODO"):
        print(line, file=sys.stderr if status == "FAIL" else sys.stdout)
    else:
        print(line)


def check_engine_locale(
    engine_root: Path,
    locale: str,
    registered_locales: list[str],
    formatter_codes: set[str],
    parakeet_langs: set[str],
    piper_langs: set[str],
    intercept_text: str,
    name_pattern_count: int | None,
    *,
    checklist_mode: bool,
) -> tuple[int, int]:
    """Return (failures, warnings) for one locale in ari-engine."""
    failures = 0
    warnings = 0
    fail_tag = "TODO" if checklist_mode else "FAIL"

    if checklist_mode:
        if locale in registered_locales:
            emit("DONE", f"ari-core: SupportedLocale includes `{locale}`")
        else:
            failures += 1
            emit("TODO", f"ari-core: add `{locale}` variant to crates/ari-core/src/locale.rs")

    # 1. LLM prompt files
    prompt_dir = engine_root / "crates" / "ari-llm" / "prompts" / locale
    missing_prompts = [f for f in PROMPT_FILES if not (prompt_dir / f).is_file()]
    if not missing_prompts:
        emit("DONE" if checklist_mode else "OK  ", f"ari-llm prompts/{locale}/", "all 4 files present")
    else:
        failures += 1
        emit(
            fail_tag,
            f"ari-llm prompts/{locale}/",
            f"missing: {', '.join(missing_prompts)}",
        )

    # 2. Formatters
    if locale in formatter_codes:
        emit("DONE" if checklist_mode else "OK  ", f"ari-skill-loader formatters.rs (`{locale}`)")
    else:
        failures += 1
        emit(fail_tag, f"ari-skill-loader formatters.rs (`{locale}`)", "no LocaleFormatter entry")

    # 3. Voice intercept arms (for non-en locales)
    if locale != "en":
        stop_body = extract_fn_body(intercept_text, "stop_phrases")
        endings_body = extract_fn_body(intercept_text, "spoken_endings")
        has_stop = bool(re.search(rf'"{re.escape(locale)}"\s*=>', stop_body))
        has_endings = bool(re.search(rf'"{re.escape(locale)}"\s*=>', endings_body))
        if has_stop and has_endings:
            emit("DONE" if checklist_mode else "OK  ", f"ari-voice intercept.rs (`{locale}`)")
        else:
            missing = []
            if not has_stop:
                missing.append("stop_phrases")
            if not has_endings:
                missing.append("spoken_endings")
            failures += 1
            emit(
                fail_tag,
                f"ari-voice intercept.rs (`{locale}`)",
                f"missing arm(s): {', '.join(missing)}",
            )

    # 4. STT coverage (informational)
    emit(
        "INFO" if not checklist_mode else "DONE",
        f"ari-voice stt_models.rs (`{locale}`)",
        stt_coverage_note(locale, parakeet_langs),
    )

    # 5. Piper TTS voices (warning, not hard error — Android uses platform TTS)
    if locale in piper_langs:
        emit("DONE" if checklist_mode else "OK  ", f"ari-voice tts_voices.rs (`{locale}`)")
    else:
        warnings += 1
        note = "no Piper voice yet (optional for Android; needed for desktop/non-Android)"
        if locale == "de":
            note += " — remember NFD phoneme decomposition note in tts_voices.rs"
        emit("WARN", f"ari-voice tts_voices.rs (`{locale}`)", note)

    # 6. welcome.rs NAME_PATTERNS count (warning)
    expected_patterns = len(registered_locales) if not checklist_mode else len(set(registered_locales) | {locale})
    if name_pattern_count is not None:
        if name_pattern_count >= expected_patterns:
            emit(
                "DONE" if checklist_mode else "OK  ",
                "ari-engine welcome.rs NAME_PATTERNS",
                f"{name_pattern_count} regex(es) for {expected_patterns} locale(s)",
            )
        else:
            warnings += 1
            emit(
                "WARN",
                "ari-engine welcome.rs NAME_PATTERNS",
                f"only {name_pattern_count} regex(es) for {expected_patterns} locale(s)",
            )

    # 7. Assistant English language name hint (informational in checklist mode)
    if checklist_mode:
        assistant_rs = engine_root / "crates" / "ari-skill-loader" / "src" / "assistant.rs"
        if assistant_rs.is_file():
            ast_text = assistant_rs.read_text(encoding="utf-8")
            if locale in registered_locales or re.search(rf'"{re.escape(locale)}"\s*=>\s*Some\(', ast_text):
                emit("DONE", f"ari-skill-loader assistant.rs (`{locale}`)", "English language name mapped")
            else:
                emit("TODO", f"ari-skill-loader assistant.rs (`{locale}`)", "add English language name mapping")

    return failures, warnings


def check_orphan_prompts(engine_root: Path, registered_locales: list[str]) -> int:
    prompts_dir = engine_root / "crates" / "ari-llm" / "prompts"
    if not prompts_dir.is_dir():
        return 0
    registered = set(registered_locales)
    failures = 0
    for child in sorted(prompts_dir.iterdir()):
        if child.is_dir() and child.name not in registered:
            failures += 1
            emit(
                "FAIL",
                f"ari-llm prompts/{child.name}/",
                "directory exists but locale is not registered in SupportedLocale",
            )
    return failures


def run_child_script(script: Path) -> tuple[int, str]:
    proc = subprocess.run(
        [sys.executable, str(script)],
        cwd=script.parent.parent,
        text=True,
        capture_output=True,
    )
    output = (proc.stdout + proc.stderr).strip()
    return proc.returncode, output


def check_android(
    android_dir: Path,
    engine_locales: list[str],
    target: str | None,
) -> tuple[int, int]:
    failures = 0
    warnings = 0
    checklist_mode = target is not None
    fail_tag = "TODO" if checklist_mode else "FAIL"

    print("\n== ari-android ==")
    supported_kt = (
        android_dir
        / "app"
        / "src"
        / "main"
        / "java"
        / "dev"
        / "heyari"
        / "ari"
        / "locale"
        / "SupportedLocales.kt"
    )
    if not supported_kt.is_file():
        emit("FAIL", "ari-android SupportedLocales.kt", f"not found at {supported_kt}")
        return 1, 0

    android_locales = extract_android_locales(supported_kt)

    if checklist_mode:
        if target in android_locales:
            emit("DONE", f"SupportedLocales.kt includes `{target}`")
        else:
            failures += 1
            emit("TODO", f"SupportedLocales.kt: add LocaleInfo entry for `{target}`")

        strings_xml = android_dir / "app" / "src" / "main" / "res" / f"values-{target}" / "strings.xml"
        if strings_xml.is_file():
            emit("DONE", f"app/src/main/res/values-{target}/strings.xml exists")
        else:
            failures += 1
            emit("TODO", f"create app/src/main/res/values-{target}/strings.xml")

        fastlane_dir = android_dir / "fastlane" / "metadata" / "android"
        if fastlane_dir.is_dir():
            matches = [d.name for d in fastlane_dir.iterdir() if d.is_dir() and d.name.split("-")[0] == target]
            if matches:
                emit("DONE", f"fastlane metadata ({', '.join(sorted(matches))})")
            else:
                warnings += 1
                emit("WARN", f"fastlane/metadata/android/{target}-* (optional store listing)")
        return failures, warnings

    # Cross-repo parity check against engine
    if set(android_locales) == set(engine_locales):
        emit("OK  ", "SupportedLocales.kt matches ari-core SupportedLocale", ", ".join(android_locales))
    else:
        failures += 1
        emit(
            fail_tag,
            "SupportedLocales.kt out of sync with ari-core SupportedLocale",
            f"android={android_locales}, engine={engine_locales}",
        )

    parity_script = android_dir / "tools" / "check_translation_parity.py"
    if parity_script.is_file():
        rc, out = run_child_script(parity_script)
        if rc == 0:
            emit("OK  ", "tools/check_translation_parity.py passed")
        else:
            failures += 1
            emit("FAIL", "tools/check_translation_parity.py failed", out.replace("\n", " | "))
    return failures, warnings


def check_skills(
    skills_dir: Path,
    engine_locales: list[str],
    target: str | None,
) -> tuple[int, int]:
    failures = 0
    warnings = 0
    print("\n== ari-skills ==")
    skills_root = skills_dir / "skills"
    if not skills_root.is_dir():
        emit("FAIL", "ari-skills skills/", f"not found at {skills_root}")
        return 1, 0

    skill_dirs = sorted(d for d in skills_root.iterdir() if d.is_dir() and not d.name.startswith("."))

    if target is not None:
        manifest_done = []
        manifest_todo = []
        strings_done = []
        strings_todo = []
        for sdir in skill_dirs:
            if (sdir / f"SKILL.{target}.md").is_file():
                manifest_done.append(sdir.name)
            else:
                manifest_todo.append(sdir.name)
            if (sdir / "strings" / "en.json").is_file():
                if (sdir / "strings" / f"{target}.json").is_file():
                    strings_done.append(sdir.name)
                else:
                    strings_todo.append(sdir.name)

        if not manifest_todo:
            emit("DONE", f"SKILL.{target}.md manifests", f"{len(manifest_done)}/{len(skill_dirs)} skills")
        else:
            failures += 1
            emit(
                "TODO",
                f"SKILL.{target}.md manifests ({len(manifest_done)}/{len(skill_dirs)})",
                f"missing: {', '.join(manifest_todo)}",
            )

        total_strings = len(strings_done) + len(strings_todo)
        if not strings_todo:
            emit("DONE", f"strings/{target}.json tables", f"{len(strings_done)}/{total_strings} skills with strings")
        else:
            failures += 1
            emit(
                "TODO",
                f"strings/{target}.json tables ({len(strings_done)}/{total_strings})",
                f"missing: {', '.join(strings_todo)}",
            )

        # Report WASM skills whose Rust parsers contain locale-specific logic
        wasm_with_src = sorted(
            d.name for d in skill_dirs if (d / "src").is_dir() and (d / "Cargo.toml").is_file()
        )
        if wasm_with_src:
            emit(
                "WARN",
                "WASM skill Rust parsers to review for locale-specific terms",
                ", ".join(wasm_with_src),
            )
        return failures, warnings

    # Cross-repo mode: run ari-skills' own validator and print per-locale coverage
    parity_script = skills_dir / "tools" / "check_locale_parity.py"
    if parity_script.is_file():
        rc, out = run_child_script(parity_script)
        if rc == 0:
            emit("OK  ", "tools/check_locale_parity.py passed")
        else:
            failures += 1
            emit("FAIL", "tools/check_locale_parity.py failed", out.replace("\n", " | "))

    for locale in engine_locales:
        if locale == "en":
            continue
        with_manifest = sum(1 for d in skill_dirs if (d / f"SKILL.{locale}.md").is_file())
        with_strings = sum(
            1
            for d in skill_dirs
            if (d / "strings" / "en.json").is_file() and (d / "strings" / f"{locale}.json").is_file()
        )
        total_strings = sum(1 for d in skill_dirs if (d / "strings" / "en.json").is_file())
        emit(
            "INFO",
            f"coverage `{locale}`",
            f"manifests {with_manifest}/{len(skill_dirs)}, strings {with_strings}/{total_strings}",
        )
    return failures, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description="Check locale parity across Ari repositories.")
    parser.add_argument(
        "--cross-repo",
        action="store_true",
        help="Also validate sibling ari-android and ari-skills repositories.",
    )
    parser.add_argument(
        "--target",
        metavar="LOCALE",
        help="Print a [DONE]/[TODO] readiness checklist for adding LOCALE (e.g. de).",
    )
    parser.add_argument("--android-dir", type=Path, help="Path to ari-android checkout.")
    parser.add_argument("--skills-dir", type=Path, help="Path to ari-skills checkout.")
    args = parser.parse_args()

    engine_root = Path(__file__).resolve().parent.parent
    workspace_root = engine_root.parent
    android_dir = args.android_dir or (workspace_root / "ari-android")
    skills_dir = args.skills_dir or (workspace_root / "ari-skills")

    target = args.target.lower().strip() if args.target else None
    if target is not None and not re.fullmatch(r"[a-z]{2,3}", target):
        print(f"ERROR: invalid --target locale `{args.target}` (expected 2-3 lowercase letters)", file=sys.stderr)
        return 2

    registered = extract_engine_locales(engine_root / "crates" / "ari-core" / "src" / "locale.rs")
    formatters = extract_formatter_codes(engine_root / "crates" / "ari-skill-loader" / "src" / "formatters.rs")
    parakeet_langs = extract_parakeet_languages(engine_root / "crates" / "ari-voice" / "src" / "stt_models.rs")
    piper_langs = extract_piper_languages(engine_root / "crates" / "ari-voice" / "src" / "tts_voices.rs")
    welcome_count = extract_name_pattern_count(engine_root / "crates" / "ari-engine" / "src" / "welcome.rs")
    intercept_rs = engine_root / "crates" / "ari-voice" / "src" / "session" / "intercept.rs"
    intercept_text = intercept_rs.read_text(encoding="utf-8") if intercept_rs.is_file() else ""

    failures = 0
    warnings = 0

    if target is not None:
        print(f"Locale readiness checklist for `{target}`")
        print(f"Currently registered in ari-core: {', '.join(registered)}")
        print("\n== ari-engine ==")
        f, w = check_engine_locale(
            engine_root,
            target,
            registered,
            formatters,
            parakeet_langs,
            piper_langs,
            intercept_text,
            welcome_count,
            checklist_mode=True,
        )
        failures += f
        warnings += w
    else:
        print(f"== ari-engine (registered: {', '.join(registered)}) ==")
        for locale in registered:
            f, w = check_engine_locale(
                engine_root,
                locale,
                registered,
                formatters,
                parakeet_langs,
                piper_langs,
                intercept_text,
                welcome_count,
                checklist_mode=False,
            )
            failures += f
            warnings += w
        failures += check_orphan_prompts(engine_root, registered)

    if args.cross_repo:
        f, w = check_android(android_dir, registered, target)
        failures += f
        warnings += w
        f, w = check_skills(skills_dir, registered, target)
        failures += f
        warnings += w

    print()
    if failures:
        if target is not None:
            print(f"{failures} remaining [TODO] item(s) for `{target}` ({warnings} warning(s)).")
        else:
            print(f"{failures} locale parity failure(s) ({warnings} warning(s)).", file=sys.stderr)
        return 1

    if target is not None:
        print(f"All checked items for `{target}` are [DONE] ({warnings} warning(s)).")
    else:
        print(f"Locale parity check passed ({warnings} warning(s)).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
