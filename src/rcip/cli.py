import argparse
import sys

from dotenv import load_dotenv

STAGE_CHOICES = ["1", "2", "3", "4", "all", "export"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_pipeline.py",
        description="RCIP job search automation pipeline (Region Registry -> "
        "Employer Discovery -> Job Discovery -> Scoring).",
    )
    parser.add_argument(
        "--stage",
        choices=STAGE_CHOICES,
        default="all",
        help="Which stage to run. 'all' runs stages 1-4 in order (does not include "
        "'export', F5's CSV export, which is invoked explicitly). Default: all.",
    )
    parser.add_argument(
        "--phase",
        type=int,
        choices=[1, 2, 3],
        default=None,
        help="Scope the run to regions with this rollout phase (see regions.yaml). "
        "Default: all configured phases.",
    )
    parser.add_argument(
        "--province",
        type=str,
        default=None,
        help="Scope the run to a single province code (e.g. BC). Default: all provinces.",
    )
    parser.add_argument(
        "--force-refresh",
        action="store_true",
        help="Bypass the content-hash cache for this run and re-fetch everything.",
    )
    parser.add_argument(
        "--user",
        type=str,
        default=None,
        help="Scope Stage 4 scoring / shortlist / CSV export to a single user "
        "(see users.yaml). Default: all configured users.",
    )
    return parser


def run_stage(stage: str, args: argparse.Namespace) -> None:
    if stage == "1":
        from rcip.stages import stage1_regions

        stage1_regions.run(args)
    elif stage == "2":
        from rcip.stages import stage2_employers

        stage2_employers.run(args)
    elif stage == "3":
        from rcip.stages import stage3_jobs

        stage3_jobs.run(args)
    elif stage == "4":
        from rcip.stages import stage4_scoring

        stage4_scoring.run(args)
    elif stage == "export":
        from rcip import export_csv

        export_csv.run(args)
    else:
        raise ValueError(f"Unknown stage: {stage}")


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    parser = build_parser()
    args = parser.parse_args(argv)

    stages = ["1", "2", "3", "4"] if args.stage == "all" else [args.stage]
    for stage in stages:
        run_stage(stage, args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
