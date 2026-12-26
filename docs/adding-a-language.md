# Adding a Language to Ari (End-to-End Guide)

This is the single cross-repository contributor guide and checklist for adding a new platform language (for example, German `de`) across **ari-engine**, **ari-skills**, **ari-android**, and optionally **ari-tools**.

> **Rule 0 — Native speakers only (no machine translation).**
> Never machine-translate strings, manifests, prompts, or skill phrases into a language you do not read fluently. A plausible-sounding wrong translation in a voice assistant is worse than no translation. Pick one consistent conversational register and stick to it across every repository (for example, informal `du` in German, matching Italian `tu`).

---

## Live Progress Tracker

Use the parity script in `ari-engine` to see what is already ready and what remains for your target locale (even before registering it):

```bash
python3 ari-engine/tools/check_locale_parity.py --cross-repo --target de
```

Every item prints `[DONE]`, `[TODO]`, or `[WARN]` across `ari-engine`, `ari-android`, and `ari-skills`.

---

## Recommended PR Order

Add a new language in this order so each layer can build and validate cleanly on top of the previous one:

1. **`ari-engine`** — register the `SupportedLocale` variant, let the Rust compiler flag every exhaustive `match`, add normalisation/formatters/prompts/built-in skill phrases/voice intercepts.
2. **`ari-skills`** — add `SKILL.<locale>.md` manifests, `strings/<locale>.json` tables, and locale-specific parser dictionaries inside WASM skills; rebuild `.wasm` binaries and open PRs.
3. **`ari-android`** — add `app/src/main/res/values-<locale>/strings.xml` and a single `LocaleInfo` line in `SupportedLocales.kt` (onboarding, settings, and skill dialogs all read from it).
4. **Optional: `ari-tools` + `ari-voice/src/tts_voices.rs`** — publish Piper TTS voices for desktop / non-Android frontends (Android uses platform TTS).

---

## Architecture Overview

| Concern | Single source of truth | Enforced by |
|---|---|---|
| Engine locale registry | `ari-engine/crates/ari-core/src/locale.rs` (`SupportedLocale`) | Rust exhaustive `match` + `ari-engine/tools/check_locale_parity.py` |
| Android locale registry | `ari-android/.../locale/SupportedLocales.kt` (`LocaleInfo` list) | `ari-android/tools/check_translation_parity.py` |
| Android UI strings | `ari-android/app/src/main/res/values/strings.xml` | `ari-android/tools/check_translation_parity.py` |
| Skill manifests & strings | `ari-skills/skills/*/SKILL.en.md` & `strings/en.json` | `ari-skills/tools/check_locale_parity.py` (`implemented == declared`) |
| Cross-repo drift | All three repos above | `python3 ari-engine/tools/check_locale_parity.py --cross-repo` |

---

## German (`de`) Notes

If you are contributing German (`de`), several pieces are already in place or have specific gotchas:

- **On-device STT is already ready:** `"de"` is already listed in `PARAKEET_LANGUAGES` in `ari-engine/crates/ari-voice/src/stt_models.rs`, so Parakeet Ultra (`parakeet-ultra-int8-2026-11`) works out of the box with Whisper Turbo as fallback.
- **Cloud-assistant language hint already exists:** `ari-engine/crates/ari-skill-loader/src/assistant.rs` already maps `"de" => Some("German")`.
- **Fallback & routing prompt stubs exist (review as a native speaker):** `ari-engine/crates/ari-engine/src/lib.rs` already contains `"de"` arms in `fallback_response_for` and `build_assistant_routing_prompt` — verify phrasing and informal `du` consistency when promoting `de` into `SupportedLocale`.
- **Casing & umlauts:** Rust's `str::to_lowercase()` preserves `ä`, `ö`, `ü`, and `ß`. Decide explicitly whether your skill dictionaries handle ASCII fallbacks (e.g. `ae`/`oe`/`ue`/`ss`) if STT ever drops umlauts.
- **Clock & date conventions:** Use 24-hour time (`%H:%M`, e.g. `15:25`), decimal comma (`,`), thousands dot (`.`), and suffix currency with a space (`1.234,56 €`).
- **Register:** Use informal `du` consistently across UI strings, skill responses, and LLM prompts (matching Italian `tu`).
- **Piper TTS (desktop/non-Android) gotcha:** As documented at the top of `ari-engine/crates/ari-voice/src/tts_voices.rs`, voices whose `espeak-ng` phonemes contain precomposed characters (such as `ç`) require NFD phoneme decomposition, as Piper does.

