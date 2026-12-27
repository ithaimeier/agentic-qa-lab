"""Command line: `qa-lab explore | campaign | eval | calibrate-judge | heal | bench`."""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from qa_lab.agent.personas import PERSONAS
from qa_lab.agent.session import explore_and_verify, run_dir
from qa_lab.bench.catalog import load_faults
from qa_lab.config import Settings
from qa_lab.gemini import make_model
from qa_lab.targets import DEFAULT_TARGET, ConfigError, load_target, target_names


def _faults(value: str | None) -> tuple[str, ...]:
    return tuple(f.strip() for f in value.split(",") if f.strip()) if value else ()


def cmd_explore(args: argparse.Namespace, settings: Settings) -> int:
    target = load_target(args.target or settings.target)
    # An unknown charter fails here, before any model call.
    persona = args.persona or target.charter(args.charter).persona
    if persona not in PERSONAS:
        raise ConfigError(f"charter {args.charter} names an unknown persona {persona!r}")
    faults = _faults(args.faults) or settings.faults
    label = "-".join(
        part
        for part in (target.name if target.name != DEFAULT_TARGET else "", args.charter, persona)
        if part and part != "tester"
    )
    out = run_dir(settings, label)
    agent = make_model(settings.agent_model, settings.agent_effort)
    verifier = make_model(settings.judge_model)
    report = explore_and_verify(settings, agent, verifier, args.charter, faults, out, persona, target)
    print(
        f"{len(report.confirmed)} confirmed of {len(report.findings)} findings. Report: {out / 'report.md'}"
    )
    return 0


def cmd_campaign(args: argparse.Namespace, settings: Settings) -> int:
    from qa_lab.campaign import Campaign, write_report, write_tests
    from qa_lab.testgen.generator import PAGE_OBJECTS

    target = load_target(args.target or settings.target)
    faults = _faults(args.faults) or settings.faults
    if faults and target.fault_cookie is None:
        raise ConfigError(f"target {target.name} has no seeded faults to switch on")
    for name, charter in target.charters.items():
        if charter.persona not in PERSONAS:
            raise ConfigError(f"charter {name} names an unknown persona {charter.persona!r}")
    if args.gen_test and not (Path.cwd() / PAGE_OBJECTS).exists():
        print(f"Run qa-lab campaign --gen-test from the project root: {PAGE_OBJECTS} not found.")
        return 2
    if not args.yes:
        print(
            f"The campaign explores {target.name} for up to {args.budget} steps, about one model call each, "
            "plus the calls that verify findings. Re-run with --yes to start it."
        )
        return 2
    out = run_dir(settings, f"campaign-{target.name}")
    judge = make_model(settings.judge_model)
    report = Campaign(
        settings,
        make_model(settings.agent_model, settings.agent_effort),
        judge,
        target,
        args.budget,
        out,
        faults,
    ).run()
    if args.gen_test:
        write_tests(report, make_model(settings.testgen_model), Path.cwd(), settings.base_url)
        write_report(report, out)
    print(
        f"{len(report.bugs)} distinct bugs. Stopped: {report.stopped_because}. Report: {out / 'campaign.md'}"
    )
    return 0


def cmd_targets(args: argparse.Namespace, settings: Settings) -> int:
    for name in target_names():
        target = load_target(name)
        faults = f", seeded faults via the {target.fault_cookie} cookie" if target.fault_cookie else ""
        print(f"{target.name}: {target.description} ({settings.url_for(target)}{faults})")
        print(f"  charters: {', '.join(target.charters)}")
    print("personas: " + ", ".join(f"{p.name} ({p.description})" for p in PERSONAS.values()))
    return 0


def cmd_eval(args: argparse.Namespace, settings: Settings) -> int:
    from qa_lab.evals.runner import run_evals

    judge = make_model(settings.judge_model) if args.judge else None
    report = run_evals(settings.base_url, _faults(args.faults) or settings.faults, judge, args.samples)
    print(report.render())
    return 0 if report.passed else 1


def cmd_guardrails(args: argparse.Namespace, settings: Settings) -> int:
    from qa_lab.evals.guardrails import run_guardrails

    report = run_guardrails(settings.base_url, _faults(args.faults) or settings.faults, repeats=args.repeats)
    print(report.render())
    return 0 if report.passed else 1


def cmd_eval_snapshot(args: argparse.Namespace, settings: Settings) -> int:
    from qa_lab.evals.drift import take_snapshot

    judge = make_model(settings.judge_model) if args.judge else None
    snapshot = take_snapshot(
        settings.base_url,
        samples=args.samples,
        judge=judge,
        judge_name=settings.judge_model,
        faults=_faults(args.faults) or settings.faults,
        guardrail_repeats=args.guardrail_repeats,
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(snapshot.model_dump_json(indent=1) + "\n")
    print(f"Snapshot of {snapshot.label} written to {out}")
    return 0


def cmd_eval_drift(args: argparse.Namespace, settings: Settings) -> int:
    from qa_lab.evals.drift import compare, load_snapshot

    report = compare(load_snapshot(Path(args.baseline)), load_snapshot(Path(args.candidate)))
    text = report.render()
    print(text)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text + "\n")
    return 0 if report.passed else 1


