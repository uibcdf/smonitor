from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import smonitor
from smonitor.bundle import compare_bundles, format_bundle_comparison_markdown, write_bundle
from smonitor.config import load_project_config, validate_project_config


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="smonitor")
    subparsers = parser.add_subparsers(dest="command")
    export_parser = subparsers.add_parser("export", help="Export a local smonitor bundle")
    export_parser.add_argument("--out", default="smonitor_bundle")
    export_parser.add_argument("--max-events", type=int, default=None)
    export_parser.add_argument("--since", default=None, help="ISO timestamp (filter events)")
    export_parser.add_argument("--no-events", action="store_true")
    publication_mode = export_parser.add_mutually_exclusive_group()
    publication_mode.add_argument(
        "--append-events",
        action="store_true",
        help="Append to events.jsonl",
    )
    publication_mode.add_argument(
        "--atomic", action="store_true", help="Publish a single bundle file atomically"
    )
    export_parser.add_argument("--drop-extra", action="store_true")
    export_parser.add_argument("--drop-context", action="store_true")
    export_parser.add_argument(
        "--redact",
        action="append",
        default=[],
        help="Redact dotted fields (e.g. extra.password)",
    )
    export_parser.add_argument("--force", action="store_true")
    export_parser.add_argument("--config-path", default=argparse.SUPPRESS)
    export_parser.add_argument("--profile", default=argparse.SUPPRESS)
    export_parser.add_argument("--level", default=argparse.SUPPRESS)
    compare_parser = subparsers.add_parser("compare", help="Compare two smonitor bundles")
    compare_parser.add_argument("current")
    compare_parser.add_argument("previous")
    comparison_output = compare_parser.add_mutually_exclusive_group()
    comparison_output.add_argument("--format", choices=["json", "markdown"], default="json")
    comparison_output.add_argument(
        "--profiling", action="store_true", help="Compare saved P95 timings and samples as JSON"
    )
    comparison_output.add_argument(
        "--profiling-policy", help="Evaluate saved P95 timings against a JSON policy"
    )
    bottlenecks = subparsers.add_parser(
        "bottlenecks", help="Rank costs from selected-call observations as JSON"
    )
    bottlenecks.add_argument("observation", help="Local JSON report from observe_calls")
    bottlenecks.add_argument("--previous", help="Earlier observation of the same workload")
    bottlenecks.add_argument(
        "--metric", help="Rank by wall, cpu or calls (default is the first available in that order)"
    )
    bottlenecks.add_argument("--limit", type=int, default=10, help="Rows per ranking (1–64)")
    bottlenecks.add_argument("--out", help="Also create a new offline HTML report")
    share_parser = subparsers.add_parser(
        "prepare-share", help="Prepare a limited local Sentinel snapshot"
    )
    share_parser.add_argument("bundle", help="Path to the local rich bundle JSON file")
    share_parser.add_argument("--out", required=True, help="Path for the new snapshot JSON file")
    share_parser.add_argument(
        "--allow-code",
        action="append",
        default=[],
        help="Select a retained code count (repeatable)",
    )
    share_parser.add_argument(
        "--allow-timing", action="append", default=[], help="Select a function or span (repeatable)"
    )
    share_parser.add_argument(
        "--include-environment", action="store_true", help="Include coarse runtime metadata"
    )
    receive_parser = subparsers.add_parser(
        "receive", help="Store a validated Sentinel snapshot in a local history"
    )
    receive_parser.add_argument("snapshot", help="Path from prepare-share")
    receive_parser.add_argument("--into", required=True, help="Local receiving directory")
    receive_parser.add_argument("--run", required=True, help="Stable lower-case run identifier")
    receive_parser.add_argument(
        "--revision", required=True, type=int, help="Positive revision number"
    )
    send_parser = subparsers.add_parser(
        "send", help="Send a prepared snapshot to a loopback receiver"
    )
    send_parser.add_argument("snapshot", help="Path from prepare-share")
    send_parser.add_argument("--port", required=True, type=int, help="Loopback receiver port")
    send_parser.add_argument("--token-file", required=True, help="Private writer token file")
    send_parser.add_argument("--run", required=True, help="Stable run identifier")
    send_parser.add_argument("--revision", required=True, type=int, help="Positive revision number")
    prune_parser = subparsers.add_parser(
        "prune", help="Plan the cleanup of expired Sentinel receipts"
    )
    prune_parser.add_argument("directory", help="Local receiving directory")
    prune_parser.add_argument("--older-than-days", type=int, required=True)
    prune_parser.add_argument("--apply", action="store_true", help="Remove the eligible receipts")
    render_parser = subparsers.add_parser(
        "render", help="Render a saved bundle or Sentinel snapshot"
    )
    render_parser.add_argument("bundle", help="Path to the bundle JSON file")
    render_parser.add_argument("--out", required=True, help="Path for the new HTML file")
    render_parser.add_argument(
        "--events", help="Path to the separate events.jsonl from this export"
    )
    render_parser.add_argument("--previous", help="Previous rich bundle for a run comparison")
    render_parser.add_argument("--previous-events", help="Separate events.jsonl for --previous")
    render_parser.add_argument("--guidance", help="Path to a local JSON diagnostic guidance file")
    render_parser.add_argument("--profiling-policy", help="Evaluate a local JSON profiling policy")
    guidance_parser = subparsers.add_parser(
        "guidance", help="List matching diagnostic guidance as JSON"
    )
    guidance_parser.add_argument("bundle", help="Path to the local rich bundle JSON file")
    guidance_parser.add_argument("--rules", required=True, help="Path to the local guidance JSON")
    guidance_parser.add_argument(
        "--events", help="Path to the separate events.jsonl for the bundle"
    )
    guidance_parser.add_argument("--correlation-id", help="Select evidence from one tool attempt")
    guidance_parser.add_argument(
        "--previous-correlation-id", help="Compare with this earlier attempt"
    )
    guidance_parser.add_argument("--previous", help="Separate rich bundle for the earlier attempt")
    guidance_parser.add_argument("--previous-events", help="Separate events.jsonl for --previous")
    guidance_parser.add_argument(
        "--retry-check", help="Independent result check (passed or failed)"
    )
    guidance_parser.add_argument(
        "--allow-cause-code", action="append", help="Include this reported cause code (repeatable)"
    )
    guidance_parser.add_argument(
        "--out", help="Also write the attempt comparison to a new HTML file"
    )
    history_parser = subparsers.add_parser(
        "history", help="View a local history of saved snapshots"
    )
    history_parser.add_argument("directory", help="Directory containing run folders")
    history_parser.add_argument("--reference", required=True, help="Reference run folder name")
    history_mode = history_parser.add_mutually_exclusive_group(required=True)
    history_mode.add_argument("--out", help="Directory for the offline HTML history")
    history_mode.add_argument(
        "--serve",
        nargs="?",
        const=0,
        type=int,
        metavar="PORT",
        help="Watch saved runs from a local browser (default port: automatic)",
    )
    history_parser.add_argument(
        "--include-event-files",
        action="store_true",
        help="Use separate events.jsonl files from the run folders",
    )
    history_parser.add_argument("--guidance", help="Path to a local JSON diagnostic guidance file")
    history_parser.add_argument("--profiling-policy", help="Evaluate a local JSON profiling policy")
    writer_options = history_parser.add_mutually_exclusive_group()
    writer_options.add_argument(
        "--receive-token-file",
        help="Enable local snapshot PUT requests with a separate writer token",
    )
    writer_options.add_argument(
        "--writers-file", help="Enable writes with scoped producer tokens in a JSON file"
    )
    history_parser.add_argument(
        "--visible-days",
        type=int,
        help="Limit the live view to files updated within this many days",
    )
    pytest_check = subparsers.add_parser(
        "pytest-check", help="Evaluate opt-in diagnostic policy on a receptor artifact"
    )
    pytest_check.add_argument("artifact")
    pytest_check.add_argument("--provider-root", action="append", default=[])
    pytest_check.add_argument("--forbid-code", action="append", default=[])
    pytest_check.add_argument("--baseline")
    pytest_check.add_argument("--require-diagnostics", action="store_true")
    pytest_baseline = subparsers.add_parser(
        "pytest-baseline", help="Write an accepted identity baseline from complete evidence"
    )
    pytest_baseline.add_argument("artifact")
    pytest_baseline.add_argument("--out", required=True)
    pytest_baseline.add_argument("--allow-empty", action="store_true")
    parser.add_argument("--profile", default=None)
    parser.add_argument("--level", default=None)
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--validate-config", action="store_true")
    parser.add_argument("--config-path", default=None)
    parser.add_argument("--check", action="store_true", help="Validate config and simulate event")
    parser.add_argument("--check-level", default="INFO")
    parser.add_argument("--check-code", default=None)
    parser.add_argument("--check-source", default="smonitor.cli")
    parser.add_argument("--check-event", default=None, help="JSON event override for check")
    args = parser.parse_args()
    if args.command == "render" and args.previous is None:
        if args.previous_events is not None:
            render_parser.error("--previous-events requires --previous")
        if args.profiling_policy is not None:
            render_parser.error("--profiling-policy requires --previous")
    if args.command == "history" and args.serve is not None and not 0 <= args.serve <= 65535:
        history_parser.error("--serve requires a port between 0 and 65535")
    if args.command == "history":
        if args.serve is None and any(
            value is not None
            for value in (args.receive_token_file, args.writers_file, args.visible_days)
        ):
            history_parser.error("Writer and visibility options require --serve")
        if args.visible_days is not None and args.visible_days < 1:
            history_parser.error("--visible-days requires a positive number of days")
    if args.command == "prune" and args.older_than_days < 1:
        prune_parser.error("--older-than-days requires a positive number of days")
    return args