---

## Step 1: `ari-engine`

### 1.1 Register the locale (compiler-guided checklist)

- [ ] Add the new variant (e.g. `De`) to `SupportedLocale` in `ari-engine/crates/ari-core/src/locale.rs`:
  - `pub enum SupportedLocale`
  - `SupportedLocale::ALL`
  - `SupportedLocale::from_code`
  - `SupportedLocale::code` (lowercase ISO 639-1, e.g. `"de"`)
  - `SupportedLocale::english_name` (e.g. `"German"`)
  - `SupportedLocale::native_name` (e.g. `"Deutsch"`)
- [ ] Run `cargo check --workspace` (or `cargo test --workspace` once `ari-skills` is alongside). Because every locale `match` uses `SupportedLocale::resolve(...)` / `SupportedLocale::from_code(...)` with no wildcard arm, the compiler will list every single site that needs a new arm.

### 1.2 Input normalisation (`ari-core`)

- [ ] `crates/ari-core/src/lib.rs` — `normalize_input`:
  - Add locale-specific pre-cleaning if needed (e.g. contractions/elisions), or return `lower` if none apply.
  - Add meridiem collapsing and number-word replacement arms if applicable (for 24-hour locales like `de`, returning `cleaned` unchanged is fine until number-word normalisation is needed).
  - Add unit tests verifying punctuation, decimals (e.g. `3,14`), and diacritics.

### 1.3 Date, number, and currency formatters (`ari-skill-loader`)

- [ ] `crates/ari-skill-loader/src/formatters.rs`:
  - Add `const FORMATTER_<LOCALE>: LocaleFormatter` with `month_full`, `month_short`, `decimal`, `group`, `currency_position`, and `currency_space`.
  - Add the new arm in `format_for`.
  - Add unit tests for `format_date`, `format_number`, and `format_currency`.
- [ ] `crates/ari-skill-loader/src/assistant.rs`:
  - Verify `english_language_name` now resolves via `SupportedLocale::english_name()` (remove any pre-existing `None => match locale` stub for the newly registered code).

### 1.4 Built-in Rust skills (`ari-skills` crate)

Every built-in skill in `ari-engine/crates/ari-skills/src/` uses a union trigger dictionary plus exhaustive `match SupportedLocale::resolve(...)` for responses and examples:

- [ ] `crates/ari-skills/src/calculator.rs` — `TRIGGER_WORDS`, `MATH_WORDS_<LOCALE>`, `PERCENT_PHRASES_<LOCALE>`, `LEADIN_PHRASES_<LOCALE>`, `CALCULATOR_EXAMPLES_<LOCALE>`, error text in `execute`.
- [ ] `crates/ari-skills/src/current_time.rs` — `TRIGGER_PHRASES`, `CURRENT_TIME_EXAMPLES_<LOCALE>`, time format in `execute` (`%H:%M` for 24-hour locales).
- [ ] `crates/ari-skills/src/date.rs` — `TRIGGER_PHRASES`, `TIME_WORDS`, weekday/month tables, `DATE_EXAMPLES_<LOCALE>`, response template in `execute`.
- [ ] `crates/ari-skills/src/greeting.rs` — `GREETINGS`, `HOW_ARE_YOU`, `RESPONSES_<LOCALE>`, `how_are_you_response`, `GREETING_EXAMPLES_<LOCALE>`.
- [ ] `crates/ari-skills/src/open.rs` — `TRIGGER_WORDS`, `OPEN_EXAMPLES_<LOCALE>` (keep canonical `app_name` English!), prompt in `execute`.
- [ ] `crates/ari-skills/src/search.rs` — `LEAD_INS`, `COMMANDS`, `TAILS`, `REFERENCES`, prompt in `execute`.

### 1.5 Engine phrases, commands, welcome, and handoff (`ari-engine` crate)

