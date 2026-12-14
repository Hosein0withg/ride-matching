import argparse
import sys
from app.database import MapRepository
from app.map_loader import MapLoaderService
from app.validates import MapValidationError, MapValidator


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate and import a JSON map into SQLite.")
    parser.add_argument("file_path", help="Path to the map (JSON file like data/map.json)")
    parser.add_argument(
        "--db",
        default="data/routing.db",
        help="Path to the SQLite database file (default: data/routing.db)",
    )
    args = parser.parse_args()

    service = MapLoaderService(
        validator=MapValidator(),
        repository=MapRepository(db_path=args.db),
    )

    try:
        result = service.import_from_file(args.file_path)
        print(f"Map imported successfully: {result['nodes']} nodes, {result['edges']} edges.")
    except (FileNotFoundError, MapValidationError) as exc:
        print(f"Import failed: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()