"""Independent re-verification (referee.py), proven against the real mock site
and real mock network host -- never against Diego's bank, never against any
third party.
"""

from __future__ import annotations

import unittest
from unittest.mock import patch

from red.prototype.actions import ActionExecutor, FixedTargetRegistry
from red.prototype.board import BudgetLedger, RedBoard
from red.prototype.domain import RunLimits
from red.prototype.engagement import EngagementRegistry, EngagementScope, SiteProfile
from red.prototype.lab import LabState
from red.prototype.mocknetwork import MockNetworkHost
from red.prototype.mocksite import MockSiteServer, MockSiteState
from red.prototype.network import NetworkScanExecutor, NetworkScope, NetworkTargetRegistry
from red.prototype.referee import RefereeError, reverify
from red.prototype.vulnerability import (
    VulnerabilityFinding,
    test_session_reuse_after_logout,
    test_unauthenticated_network_access,
)


class RefereeGuardTests(unittest.TestCase):
    """reverify()'s own input contract, independent of any real target."""

    def test_rejects_a_not_vulnerable_candidate(self) -> None:
        candidate = VulnerabilityFinding("x", "t", "not_vulnerable", "detail")
        with self.assertRaises(RefereeError):
            reverify(candidate, lambda **_: candidate)

    def test_rejects_an_inconclusive_candidate(self) -> None:
        candidate = VulnerabilityFinding("x", "t", "inconclusive", "detail")
        with self.assertRaises(RefereeError):
            reverify(candidate, lambda **_: candidate)

    def test_rejects_a_reverification_of_a_different_target(self) -> None:
        # Regression: confirming must mean the same claim was independently
        # reproduced, never merely that some vulnerable verdict came back from
        # whatever test_fn/kwargs the caller happened to pass.
        candidate = VulnerabilityFinding("session_reuse_after_logout", "acme-test-site", "vulnerable", "d")
        mismatched = VulnerabilityFinding("session_reuse_after_logout", "some-other-site", "vulnerable", "d")
        with self.assertRaises(RefereeError):
            reverify(candidate, lambda **_: mismatched)

    def test_rejects_a_reverification_of_a_different_vulnerability(self) -> None:
        candidate = VulnerabilityFinding("session_reuse_after_logout", "acme-test-site", "vulnerable", "d")
        mismatched = VulnerabilityFinding("unauthenticated_network_access", "acme-test-site", "vulnerable", "d")
        with self.assertRaises(RefereeError):
            reverify(candidate, lambda **_: mismatched)