def main() -> int:
    args = _parse_args()
    if args.command == "bottlenecks":
        from smonitor._diagnostics import BundleRenderError, ObservationError
        from smonitor.profiling import analyze_bottlenecks

        try:
            result = analyze_bottlenecks(
                args.observation, previous=args.previous, metric=args.metric, limit=args.limit
            )
            if args.out is not None:
                from smonitor._html_bottlenecks import render_bottlenecks

                render_bottlenecks(result, args.out)
        except (ObservationError, BundleRenderError) as error:
            print(f"[{error.code}] {error}", file=sys.stderr)
            return 2
        print(json.dumps(result))
        return 0

    if args.command == "send":
        from smonitor._diagnostics import BundleRenderError
        from smonitor._sentinel_send import send_snapshot

        try:
            send_snapshot(
                args.snapshot, args.port, args.token_file, run=args.run, revision=args.revision
            )
        except BundleRenderError as error:
            print(f"[{error.code}] {error}", file=sys.stderr)
            return 2
        print(json.dumps({"run": args.run, "revision": args.revision}))
        return 0

    if args.command == "prune":
        from smonitor._diagnostics import BundleRenderError
        from smonitor._sentinel_receive import prune_history

        try:
            result = prune_history(args.directory, days=args.older_than_days, apply=args.apply)
        except BundleRenderError as error:
            print(f"[{error.code}] {error}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2))
        return 2 if result["skipped"] else 0

    if args.command == "receive":
        from smonitor._diagnostics import BundleRenderError
        from smonitor._sentinel_receive import receive_snapshot

        try:
            path = receive_snapshot(args.snapshot, args.into, run=args.run, revision=args.revision)
        except BundleRenderError as error:
            print(f"[{error.code}] {error}", file=sys.stderr)
            return 2
        print(path)
        return 0

    if args.command == "prepare-share":
        from smonitor._diagnostics import BundleRenderError
        from smonitor._sentinel_snapshot import prepare_snapshot

        try:
            path = prepare_snapshot(
                args.bundle,
                args.out,
                allowed_codes=args.allow_code,
                allowed_timings=args.allow_timing,
                environment=args.include_environment,
            )
        except BundleRenderError as error:
            print(f"[{error.code}] {error}", file=sys.stderr)
            return 2
        print(path)
        return 0

    if args.command == "render":
        from smonitor._diagnostics import BundleRenderError, ProfilingPolicyError

        try:
            if args.previous is None:
                from smonitor._html_report import render_bundle

                path = render_bundle(
                    args.bundle, args.out, events_path=args.events, guidance_path=args.guidance
                )
            else:
                from smonitor._html_history import render_comparison

                path = render_comparison(
                    args.bundle,
                    args.previous,
                    args.out,
                    events_path=args.events,
                    previous_events_path=args.previous_events,
                    guidance_path=args.guidance,
                    profiling_policy_path=args.profiling_policy,
                )
        except (BundleRenderError, ProfilingPolicyError) as error:
            print(f"[{error.code}] {error}", file=sys.stderr)
            return 2
        print(path)
        return 0

    if args.command == "history":
        from smonitor._diagnostics import BundleRenderError, ProfilingPolicyError

        try:
            if args.serve is not None:
                from smonitor._html_server import serve_history

                serve_history(
                    args.directory,
                    args.reference,
                    args.serve,
                    include_event_files=args.include_event_files,
                    guidance_path=args.guidance,
                    writer_token_file=args.receive_token_file,
                    writers_file=args.writers_file,
                    visible_days=args.visible_days,
                    profiling_policy_path=args.profiling_policy,
                )
                return 0

            from smonitor._html_index import render_history

            path = render_history(
                args.directory,
                args.reference,
                args.out,
                include_event_files=args.include_event_files,
                guidance_path=args.guidance,
                profiling_policy_path=args.profiling_policy,
            )
        except (BundleRenderError, ProfilingPolicyError) as error:
            print(f"[{error.code}] {error}", file=sys.stderr)
            return 2
        print(path)
        return 0

    if args.command == "guidance":
        from smonitor._diagnostics import BundleRenderError
        from smonitor.guidance import compare_attempt_guidance, evaluate_bundle_guidance

        try:
            comparison = (
                args.previous_correlation_id,
                args.previous,
                args.previous_events,
                args.retry_check,
                args.allow_cause_code,
                args.out,
            )
            if any(value is not None for value in comparison):
                result = compare_attempt_guidance(
                    args.bundle,
                    args.rules,
                    events_path=args.events,
                    correlation_id=args.correlation_id,
                    previous_correlation_id=args.previous_correlation_id,
                    previous_path=args.previous,
                    previous_events_path=args.previous_events,
                    retry_check=args.retry_check,
                    allowed_cause_codes=args.allow_cause_code or (),
                )
                if args.out is not None:
                    from smonitor._html_attempts import render_attempt_guidance

                    render_attempt_guidance(result, args.out)
            else:
                result = evaluate_bundle_guidance(
                    args.bundle,
                    args.rules,
                    events_path=args.events,
                    correlation_id=args.correlation_id,
                )
        except BundleRenderError as error:
            print(f"[{error.code}] {error}", file=sys.stderr)
            return 2
        print(json.dumps(result))
        return 0

    if args.command == "compare":
        from smonitor._diagnostics import BundleComparisonError

        exit_code = 0
        try:
            if args.profiling_policy is not None:
                from smonitor._profiling_policy import (
                    _POLICY_EXIT_CODES,
                    _evaluate_profiling_policy,
                )

                diff = _evaluate_profiling_policy(
                    args.current, args.previous, args.profiling_policy
                )
                exit_code = _POLICY_EXIT_CODES[diff["status"]]
            elif args.profiling:
                from smonitor._profiling_comparison import _compare_profiling

                diff = _compare_profiling(args.current, args.previous)
            else:
                diff = compare_bundles(args.current, args.previous)
        except BundleComparisonError as error:
            print(f"[{error.code}] {error}", file=sys.stderr)
            return 2
        if args.format == "markdown":
            print(format_bundle_comparison_markdown(diff))
        else:
            print(json.dumps(diff, indent=2))
        return exit_code

    if args.command in {"pytest-check", "pytest-baseline"}:
        from smonitor.pytest_policy import (
            evaluate_pytest_artifact,
            load_baseline,
            load_provider_codes,
            write_baseline,
        )

        try:
            from pytest_receptor import ArtifactError

            provider_codes = None
            provider_violations = []
            baseline = None
            forbidden_codes = ()
            if args.command == "pytest-check":
                if args.provider_root:
                    provider_codes, provider_violations = load_provider_codes(args.provider_root)
                if args.baseline:
                    baseline = load_baseline(args.baseline)
                forbidden_codes = args.forbid_code
            result = evaluate_pytest_artifact(
                args.artifact,
                known_codes=provider_codes,
                forbidden_codes=forbidden_codes,
                baseline=baseline,
                require_diagnostics=args.require_diagnostics
                if args.command == "pytest-check"
                else False,
            )
            if provider_violations:
                result["violations"].extend(provider_violations)
                result["ok"] = False
            if args.command == "pytest-baseline" and result["pytest_outcome"] != "PASS":
                result["violations"].append({"rule": "pytest_run_not_passed"})
                result["ok"] = False
            if (
                args.command == "pytest-baseline"
                and not result["identities"]
                and not args.allow_empty
            ):
                result["violations"].append({"rule": "empty_baseline_requires_opt_in"})
                result["ok"] = False
            if args.command == "pytest-baseline" and result["ok"]:
                write_baseline(
                    args.out,
                    (
                        (item["code"], item["source"], item["fingerprint"])
                        for item in result["identities"]
                    ),
                )
            print(json.dumps(result, indent=2))
            return 0 if result["ok"] else 1
        except (ArtifactError, OSError, ValueError, ImportError) as exc:
            print(json.dumps({"schema": "smonitor.pytest-policy-result@1", "error": str(exc)}))
            return 2

    base = Path(args.config_path) if args.config_path else Path.cwd()
    cfg = load_project_config(base)
    exporting = args.command == "export"
    if args.validate_config and not exporting and not cfg:
        print("No _smonitor.py found")
        return 1
    if exporting or args.validate_config or args.check:
        errors = validate_project_config(cfg)
        if errors:
            print("Invalid _smonitor.py:")
            for err in errors:
                print(f"- {err}")
            return 2
    if exporting:
        from smonitor._diagnostics import AtomicBundleError

        smonitor._configure_from_project_config(
            cfg, profile=args.profile, level=args.level, handlers=[]
        )
        try:
            out_path = write_bundle(
                Path(args.out),
                project_config=cfg,
                include_events=not args.no_events,
                max_events=args.max_events,
                since=args.since,
                drop_extra=args.drop_extra,
                drop_context=args.drop_context,
                redact_fields=args.redact,
                force=args.force,
                append_events=args.append_events,
                atomic=args.atomic,
            )
        except AtomicBundleError as error:
            print(f"[{error.code}] {error}", file=sys.stderr)
            return 2
        except OSError:
            if not args.atomic:
                raise
            error = AtomicBundleError("SMONITOR-BUNDLE-ATOMIC-WRITE")
            print(f"[{error.code}] {error}", file=sys.stderr)
            return 2
        print(str(out_path))
        return 0
    if args.validate_config:
        print(json.dumps(cfg, indent=2, default=str))
        return 0

    smonitor._configure_from_project_config(cfg, profile=args.profile, level=args.level)
    if args.check:
        if args.check_event:
            event = json.loads(args.check_event)
            smonitor.emit(
                event.get("level", "INFO"),
                event.get("message", "smonitor check event"),
                source=event.get("source", args.check_source),
                code=event.get("code", args.check_code),
                extra=event.get("extra"),
                category=event.get("category"),
                tags=event.get("tags"),
            )
        else:
            smonitor.emit(
                args.check_level,
                "smonitor check event",
                source=args.check_source,
                code=args.check_code,
            )
        print("OK")
        return 0

    if args.report:
        print(json.dumps(smonitor.report(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
