//! Canonical registry of languages Ari supports end-to-end.
//!
//! Adding a new variant here (e.g. `De`) makes the Rust compiler point to
//! every exhaustive `match SupportedLocale::resolve(...)` across the
//! workspace — input normalisation, date/number/currency formatters,
//! built-in skills, engine commands/acks, and LLM system prompts — so a
//! new language cannot silently leave hardcoded `"en"` / `"it"` branches
//! behind.
//!
//! See `docs/adding-a-language.md` for the full cross-repository guide.

/// A language with end-to-end platform support in Ari.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum SupportedLocale {
    En,
    It,
    De,
}

impl SupportedLocale {
    /// Every supported locale, in canonical order (English first).
    pub const ALL: &'static [SupportedLocale] = &[
        SupportedLocale::En,
        SupportedLocale::It,
        SupportedLocale::De,
    ];

    /// Parse a locale tag (e.g. `"it"`, `"en-GB"`, `"it_IT"`, `"IT"`) by
    /// stripping any region/script subtag on `'-'` or `'_'` and matching the
    /// primary language code case-insensitively.
    ///
    /// Returns `None` for languages Ari does not yet support.
    pub fn from_code(locale: &str) -> Option<Self> {
        let primary = locale.split(['-', '_']).next().unwrap_or_default();
        if primary.eq_ignore_ascii_case("en") {
            Some(Self::En)
        } else if primary.eq_ignore_ascii_case("it") {
            Some(Self::It)
        } else if primary.eq_ignore_ascii_case("de") {
            Some(Self::De)
        } else {
            None
        }
    }

    /// Resolve a locale tag to its [`SupportedLocale`], falling back to
    /// [`SupportedLocale::En`] for unsupported or empty tags.
    pub fn resolve(locale: &str) -> Self {
        Self::from_code(locale).unwrap_or(Self::En)
    }

    /// Lowercase ISO 639-1 code for this locale.
    pub const fn code(self) -> &'static str {
        match self {
            Self::En => "en",
            Self::It => "it",
            Self::De => "de",
        }
    }

    /// English name of this language (e.g. `"Italian"`), used in LLM
    /// language hints and English-fallback UI.
    pub const fn english_name(self) -> &'static str {
        match self {
            Self::En => "English",
            Self::It => "Italian",
            Self::De => "German",
        }
    }

    /// Self-name of this language (e.g. `"Italiano"`), never translated.
    pub const fn native_name(self) -> &'static str {
        match self {
            Self::En => "English",
            Self::It => "Italiano",
            Self::De => "Deutsch",
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_roundtrips_through_from_code() {
        for &loc in SupportedLocale::ALL {
            assert_eq!(SupportedLocale::from_code(loc.code()), Some(loc));
            assert_eq!(SupportedLocale::resolve(loc.code()), loc);
        }
    }

    #[test]
    fn from_code_handles_case_and_region_subtags() {
        assert_eq!(SupportedLocale::from_code("en"), Some(SupportedLocale::En));
        assert_eq!(SupportedLocale::from_code("en-GB"), Some(SupportedLocale::En));
        assert_eq!(SupportedLocale::from_code("en_US"), Some(SupportedLocale::En));
        assert_eq!(SupportedLocale::from_code("EN"), Some(SupportedLocale::En));
        assert_eq!(SupportedLocale::from_code("it"), Some(SupportedLocale::It));
        assert_eq!(SupportedLocale::from_code("it-IT"), Some(SupportedLocale::It));
        assert_eq!(SupportedLocale::from_code("it_CH"), Some(SupportedLocale::It));
        assert_eq!(SupportedLocale::from_code("IT"), Some(SupportedLocale::It));
        assert_eq!(SupportedLocale::from_code("de"), Some(SupportedLocale::De));
        assert_eq!(SupportedLocale::from_code("de-DE"), Some(SupportedLocale::De));
        assert_eq!(SupportedLocale::from_code("de_AT"), Some(SupportedLocale::De));
        assert_eq!(SupportedLocale::from_code("DE"), Some(SupportedLocale::De));
    }

    #[test]
    fn unsupported_locales_return_none_and_resolve_to_english() {
        for tag in ["fr", "es", "ja", "zh-Hans", ""] {
            assert_eq!(SupportedLocale::from_code(tag), None, "{tag}");
            assert_eq!(
                SupportedLocale::resolve(tag),
                SupportedLocale::En,
                "{tag}"
            );
        }
    }

    #[test]
    fn display_names_and_codes() {
        assert_eq!(SupportedLocale::En.code(), "en");
        assert_eq!(SupportedLocale::En.english_name(), "English");
        assert_eq!(SupportedLocale::En.native_name(), "English");
        assert_eq!(SupportedLocale::It.code(), "it");
        assert_eq!(SupportedLocale::It.english_name(), "Italian");
        assert_eq!(SupportedLocale::It.native_name(), "Italiano");
        assert_eq!(SupportedLocale::De.code(), "de");
        assert_eq!(SupportedLocale::De.english_name(), "German");
        assert_eq!(SupportedLocale::De.native_name(), "Deutsch");
    }
}
