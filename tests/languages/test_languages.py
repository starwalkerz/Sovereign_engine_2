import pytest

from sovereign.languages.detection import (
    HeuristicLanguageDetector,
    LanguageDetection,
    apply_language_preference,
)
from sovereign.languages.evaluation import (
    EvaluationResult,
    meets_routing_threshold,
    summarize_evaluations,
)
from sovereign.languages.metadata import (
    UnsupportedLanguageError,
    canonicalize_language,
    supported_languages,
)
from sovereign.languages.normalization import (
    normalize_text,
)
from sovereign.languages.profiles import LanguageTask


def test_supported_languages_are_stable():
    assert supported_languages() == (
        "fi-FI",
        "sv-SE",
        "en",
        "sw",
    )


@pytest.mark.parametrize(
    ("alias", "expected"),
    [
        ("fi", "fi-FI"),
        ("Finnish", "fi-FI"),
        ("suomi", "fi-FI"),
        ("sv", "sv-SE"),
        ("svenska", "sv-SE"),
        ("en-US", "en"),
        ("English", "en"),
        ("sw", "sw"),
        ("Kiswahili", "sw"),
        ("sw-KE", "sw"),
    ],
)
def test_language_aliases(alias, expected):
    assert canonicalize_language(alias) == expected


def test_unsupported_language_is_rejected():
    with pytest.raises(UnsupportedLanguageError):
        canonicalize_language("xx-XX")


def test_normalization_preserves_original_and_uses_nfc():
    original = "Cafe\u0301"
    result = normalize_text(original, "fi")

    assert result.original == original
    assert result.normalized == "Café"
    assert result.language == "fi-FI"


def test_normalization_does_not_apply_nfkc():
    original = "ＡＢＣ"
    result = normalize_text(original)

    assert result.normalized == original


def test_nul_character_is_rejected():
    with pytest.raises(ValueError):
        normalize_text("hello\x00world")


def test_heuristic_detector_returns_supported_language():
    detector = HeuristicLanguageDetector()

    result = detector.detect(
        "The customer needs help with the order and the delivery."
    )

    assert result.language == "en"
    assert result.method == "heuristic"


def test_heuristic_detector_does_not_guess_from_short_text():
    detector = HeuristicLanguageDetector()

    result = detector.detect("Hello")

    assert result.language is None


def test_explicit_language_preference_overrides_detection():
    detected = LanguageDetection(
        language="en",
        confidence=0.95,
        method="heuristic",
    )

    result = apply_language_preference(detected, "fi")

    assert result.language == "fi-FI"
    assert result.confidence == 1.0
    assert result.method == "explicit-preference"


def test_evaluation_summary_aggregates_results():
    results = [
        EvaluationResult(
            model_id="test-model",
            language="fi",
            task=LanguageTask.GENERATION,
            dataset_id="fi-customer-support",
            dataset_version="1",
            sample_count=20,
            score=0.8,
            evaluated_at="2026-11-30T12:00:00Z",
        ),
        EvaluationResult(
            model_id="test-model",
            language="fi-FI",
            task=LanguageTask.GENERATION,
            dataset_id="fi-customer-support",
            dataset_version="2",
            sample_count=30,
            score=0.9,
            evaluated_at="2026-11-30T12:00:00Z",
        ),
    ]

    summaries = summarize_evaluations(results)

    assert len(summaries) == 1
    assert summaries[0].language == "fi-FI"
    assert summaries[0].score == pytest.approx(0.85)
    assert summaries[0].sample_count == 50


def test_routing_threshold_requires_score_and_sample_count():
    result = EvaluationResult(
        model_id="test-model",
        language="sw",
        task=LanguageTask.UNDERSTANDING,
        dataset_id="swahili-test",
        dataset_version="1",
        sample_count=25,
        score=0.82,
        evaluated_at="2026-11-30T12:00:00Z",
    )

    summary = summarize_evaluations([result])[0]

    assert meets_routing_threshold(
        summary,
        minimum_score=0.8,
        minimum_samples=20,
    )

    assert not meets_routing_threshold(
        summary,
        minimum_score=0.9,
        minimum_samples=20,
    )

    assert not meets_routing_threshold(
        summary,
        minimum_score=0.8,
        minimum_samples=30,
    )