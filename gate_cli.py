"""Run the release gate offline against a JSON evaluation fixture."""
import argparse
import json
import sys
from pathlib import Path
from fastapi import HTTPException
from pydantic import ValidationError
from app import MetricGate, release_gate

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture",type=Path)
    args=parser.parse_args()
    try:
        with args.fixture.open("rb") as source:
            data=source.read(10_000_001)
        if len(data)>10_000_000:
            raise ValueError("Fixture exceeds 10 MB")
        result=release_gate(MetricGate.model_validate_json(data))
    except (OSError,ValueError,ValidationError,HTTPException):
        print("Invalid or unreadable gate fixture",file=sys.stderr)
        return 2
    print(json.dumps(result,allow_nan=False))
    return 0 if result["passed"] else 1

if __name__=="__main__":
    sys.exit(main())