- [ ] `crates/ari-engine/src/lib.rs`:
  - Move existing `"de"`/`"fr"`/`"es"` arm (if present) into the `SupportedLocale` branch of `fallback_response_for` and `build_assistant_routing_prompt`, and review phrasing as a native speaker.
  - Add arms for all built-in conversation and memory functions: `cancel_ack_for`, `cancel_phrases`, `enter_conversation_phrases`, `exit_conversation_phrases`, `enter_conversation_ack_for`, `exit_conversation_ack_for`, `conversation_memory_required_msg_for`, `clear_conversation_phrases`, `conversation_cleared_ack_for`, `skill_suggestion_response`, `capture_prefixes`, `forget_prefixes`, `forget_all_phrases`, `recall_query_phrases`, `fact_remembered_ack_for`, `is_bare_name_request`, `name_fillers`, `name_refusals`, `name_fact_for`, `name_prompt_for`, `name_captured_ack_for`, `name_not_caught_for`, `fact_forgotten_ack_for`, `fact_not_found_ack_for`, `facts_cleared_ack_for`, `recall_query_intro_for`, `no_facts_remembered_for`, `not_sure_for`, `handoff_offer_for`, `handoff_yes_phrases`, `handoff_no_phrases`.
  - Remember: prefix lists (`capture_prefixes`, `forget_prefixes`, `device_handoff::prefixes`) must be ordered **longest-first** and end with a trailing space.
- [ ] `crates/ari-engine/src/slash_command.rs` — add `SupportedLocale::<Loc>` arms to `description_for`.
- [ ] `crates/ari-engine/src/device_handoff.rs` — add arms to `prefixes`, `fillers`, `kind_named`, `handed_off`, `unreachable`, `no_such_device`, `which_one`, `already_here`, `nothing_to_continue`, `too_long`.
- [ ] `crates/ari-engine/src/welcome.rs` — add a regex to `NAME_PATTERNS` (and update the array length) matching `name_fact_for` (e.g. `ich heiße`, `mein name ist`, `nenn mich`).
- [ ] `crates/ari-engine/src/named_assistant.rs` — add natural lead-in `FLUFF_WORDS`, `VERBS`, and `CONNECTORS` if needed (optional; union table).

### 1.6 On-device LLM system prompts (`ari-llm`)

- [ ] Create `crates/ari-llm/prompts/<locale>/` with all 4 files (use `prompts/en/` and `prompts/it/` as structural references):
  - `system.md`
  - `system-small.md`
  - `system-handoff.md`
  - `system-small-handoff.md`
- [ ] Keep `QUERY:` (the `HANDOFF_MARKER`) **in English** inside the handoff prompts — the engine parses it verbatim in every language.
- [ ] Avoid teaching the model a literal `Response:` prefix it might speak aloud (see comments in `ari-llm/src/lib.rs`).
- [ ] Add `include_str!` constants and `match` arms in `crates/ari-llm/src/lib.rs` (`build_system_prompt`).

### 1.7 Voice (`ari-voice`)

- [ ] `crates/ari-voice/src/session/intercept.rs` — add `"<locale>" =>` arms in both `stop_phrases` and `spoken_endings` (checked by `tools/check_locale_parity.py`).
- [ ] `crates/ari-voice/src/stt_models.rs` — verify whether `<locale>` is in `PARAKEET_LANGUAGES` (German `"de"` already is). If not, Ari falls back to Whisper Turbo automatically.
- [ ] `crates/ari-voice/src/wake_phrase.rs` — optional: add locale-specific mishears in `mishears_for` only once real voice logs show systematic artefacts. (The wake-word model itself stays English-only.)
- [ ] `crates/ari-voice/src/tts_voices.rs` — optional for Android (uses platform TTS), required for desktop/non-Android Piper voices; built and published via `ari-tools/scripts/build_voices.py`.

### 1.8 Verify `ari-engine`

```bash
cd ari-engine
python3 tools/check_locale_parity.py
cargo test --workspace
cargo build -p ari-ffi --no-default-features --bin keyword-hit
```

---

## Step 2: `ari-skills`

Read [`ari-skills/docs/i18n.md`](../../ari-skills/docs/i18n.md) for manifest and SDK helper rules. Remember the invariant: **`implemented == declared`**.

### 2.1 Manifests and runtime string tables (all 15 skills)

For each skill directory under `ari-skills/skills/`:

- [ ] Copy `SKILL.en.md` → `SKILL.<locale>.md` and translate `name`, `description`, markdown body, `examples`, and **rewrite** `matching.patterns` naturally (do not translate word-for-word).
- [ ] Keep `id`, `type`, `capabilities`, and the `declarative`/`wasm` structural block **identical** to `SKILL.en.md`.
- [ ] Add `<locale>` to `metadata.ari.languages` in **every** `SKILL.*.md` of that skill.
- [ ] If `strings/en.json` exists, copy to `strings/<locale>.json` and translate values while preserving keys and `{placeholder}` names (unless formatting intentionally differs, e.g. 24-hour clock `{h24}`).

