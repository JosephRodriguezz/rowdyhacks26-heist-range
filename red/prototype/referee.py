"""Independent re-verification of a vulnerability candidate -- a privileged,
separate role from Red's own attack dispatch, mirroring the Referee boundary
already documented in shared/contracts/README.md and Codex's own
IndependentReferee slice, not something invented fresh here.

Privileged means two things, neither of them "unlimited": the re-check never
shares Red's own RedBoard or ActionExecutor/NetworkScanExecutor instance (so it
never consumes Red's rate-limit counters, and RedBoard's documented "Red-only,
contains no referee records" boundary stays true), and the caller always
provides a genuinely fresh dispatch context rather than this module trying to
clone one by introspecting an existing executor. A fresh context is required
for a second, independent reason beyond privilege: RedBoard's own
action-fingerprint dedup would otherwise reject the exact replay as
`duplicate_test`, silently turning a real re-verification attempt into a false
`inconclusive`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Literal

from .vulnerability import VulnerabilityFinding

RefereeStatus = Literal["confirmed", "not_reproducible", "inconclusive"]


class RefereeError(ValueError):
    pass


@dataclass(frozen=True)
class RefereeVerdict:
    """Red's own candidate finding alongside the referee's independent
    reverification, and the combined status neither one states alone. Keeping
    both findings, not just the combined status, so the original evidence is
    never discarded even when the referee disagrees with it."""

    candidate: VulnerabilityFinding
    reverification: VulnerabilityFinding
    status: RefereeStatus


def reverify(
    candidate: VulnerabilityFinding,
    test_fn: Callable[..., VulnerabilityFinding],
    **kwargs: Any,
) -> RefereeVerdict:
    """Independently re-runs test_fn to confirm candidate.

    Only meaningful for a candidate already reported `vulnerable` -- there is
    nothing to reproduce for a negative or already-ambiguous finding, so this
    raises RefereeError for any other verdict rather than silently no-op.

    kwargs must supply a fresh dispatch context for test_fn: a new RedBoard and
    a new ActionExecutor (or NetworkScanExecutor, for the network-side test),
    and a fresh task_id where the test function takes one. Everything else test_fn
    needs to know WHAT to test (target_id, identity_ref, port, protected_path,
    payload, ...) is safe to pass through unchanged -- only WHO is dispatching
    needs to be fresh, never WHAT is being tested, or the referee would not be
    testing the same claim.

    One generic function works for every vulnerability-test function in this
    package because they all share the same shape:
    (*, <dispatch context>, target_id: str, ...) -> VulnerabilityFinding --
    the same uniformity delegation.py already relies on, not a coincidence.
    """
    if candidate.verdict != "vulnerable":
        raise RefereeError(
            f"reverify only applies to a 'vulnerable' candidate, got {candidate.verdict!r}"
        )
    reverification = test_fn(**kwargs)
    # A caller error (wrong test_fn/kwargs for this candidate), not a genuine
    # experimental ambiguity: "confirmed" must mean the same claim was
    # independently reproduced, never merely that some vulnerable verdict came
    # back from a function call. Fail loud here, the same way an unknown
    # identity_ref is a caller error elsewhere in this package, rather than
    # silently reporting agreement with a claim the referee never actually tested.
    if (reverification.target_id, reverification.vulnerability) != (candidate.target_id, candidate.vulnerability):
        raise RefereeError(
            "reverification does not match the candidate's claim: "
            f"candidate is {candidate.vulnerability!r} on {candidate.target_id!r}, "
            f"reverification is {reverification.vulnerability!r} on {reverification.target_id!r}"
        )
    if reverification.verdict == "vulnerable":
        status: RefereeStatus = "confirmed"
    elif reverification.verdict == "not_vulnerable":
        status = "not_reproducible"
    else:
        status = "inconclusive"
    return RefereeVerdict(candidate=candidate, reverification=reverification, status=status)
