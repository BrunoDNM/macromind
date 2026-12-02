"""python -m src.cli --help"""

from __future__ import annotations

import argparse
import json
import logging
import os

from src.experiments import execute_experiment
from src.indicators import CATALOG, collect_indicator, read_snapshot
from src.research import ResearchConfig
from src.store import ResearchStore, make_engine


def main():
    parser = argparse.ArgumentParser(description="MacroMind reproducible research")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("catalog")
    verify = commands.add_parser("verify")
    verify.add_argument("directory")
    collect = commands.add_parser("collect")
    collect.add_argument("indicators", nargs="+", choices=list(CATALOG))
    collect.add_argument("--start", required=True)
    collect.add_argument("--end", required=True)
    collect.add_argument("--directory", default="data/snapshots")
    collect.add_argument("--refresh", action="store_true")
    ingest = commands.add_parser("ingest")
    ingest.add_argument("manifest")
    run = commands.add_parser("run")
    run.add_argument("--snapshot-id", required=True)
    run.add_argument("--origins", type=int, default=60)
    run.add_argument("--windows", nargs="+", default=["expanding", "60", "120"])
    run.add_argument("--horizons", nargs="+", type=int, default=[1, 3, 6])
    run.add_argument(
        "--information-mode",
        choices=["strict", "experimental_latest_vintage"],
        default="strict",
    )
    run.add_argument(
        "--data-kind", choices=["real", "experimental", "simulated"], default="real"
    )
    run.add_argument("--output", default="reports")
    args = parser.parse_args()
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    if args.command == "catalog":
        from dataclasses import asdict

        print(
            json.dumps(
                [asdict(v) for v in CATALOG.values()], ensure_ascii=False, indent=2
            )
        )
    elif args.command == "verify":
        from src.verification import verify_report

        print(json.dumps(verify_report(args.directory)))
    elif args.command == "collect":
        for key in args.indicators:
            print(
                collect_indicator(
                    key, args.start, args.end, args.directory, refresh=args.refresh
                )
            )
    elif args.command == "ingest":
        frame, manifest = read_snapshot(args.manifest)
        print(ResearchStore(make_engine()).put_snapshot(frame, manifest))
    else:
        config = ResearchConfig(
            test_origins=args.origins,
            windows=tuple(None if v == "expanding" else int(v) for v in args.windows),
            horizons=tuple(args.horizons),
            information_mode=args.information_mode,
            data_kind=args.data_kind,
        )
        manifest, _, _ = execute_experiment(
            ResearchStore(make_engine()), args.snapshot_id, config, args.output
        )
        print(
            json.dumps(
                {
                    "experiment_id": manifest["experiment_id"],
                    "output": f"{args.output}/{manifest['experiment_id']}",
                }
            )
        )


if __name__ == "__main__":
    main()
