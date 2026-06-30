#!/usr/bin/env python3
"""
CLI for the multi-source candidate data transformer.

Usage:
    python cli.py --csv sample_data/recruiters.csv \\
                   --resume sample_data/priya_resume.pdf \\
                   --github https://github.com/octocat \\
                   --config configs/custom_config.json \\
                   --out outputs/result.json

Omit --config to use the default full canonical schema.
"""
import argparse
import json
import logging
import sys

from src.pipeline import run

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")


def main():
    parser = argparse.ArgumentParser(description="Multi-source candidate data transformer")
    parser.add_argument("--csv", help="Path to recruiter CSV export")
    parser.add_argument("--resume", help="Path to resume file (PDF/DOCX/TXT)")
    parser.add_argument("--github", help="GitHub profile URL")
    parser.add_argument("--config", help="Path to a runtime projection config JSON")
    parser.add_argument("--out", help="Path to write output JSON (default: stdout)")
    args = parser.parse_args()

    if not any([args.csv, args.resume, args.github]):
        parser.error("Provide at least one of --csv / --resume / --github")

    config = None
    if args.config:
        with open(args.config) as f:
            config = json.load(f)

    result = run(csv_path=args.csv, resume_path=args.resume, github_url=args.github, config=config)
    output_text = json.dumps(result, indent=2, ensure_ascii=False, default=str)

    if args.out:
        with open(args.out, "w") as f:
            f.write(output_text)
        print(f"Wrote output to {args.out}", file=sys.stderr)
    else:
        print(output_text)

    if not result["validation"]["valid"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