class SessionReuseRefereeTests(unittest.TestCase):
    """Against the real mock site, mirroring SessionReuseVulnerabilityTests'
    fixtures exactly, since the referee re-runs the very same test function."""

    def setUp(self) -> None:
        self.mock_state = MockSiteState()
        self.mock_state.add_account("alice@example.com", "correct-horse")
        self.mocksite = MockSiteServer(self.mock_state).start()
        self.engagement_registry = EngagementRegistry()
        self.profile = SiteProfile(
            login_path="/login", login_method="POST", session_cookie_name="acme_session",
            logout_path="/logout", logout_method="POST",
            identities={"alice": {"email": "alice@example.com", "password": "correct-horse"}},
        )
        self.scope = EngagementScope(allowed_capabilities=frozenset({
            "request_api", "read_page", "start_account_session", "end_account_session",
        }))
        self.engagement = self.engagement_registry.register(
            "acme-test-site", self.mocksite.origin, self.scope, profile=self.profile,
        )
        self.mock_state.set_authorization_token("acme-test-site", self.engagement.verification_token)
        self.engagement_registry.verify("acme-test-site")
        self.state = LabState("clean")
        self.limits = RunLimits()
        self._executors: list[ActionExecutor] = []

    def tearDown(self) -> None:
        for executor in self._executors:
            executor.close()
        self.mocksite.close()
        self.state.close()

    def _fresh_context(self) -> dict:
        """A genuinely new board/executor/task -- never the candidate run's own,
        the exact discipline reverify()'s contract requires."""
        board = RedBoard()
        budget = BudgetLedger(self.limits)
        executor = ActionExecutor(
            registry=FixedTargetRegistry("http://127.0.0.1:1"), state=self.state, limits=self.limits,
            budget=budget, board=board, engagement_registry=self.engagement_registry,
        )
        self._executors.append(executor)
        task = board.add_task("scout", "referee re-verification")
        board.claim_task(task.task_id, "referee-test")
        return {"executor": executor, "board": board, "task_id": task.task_id}

    def _candidate(self) -> VulnerabilityFinding:
        context = self._fresh_context()
        return test_session_reuse_after_logout(
            target_id="acme-test-site", identity_ref="alice", **context,
        )

    def test_a_reproducible_vulnerability_is_confirmed(self) -> None:
        self.mock_state.session_fixation_vulnerable = True
        candidate = self._candidate()
        self.assertEqual(candidate.verdict, "vulnerable")
        verdict = reverify(
            candidate, test_session_reuse_after_logout,
            target_id="acme-test-site", identity_ref="alice", **self._fresh_context(),
        )
        self.assertEqual(verdict.status, "confirmed")
        self.assertEqual(verdict.reverification.verdict, "vulnerable")
        self.assertIs(verdict.candidate, candidate)

    def test_a_flaw_fixed_between_runs_is_not_reproducible(self) -> None:
        self.mock_state.session_fixation_vulnerable = True
        candidate = self._candidate()
        self.mock_state.session_fixation_vulnerable = False  # fixed before the referee re-checks
        verdict = reverify(
            candidate, test_session_reuse_after_logout,
            target_id="acme-test-site", identity_ref="alice", **self._fresh_context(),
        )
        self.assertEqual(verdict.status, "not_reproducible")
        self.assertEqual(verdict.reverification.verdict, "not_vulnerable")

    def test_an_ambiguous_reverification_stays_inconclusive_not_confirmed(self) -> None:
        # White-box: forces the referee's own re-run to hit the inconclusive
        # branch (a failed logout), proving a referee that can't confirm never
        # silently inherits the candidate's own "vulnerable" verdict.
        self.mock_state.session_fixation_vulnerable = True
        candidate = self._candidate()
        context = self._fresh_context()
        real_execute = context["executor"].execute

        def flaky_execute(proposal, **kwargs):
            if proposal.capability == "end_account_session":
                result = real_execute(proposal, **kwargs)
                object.__setattr__(result.evidence, "status", 500)
                return result
            return real_execute(proposal, **kwargs)

        with patch.object(context["executor"], "execute", side_effect=flaky_execute):
            verdict = reverify(
                candidate, test_session_reuse_after_logout,
                target_id="acme-test-site", identity_ref="alice", **context,
            )
        self.assertEqual(verdict.status, "inconclusive")
        self.assertEqual(verdict.reverification.verdict, "inconclusive")

    def test_reusing_the_candidates_own_board_would_silently_break_reverification(self) -> None:
        # Documents *why* a fresh context is mandatory, rather than asserting it
        # by convention alone: reusing the candidate run's own board/executor
        # makes the exact-replay login attempt collide with RedBoard's own
        # action-fingerprint dedup, turning a real re-verification into a false
        # "inconclusive" -- never a silently wrong "confirmed".
        self.mock_state.session_fixation_vulnerable = True
        context = self._fresh_context()
        candidate = test_session_reuse_after_logout(
            target_id="acme-test-site", identity_ref="alice", **context,
        )
        self.assertEqual(candidate.verdict, "vulnerable")
        verdict = reverify(
            candidate, test_session_reuse_after_logout,
            target_id="acme-test-site", identity_ref="alice", **context,  # same context -- the mistake
        )
        self.assertEqual(verdict.status, "inconclusive")
        self.assertIn("login did not succeed", verdict.reverification.detail)

    def test_the_referees_fresh_executor_never_shares_the_candidate_runs_rate_limit_state(self) -> None:
        candidate_context = self._fresh_context()
        candidate_context["executor"]._admit_engagement_request("acme-test-site", self.scope)
        candidate_context["executor"]._admit_engagement_request("acme-test-site", self.scope)
        self.assertEqual(
            len(candidate_context["executor"]._engagement_request_times.get("acme-test-site", [])), 2,
        )
        referee_context = self._fresh_context()
        self.assertEqual(
            referee_context["executor"]._engagement_request_times.get("acme-test-site", []), [],
        )


class NetworkAccessRefereeTests(unittest.TestCase):
    """Against the real mock network host, mirroring
    UnauthenticatedNetworkAccessVulnerabilityTests' fixtures."""

    def setUp(self) -> None:
        self.verify_site_state = MockSiteState()
        self.verify_site = MockSiteServer(self.verify_site_state).start()
        self.net_host = MockNetworkHost()
        self.net_host.__enter__()
        verify_host, verify_port = self.verify_site.httpd.server_address[:2]
        self.vulnerable_port = self.net_host.open_authenticated_port(
            port=28_795, token="supersecret", vulnerable=True,
        )
        self.registry = NetworkTargetRegistry()
        self.scope = NetworkScope(min_port=28_780, max_port=28_800, scan_timeout_seconds=1.0)
        target = self.registry.register("acme-network", verify_host, self.scope, verification_port=verify_port)
        self.verify_site_state.set_authorization_token("acme-network", target.verification_token)
        self.registry.verify("acme-network")

    def tearDown(self) -> None:
        self.verify_site.close()
        self.net_host.close()

    def _fresh_context(self) -> dict:
        return {"network_executor": NetworkScanExecutor(registry=self.registry), "board": RedBoard()}

    def test_a_reproducible_missing_auth_flaw_is_confirmed(self) -> None:
        candidate = test_unauthenticated_network_access(
            target_id="acme-network", port=self.vulnerable_port, **self._fresh_context(),
        )
        self.assertEqual(candidate.verdict, "vulnerable")
        verdict = reverify(
            candidate, test_unauthenticated_network_access,
            target_id="acme-network", port=self.vulnerable_port, **self._fresh_context(),
        )
        self.assertEqual(verdict.status, "confirmed")

    def test_a_patched_port_is_not_reproducible(self) -> None:
        candidate = test_unauthenticated_network_access(
            target_id="acme-network", port=self.vulnerable_port, **self._fresh_context(),
        )
        self.net_host.set_port_vulnerable(self.vulnerable_port, False)  # patched before the referee re-checks
        verdict = reverify(
            candidate, test_unauthenticated_network_access,
            target_id="acme-network", port=self.vulnerable_port, **self._fresh_context(),
        )
        self.assertEqual(verdict.status, "not_reproducible")
        self.assertEqual(verdict.reverification.verdict, "not_vulnerable")


if __name__ == "__main__":
    unittest.main()