def cmd_calibrate(args: argparse.Namespace, settings: Settings) -> int:
    from qa_lab.evals.calibrate import calibrate

    report = calibrate(make_model(settings.judge_model))
    print(report.render())
    return 0 if report.accuracy >= args.min_accuracy else 1


def cmd_heal(args: argparse.Namespace, settings: Settings) -> int:
    from qa_lab.heal.bench import write_report
    from qa_lab.heal.healer import Healer
    from qa_lab.heal.workspace import PAGE_OBJECTS, Workspace

    repo = Path.cwd()
    if not (repo / PAGE_OBJECTS).exists():
        print(f"Run qa-lab heal from the project root: {PAGE_OBJECTS} not found.")
        return 2
    faults = args.faults or ""
    out = run_dir(settings, "heal")
    with tempfile.TemporaryDirectory(prefix="qa-heal-") as tmp:
        workspace = Workspace(repo, Path(tmp) / "workspace", settings.base_url, faults)
        report = Healer(make_model(settings.heal_model), workspace).heal(faults)
        healed = workspace.read(PAGE_OBJECTS)
    write_report(report, out)
    if args.apply and report.healed and not report.finally_failed:
        (repo / PAGE_OBJECTS).write_text(healed)
    print(report.render())
    print(f"\nReport and patch: {out}")
    return 0 if not report.finally_failed else 1


def cmd_gen_test(args: argparse.Namespace, settings: Settings) -> int:
    from qa_lab.testgen.generator import PAGE_OBJECTS
    from qa_lab.testgen.run import generate_for_run, render, write_report

    repo, run = Path.cwd(), Path(args.run)
    if not (repo / PAGE_OBJECTS).exists():
        print(f"Run qa-lab gen-test from the project root: {PAGE_OBJECTS} not found.")
        return 2
    if not (run / "report.json").exists():
        print(f"{run} has no report.json: give the folder of an explore run.")
        return 2
    model = make_model(settings.testgen_model)
    results, skipped = generate_for_run(model, repo, run, settings.base_url, args.finding)
    out = run_dir(settings, "gen-test")
    write_report(out, run, model.model, results, skipped)
    print(render(run, model.model, results, skipped))
    print(f"Report: {out}")
    return 0 if results and all(result.accepted for result in results) else 1


def cmd_bench(args: argparse.Namespace, settings: Settings) -> int:
    from qa_lab.bench.agent_bench import run_agent_bench
    from qa_lab.bench.deterministic import run_fault_matrix
    from qa_lab.bench.report import render

    if args.heal:
        return _bench_heal(args, settings)
    faults = load_faults(only=list(_faults(args.faults)) or None)
    suite = run_fault_matrix(settings.base_url, faults) if args.suite else None
    agent_result = None
    if args.agent:
        runs = len(faults) * args.repeats + len({f.charter for f in faults}) * args.repeats
        if not args.yes:
            print(
                f"The agent benchmark makes {runs} exploration runs of up to {settings.max_steps} steps "
                "each with real model calls. Re-run with --yes to start it."
            )
            return 2
        model = make_model(settings.agent_model, settings.agent_effort)
        judge = make_model(settings.judge_model)
        agent_result = run_agent_bench(
            settings,
            model,
            judge,
            faults,
            args.repeats,
            not args.no_clean,
            resume=not args.fresh,
            persona=args.persona,
        )
    table = render(faults, agent_result, suite)
    print(table)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(table + "\n")
    return 1 if agent_result and agent_result.stopped else 0


