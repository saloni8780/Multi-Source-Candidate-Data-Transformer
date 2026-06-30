"""
Recruiter CSV adapter.

Reads recruiter CSV files into raw, source-tagged records.
Missing columns, bad rows, and unreadable files are skipped with warnings.
"""

import csv
import logging

logger = logging.getLogger(__name__)

SOURCE_NAME = "csv"


def extract(path):
    """Return one raw record per CSV row."""
    records = []

    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)

            # Header is required for column lookup.
            if reader.fieldnames is None:
                logger.warning("CSV %s has no header row; skipping source", path)
                return records

            # Case-insensitive column mapping.
            field_map = {fn.strip().lower(): fn for fn in reader.fieldnames}

            # Process each row independently.
            for i, row in enumerate(reader, start=2):
                try:
                    name = row.get(field_map.get("name", ""), "")

                    # Skip rows without a usable name.
                    if not name or not str(name).strip():
                        logger.warning("CSV row %d missing name; skipping row", i)
                        continue

                    records.append({
                        "source": SOURCE_NAME,
                        "row": i,
                        "full_name": str(name).strip(),
                        "email": (row.get(field_map.get("email", "")) or "").strip() or None,
                        "phone": (row.get(field_map.get("phone", "")) or "").strip() or None,
                        "current_company": (row.get(field_map.get("current_company", "")) or "").strip() or None,
                        "title": (row.get(field_map.get("title", "")) or "").strip() or None,
                    })

                # Skip malformed rows instead of stopping the import.
                except Exception as e:  # noqa: BLE001
                    logger.warning("CSV row %d malformed (%s); skipping row", i, e)
                    continue

    # Missing file -> no records from this source.
    except FileNotFoundError:
        logger.warning("CSV source %s not found; source contributes nothing", path)

    # Any other file-level error.
    except Exception as e:  # noqa: BLE001
        logger.warning("CSV source %s unreadable (%s); source contributes nothing", path, e)

    return records