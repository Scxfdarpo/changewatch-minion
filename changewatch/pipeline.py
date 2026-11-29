"""ChangeWatch pipeline: collect -> delegate -> compose -> gated publish.

Stage map (each stage names the OpenMinion building block it exercises):

0. collect   deterministic git tools (no model) — facts first
1. ground    coordinator Agent, tools + forced_tools, named session
2. delegate  one bounded subagent() per file cluster, output_type-validated
3. compose   coordinator Agent with output_type=ReportIntro, same session;
             the previous run's profile is loaded from disk and passed in
             explicitly (session recall proved unreliable — FINDINGS.md F5)
4. publish   Handoff to a separate publisher Agent, gated by an
             approval_callback; only the publisher holds the WRITE tool
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openminion import (
    Agent,
    AgentOutputValidationError,
    Handoff,
    ProviderError,
    TurnTimeoutError,
    subagent,
)

from .clustering import cluster_files
from .gittools import (
    collect_change_facts,
    get_change_summary,
    get_file_diff,
    set_tool_context,
)
from .models import ChangeWatchReport, FileClusterReview, ReportIntro
from .publish import stage_output_path, write_report
from .report import render_report

COORDINATOR_INSTRUCTIONS = (
    "You are ChangeWatch, a change-impact analyst. You only state facts that "
    "come from the git tools or from reviewer results given to you. You never "
    "invent diff content, file names, or test results."
)

REVIEWER_INSTRUCTIONS = (
    "You are a bounded code reviewer for one cluster of changed files. Read "
    "the diff you are given and return the structured review exactly in the "
    "requested JSON shape. Judge risk by behaviour change: public API or "
    "data-format changes, deletions, and missing tests raise risk; docs and "
    "test-only changes lower it."
)

PUBLISHER_INSTRUCTIONS = (
    "You are the ChangeWatch publisher. When you receive a completed report "
    "through a handoff, call the write_report tool with the exact report "
    "text as the content argument, then reply with the tool's result. Never "
    "edit the report."
)

TRANSFER_TOOL = "transfer_to_publisher"
SUBAGENT_TIMEOUT_SECONDS = 900
RUN_TIMEOUT_SECONDS = 1200


@dataclass
class RunLog:
    path: Path
    lines: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    stage_seconds: dict[str, float] = field(default_factory=dict)

    def log(self, message: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        line = f"[{stamp}] {message}"
        self.lines.append(line)
        print(line, flush=True)

    def error(self, stage: str, exc: BaseException) -> None:
        entry = f"{stage}: {type(exc).__name__}: {exc}"
        self.errors.append(entry)
        self.log(f"ERROR {entry}")

    def flush(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("\n".join(self.lines) + "\n", encoding="utf-8")


def _doctor_summary(venv_openminion: str | None) -> str:
    """First line of `openminion doctor` output, for the report header."""
    exe = venv_openminion or "openminion"
    try:
        proc = subprocess.run(
            [exe, "doctor"],
            capture_output=True,
            text=True,
            timeout=120,
        )
        lines = (proc.stdout or "").splitlines()
        for line in lines:
            if line.startswith("doctor:"):
                return line.strip()
        return f"doctor summary line not found (rc={proc.returncode})"
    except Exception as exc:  # diagnostics must never kill a run
        return f"doctor unavailable: {type(exc).__name__}: {exc}"


def _approval_callback(allow: bool, log: RunLog):
    """Gate the handoff (and only the handoff) to the publisher.

    The publisher's own write_report call is its job, so it is allowed and
    logged; anything else unexpected is denied.
    """
    consumed = False

    def decide(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        nonlocal consumed
        if tool_name == "write_report":
            log.log(f"approval: publisher write_report call observed ({approval_id})")
            return True
        if tool_name != TRANSFER_TOOL:
            log.log(f"approval: DENY unexpected tool {tool_name} ({approval_id})")
            return False
        if not allow:
            log.log(f"approval: DENY handoff to publisher ({approval_id})")
            return False
        if consumed:
            log.log(f"approval: DENY second handoff, allowance used ({approval_id})")
            return False
        consumed = True
        log.log(f"approval: ALLOW handoff to publisher ({approval_id})")
        return True

    return decide


def run_changewatch(
    repo: str,
    range_spec: str,
    out_path: str,
    *,
    approve_writes: bool,
    demo_gate: bool = False,
    model: str | None = None,
    provider_label: str = "ollama / qwen2.5:1.5b",
    openminion_exe: str | None = None,
    log_path: str | None = None,
) -> dict[str, Any]:
    """Run the full pipeline. Returns a summary dict; raises on hard failure."""
    started = time.time()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    log = RunLog(path=Path(log_path or f"runs/run-{stamp}.log"))
    summary: dict[str, Any] = {"published": False, "log": str(log.path)}

    # -- stage 0: deterministic collection ----------------------------------
    t0 = time.time()
    facts = collect_change_facts(repo, range_spec)
    set_tool_context(facts.repo, range_spec)
    clusters = cluster_files(facts)
    log.stage_seconds["collect"] = time.time() - t0
    log.log(
        f"collect: repo={facts.repo_name} range={range_spec} "
        f"commits={len(facts.commits)} files={len(facts.files)} "
        f"clusters={[c.name for c in clusters]}"
    )
    session_id = f"changewatch-{facts.repo_name}"
    summary["session_id"] = session_id
    summary["facts"] = facts.model_dump()

    header = [
        f"openminion doctor: {_doctor_summary(openminion_exe)}",
        f"provider/model: {provider_label}",
        f"session: {session_id}",
        f"range: {range_spec} on {facts.repo}",
    ]

    reviews: list[FileClusterReview] = []
    review_failures: list[str] = []

    with Agent(
        name="publisher",
        instructions=PUBLISHER_INSTRUCTIONS,
        tools=[write_report],
        model=model,
    ) as publisher:
        # -- stage 1: grounding ---------------------------------------------
        t0 = time.time()
        with Agent(
            name="coordinator",
            instructions=COORDINATOR_INSTRUCTIONS,
            tools=[get_change_summary, get_file_diff],
            forced_tools=["get_change_summary"],
            session_id=session_id,
            model=model,
        ) as coordinator:
            try:
                ground = coordinator.run(
                    f"Repository {facts.repo_name}, change range {range_spec}. "
                    "Call get_change_summary first, then reply with a short "
                    "overview of the change set in at most three sentences.",
                    timeout_seconds=RUN_TIMEOUT_SECONDS,
                )
                log.log(f"ground: {ground.text.strip()[:300]}")
                if ground.stats:
                    log.log(f"ground stats: {json.dumps(ground.stats)[:300]}")
            except (ProviderError, TurnTimeoutError) as exc:
                log.error("ground", exc)
                raise
            log.stage_seconds["ground"] = time.time() - t0

            # -- stage 2: delegated cluster reviews --------------------------
            t0 = time.time()
            for cluster in clusters:
                reviewer = subagent(
                    coordinator,
                    name=f"reviewer-{cluster.name}",
                    instructions=REVIEWER_INSTRUCTIONS,
                    tools=[],
                    output_type=FileClusterReview,
                    timeout_seconds=SUBAGENT_TIMEOUT_SECONDS,
                )
                prompt = (
                    f"Cluster: {cluster.name}\n"
                    f"Files: {', '.join(cluster.files)}\n\n"
                    f"Diff:\n{cluster.diff}\n\n"
                    "Return the JSON review. Use the exact cluster name. "
                    "tests_touched lists test files inside this cluster; "
                    "tests_missing lists behaviour changes that have no "
                    "matching test change in this cluster."
                )
                review: FileClusterReview | None = None
                for attempt in (1, 2):
                    try:
                        result = reviewer.run(prompt)
                        review = result.output
                        break
                    except AgentOutputValidationError as exc:
                        log.error(f"review[{cluster.name}] attempt {attempt}", exc)
                        prompt += (
                            "\n\nYour previous answer failed validation. "
                            "Reply with only the JSON object, no prose."
                        )
                    except (ProviderError, TurnTimeoutError) as exc:
                        log.error(f"review[{cluster.name}] attempt {attempt}", exc)
                        break
                if review is None:
                    review_failures.append(
                        f"cluster {cluster.name}: reviewer produced no valid "
                        "review after retries"
                    )
                else:
                    reviews.append(review)
                    log.log(
                        f"review[{cluster.name}]: risk={review.risk_level} "
                        f"summary={review.summary[:120]}"
                    )
            log.stage_seconds["delegate"] = time.time() - t0

        # -- stage 3: compose -------------------------------------------------
        # Cross-run memory is carried explicitly: our session-recall probe
        # (FINDINGS.md F5) showed a same-session recall in a new process
        # confabulating despite the fact sitting in the persisted
        # transcript, so the previous run's structured profile is loaded
        # from disk and handed to the composer as data.
        t0 = time.time()
        profile_path = Path(f"runs/profiles/{facts.repo_name}.json")
        previous_profile = ""
        if profile_path.exists():
            previous_profile = profile_path.read_text(encoding="utf-8")
            log.log(f"compose: previous profile loaded from {profile_path}")
        with Agent(
            name="coordinator",
            instructions=COORDINATOR_INSTRUCTIONS,
            tools=[],
            output_type=ReportIntro,
            session_id=session_id,
            model=model,
        ) as composer:
            reviews_json = json.dumps(
                [r.model_dump() for r in reviews], indent=1
            )
            delta_instruction = (
                "This is the first ChangeWatch run for this repository: "
                "leave delta_since_last_run empty."
                if not previous_profile
                else "The previous ChangeWatch profile for this repository "
                f"is:\n{previous_profile}\nSet delta_since_last_run to a "
                "short paragraph on what is different this time (new risk "
                "areas, resolved concerns, risk trend)."
            )
            try:
                composed = composer.run(
                    f"ChangeWatch run for {facts.repo_name} {range_spec}. "
                    f"Reviewer results:\n{reviews_json}\n\n"
                    f"{delta_instruction} "
                    "Return the JSON intro: headline, overall_risk, "
                    "delta_since_last_run, recommendations.",
                    timeout_seconds=RUN_TIMEOUT_SECONDS,
                )
                intro = composed.output
            except (
                AgentOutputValidationError,
                ProviderError,
                TurnTimeoutError,
            ) as exc:
                log.error("compose", exc)
                raise
        log.stage_seconds["compose"] = time.time() - t0
        profile_path.parent.mkdir(parents=True, exist_ok=True)
        profile_path.write_text(
            json.dumps(
                {
                    "repo_name": facts.repo_name,
                    "range": range_spec,
                    "headline": intro.headline,
                    "overall_risk": intro.overall_risk,
                    "clusters": [
                        {"cluster": r.cluster, "risk_level": r.risk_level,
                         "summary": r.summary}
                        for r in reviews
                    ],
                },
                indent=1,
            ),
            encoding="utf-8",
        )
        log.log(f"compose: profile saved to {profile_path}")
        log.log(
            f"compose: risk={intro.overall_risk} headline={intro.headline[:120]} "
            f"delta={'yes' if intro.delta_since_last_run else 'no'}"
        )

        report = ChangeWatchReport(
            repo_name=facts.repo_name,
            range=range_spec,
            headline=intro.headline,
            overall_risk=intro.overall_risk,
            delta_since_last_run=intro.delta_since_last_run,
            cluster_reviews=reviews,
            recommendations=intro.recommendations,
        )
        header.append(f"stage seconds: {json.dumps(log.stage_seconds)}")
        header.append(f"typed errors: {log.errors or 'none'}")
        markdown = render_report(report, facts, header, review_failures)
        summary["report"] = report.model_dump()
        summary["markdown_sha256"] = hashlib.sha256(
            markdown.encode("utf-8")
        ).hexdigest()

        # -- stage 4: gated publish via handoff -------------------------------
        stage_output_path(out_path)
        attempts = [False, True] if demo_gate else [approve_writes]
        for allow in attempts:
            t0 = time.time()
            with Agent(
                name="coordinator",
                instructions=COORDINATOR_INSTRUCTIONS,
                tools=[],
                handoffs=[Handoff(target=publisher)],
                forced_tools=[TRANSFER_TOOL],
                session_id=session_id,
                model=model,
            ) as delegator:
                result = delegator.run(
                    "Publish the completed ChangeWatch report. Hand off to "
                    f"the publisher with this exact report text:\n\n{markdown}",
                    approval_callback=_approval_callback(allow, log),
                    timeout_seconds=RUN_TIMEOUT_SECONDS,
                )
            log.stage_seconds[f"publish(allow={allow})"] = time.time() - t0
            kind = result.metadata.get("respond_kind")
            log.log(
                f"publish(allow={allow}): respond_kind={kind} "
                f"text={result.text.strip()[:200]}"
            )
            written = Path(out_path)
            if written.exists():
                disk = written.read_text(encoding="utf-8")
                summary["published"] = True
                summary["published_exact_match"] = disk == markdown
                log.log(
                    f"publish: file present, exact_match={disk == markdown} "
                    f"chars={len(disk)}"
                )
                break
            log.log("publish: no file written (handoff denied or paused)")

    summary["seconds"] = round(time.time() - started, 1)
    summary["errors"] = log.errors
    log.log(f"done in {summary['seconds']}s published={summary['published']}")
    log.flush()
    return summary
