"""Owner-run: confirm your own addresses from the console. One per line on stdin. Addresses are never stored in git.

    docker compose exec -T databrokers python -m app.seed
"""
import sys

from . import config, db, service


def main() -> int:
    store, bad = db.DB(config.load().db_path), 0
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            i = service.add_identity(store, "owner-seed", line)
            print(f"confirmed identity {i}: {service.mask(service.clean_address(line))}")
        except service.Refused:
            bad += 1
            print("skipped a line that is not an email address")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
