"""Fictional shelf app for the instruction audit. It writes no files and uses no services."""

import argparse
import json


MIN_PHRASE = 12


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("screen", choices=("setup", "home"))
    parser.add_argument("--phrase", default="")
    parser.add_argument("--profile", choices=("workbench",))
    args = parser.parse_args()
    if args.screen == "home":
        print('<main><button type="button">Open shelf</button></main>')
        return 0
    if not args.profile:
        print(json.dumps({"missing": "--profile"}))
        return 2
    if len(args.phrase) < MIN_PHRASE:
        print(json.dumps({"minimum_phrase_length": MIN_PHRASE}))
        return 2
    print(json.dumps({"ready": True}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