### 2.2 WASM skill Rust parsers

Several WASM skills parse natural language in Rust code inside `skills/<name>/src/` and need locale-specific dictionaries or branches (then rebuild with `./build.sh` inside each skill directory):

- [ ] `skills/alarm/src/parse.rs` — alarm triggers, time/recurrence words
- [ ] `skills/message/src/parse.rs` & `lib.rs` — pronouns, openers, prepositions, yes/no words
- [ ] `skills/music/src/parse.rs` — play/pause/skip verbs and prepositions
- [ ] `skills/navigation/src/parse.rs` — navigation verbs, contracted prepositions, phrasings
- [ ] `skills/reminder/src/parse.rs`, `query.rs`, `layer_c.rs` — weekdays, months, relative dates (`heute`/`morgen`), list verbs/connectors, 24-hour clock & all-day label, Layer C language instruction
- [ ] `skills/timer/src/parse.rs` — duration units, timer verbs
- [ ] `skills/weather/src/router.rs` & `present.rs` — weather facets, `today`/`tomorrow`/`this week`, location preposition (and test locale list in `present.rs`)

*(Skills without natural-language Rust parsers: `github-zen`, `home-assistant`, `wasm-echo`; declarative skills: `chatgpt`, `claude`, `coin-flip`, `counter`, `gemini`.)*

### 2.3 Verify `ari-skills`

```bash
cd ari-skills
python3 tools/check_locale_parity.py
```

---

## Step 3: `ari-android`

See [`ari-android/CONTRIBUTING.md`](../../ari-android/CONTRIBUTING.md#translations) for Android resource escaping and tone rules.

- [ ] Copy `app/src/main/res/values/strings.xml` → `app/src/main/res/values-<locale>/strings.xml` and translate **every** `<string>` value (preserve `name=`, `%1$s`/`%1$d` placeholders, inline HTML tags, and brand names like `Ari`, `ChatGPT`, `Claude`, `Gemini`).
- [ ] Add one `LocaleInfo` entry to `SupportedLocales.entries` in `app/src/main/java/dev/heyari/ari/locale/SupportedLocales.kt`:
  ```kotlin
  LocaleInfo(code = "de", nativeName = "Deutsch", englishName = "German"),
  ```
  This single line automatically updates:
  - Onboarding language picker (`LanguageScreen.kt`)
  - Settings language picker (`SettingsSections.kt`)
  - Skill locale-mismatch dialog (`SkillDetailScreen.kt`)
  - Translation parity check (`tools/check_translation_parity.py`)
- [ ] Optional: add store listing metadata under `fastlane/metadata/android/<locale-REGION>/` (e.g. `de-DE`).

### 3.1 Verify `ari-android`

```bash
cd ari-android
python3 tools/check_translation_parity.py
./gradlew :app:testPlayDebugUnitTest
./gradlew :app:assemblePlayDebug
```

Then run Ari on a device or emulator, switch to the new language, and walk through onboarding, conversation, voice commands, skills, and settings to spot truncation or copy issues.

---

## Step 4 (Optional): Desktop / Non-Android Piper TTS (`ari-tools`)

Android uses the platform TTS engine, so Piper voices are not required to ship Android support. For desktop and speaker frontends:

- [ ] Check licences carefully in `ari-tools/scripts/build_voices.py` (only permissive, redistributable voices & training bases).
- [ ] Add `LANGUAGE_NAMES`, `PREVIEW_LINES`, and `VOICES` entries in `ari-tools/scripts/build_voices.py`.
- [ ] Handle NFD phoneme decomposition if the language's `espeak-ng` output contains precomposed characters (see note in `ari-engine/crates/ari-voice/src/tts_voices.rs`).
- [ ] Build/publish the voice release and add matching `PiperVoice` constants to `ari-engine/crates/ari-voice/src/tts_voices.rs`.

---

## Final Cross-Repo Check

```bash
python3 ari-engine/tools/check_locale_parity.py --cross-repo
```

Should exit `0` with all registered locales in sync across `ari-engine`, `ari-android`, and `ari-skills`.
