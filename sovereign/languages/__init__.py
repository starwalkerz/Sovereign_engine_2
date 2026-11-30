"""Multilingual input, evaluation, and terminology infrastructure."""

from sovereign.languages.detection import (
    HeuristicLanguageDetector,
    LanguageAlternative,
    LanguageDetection,
    LanguageDetector,
    apply_language_preference,
)
from sovereign.languages.evaluation import (
    EvaluationResult,
    EvaluationSummary,
    meets_routing_threshold,
    summarize_evaluations,
)
from sovereign.languages.metadata import (
    LANGUAGES,
    LanguageProfile,
    UnsupportedLanguageError,
    canonicalize_language,
    get_language,
    supported_languages,
)
from sovereign.languages.normalization import (
    NormalizedText,
    TextNormalizationError,
    normalize_text,
)
from sovereign.languages.profiles import (
    LanguageCapability,
    LanguageTask,
    ModelLanguageProfile,
    ModelProfileRegistry,
)
from sovereign.languages.terminology import (
    Term,
    TerminologyRegistry,
)

__all__ = [
    "EvaluationResult",
    "EvaluationSummary",
    "HeuristicLanguageDetector",
    "LANGUAGES",
    "LanguageAlternative",
    "LanguageCapability",
    "LanguageDetection",
    "LanguageDetector",
    "LanguageProfile",
    "LanguageTask",
    "ModelLanguageProfile",
    "ModelProfileRegistry",
    "NormalizedText",
    "Term",
    "TerminologyRegistry",
    "TextNormalizationError",
    "UnsupportedLanguageError",
    "apply_language_preference",
    "canonicalize_language",
    "get_language",
    "meets_routing_threshold",
    "normalize_text",
    "supported_languages",
    "summarize_evaluations",
]