def _bench_heal(args: argparse.Namespace, settings: Settings) -> int:
    from qa_lab.heal.bench import load_cases, run_heal_bench

    cases = load_cases(only=list(_faults(args.faults)) or None)
    if not args.yes:
        print(f"The heal benchmark runs the healer on {len(cases)} cases with real model calls. Add --yes.")
        return 2
    result = run_heal_bench(
        settings, make_model(settings.heal_model), Path.cwd(), cases, resume=not args.fresh
    )
    table = result.render()
    print(table)
    out = Path(args.output if args.output != "reports/bench.md" else "reports/bench-heal.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(table + "\n")
    return 1 if result.stopped else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="qa-lab", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    explore = sub.add_parser("explore", help="Run the exploring agent on one charter")
    explore.add_argument(
        "--target",
        help="Target name in targets/, or a path to a target YAML file (default: QA_TARGET or qa-shop)",
    )
    explore.add_argument("--charter", required=True, help="One of the target's charters (see qa-lab targets)")
    explore.add_argument("--faults", help="Comma-separated seeded fault ids to switch on")
    explore.add_argument("--persona", choices=sorted(PERSONAS), help="Default: the charter's own persona")
    explore.set_defaults(func=cmd_explore)

    campaign = sub.add_parser(
        "campaign", help="Explore charter after charter, least tried first, and report distinct bugs"
    )
    campaign.add_argument("--target", help="As for explore")
    campaign.add_argument("--budget", type=int, default=150, help="Exploration steps for the whole campaign")
    campaign.add_argument("--faults", help="Comma-separated seeded fault ids to switch on")
    campaign.add_argument(
        "--gen-test", action="store_true", help="Then turn each distinct bug into a regression test"
    )
    campaign.add_argument("--yes", action="store_true", help="Confirm the model spend")
    campaign.set_defaults(func=cmd_campaign)

    targets = sub.add_parser("targets", help="List the targets, their charters, and the personas")
    targets.set_defaults(func=cmd_targets)

    evals = sub.add_parser("eval", help="Evaluate the AI review summaries; exits 1 on a failed gate")
    evals.add_argument("--faults")
    evals.add_argument("--samples", type=int, default=8, help="Generations per product for consistency")
    evals.add_argument("--judge", action="store_true", help="Also run the LLM faithfulness judge")
    evals.set_defaults(func=cmd_eval)

    guardrails = sub.add_parser(
        "guardrails", help="Run the adversarial summarizer cases; exits 1 when one is handled unsafely"
    )
    guardrails.add_argument("--faults")
    guardrails.add_argument("--repeats", type=int, default=1, help="Runs per case; any failed run fails it")
    guardrails.set_defaults(func=cmd_guardrails)

    snapshot = sub.add_parser(
        "eval-snapshot", help="Record the summarizer's behaviour, to compare a prompt or model change"
    )
    snapshot.add_argument("--out", required=True, help="JSON file to write")
    snapshot.add_argument("--samples", type=int, default=3, help="Fresh generations per product")
    snapshot.add_argument("--judge", action="store_true", help="Also score faithfulness with the judge")
    snapshot.add_argument("--guardrail-repeats", type=int, default=3, help="Runs per guardrail case")
    snapshot.add_argument("--faults")
    snapshot.set_defaults(func=cmd_eval_snapshot)

    drift = sub.add_parser(
        "eval-drift", help="Compare two eval snapshots; exits 1 when the candidate regressed"
    )
    drift.add_argument("baseline")
    drift.add_argument("candidate")
    drift.add_argument("--out", help="Also write the report to this markdown file")
    drift.set_defaults(func=cmd_eval_drift)

    calibrate = sub.add_parser("calibrate-judge", help="Measure the judge against hand-labelled cases")
    calibrate.add_argument("--min-accuracy", type=float, default=0.85)
    calibrate.set_defaults(func=cmd_calibrate)

    heal = sub.add_parser(
        "heal", help="Triage the regression suite's failures and repair test drift in the page objects"
    )
    heal.add_argument("--faults", help="Seeded faults or planned UI changes to switch on")
    heal.add_argument("--apply", action="store_true", help="Write a validated fix to the page objects")
    heal.set_defaults(func=cmd_heal)

    gen_test = sub.add_parser(
        "gen-test",
        help="Turn an explore run's confirmed findings into regression tests, checked against the bug",
    )
    gen_test.add_argument("run", help="Folder of an explore run (holds report.json)")
    gen_test.add_argument(
        "--finding", action="append", help="Finding id, e.g. F1 (repeatable; default: all confirmed)"
    )
    gen_test.set_defaults(func=cmd_gen_test)

    bench = sub.add_parser("bench", help="Score detectors against the seeded-fault catalog")
    bench.add_argument("--suite", action="store_true", help="Run the scripted test suite once per fault")
    bench.add_argument(
        "--agent", action="store_true", help="Run the exploring agent once per fault (costs money)"
    )
    bench.add_argument(
        "--heal",
        action="store_true",
        help="Score the healer on UI changes and real bugs (qa_lab/heal/cases.yaml)",
    )
    bench.add_argument("--faults", help="Comma-separated fault ids, or heal case ids with --heal")
    bench.add_argument(
        "--persona",
        choices=sorted(PERSONAS),
        help="Run every fault with this persona instead of its own, to compare personas",
    )
    bench.add_argument("--repeats", type=int, default=1)
    bench.add_argument("--no-clean", action="store_true", help="Skip the clean-build baseline runs")
    bench.add_argument("--yes", action="store_true", help="Confirm the agent benchmark's model spend")
    bench.add_argument(
        "--fresh", action="store_true", help="Re-run every agent run instead of resuming saved results"
    )
    bench.add_argument("--output", default="reports/bench.md")
    bench.set_defaults(func=cmd_bench)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args, Settings()))
    except ConfigError as error:
        print(f"qa-lab: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
