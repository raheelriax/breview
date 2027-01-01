"""Why something did not work, in the few words the app knows."""

import re

KINDS = (("signed_out", r"not logged in|log ?in again|/login|sign in|signed out|unauthori[sz]ed|invalid api key|authentication|\b401\b"),
         ("limit", r"\b(usage|rate|session|weekly|hourly|daily|spend\w*)[ _-]limit|limit (reached|exceeded)|hit your limit|quota|too many requests|\b429\b"),
         ("closed", r"stopped before finishing|stopped without an answer|was killed|exit code"),
         ("told", r"is not installed|Choose an? |expected form|files reviewed|Skill not found|Too broad"),
         ("gone", r"\b404\b|not found|could not resolve to a"))


def why(error: Exception) -> str:
    """signed_out, limit, closed, gone, told when BReview's own text says what to do, or nothing when it is not known."""
    return next((kind for kind, words in KINDS if re.search(words, str(error), re.I)), "")
