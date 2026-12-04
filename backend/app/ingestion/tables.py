from pathlib import Path

import pandas as pd
import pyarrow as pa

from app.ingestion.parsed import TableRef


def unique_column_names(columns: list[object]) -> list[str]:
    names: list[str] = []
    seen: dict[str, int] = {}
    for index, column in enumerate(columns, start=1):
        base = str(column).strip() if column is not None and str(column).strip() else f"column_{index}"
        if isinstance(column, int) or base.lower().startswith("unnamed:"):
            base = f"column_{index}"
        count = seen.get(base, 0)
        seen[base] = count + 1
        names.append(base if count == 0 else f"{base}_{count + 1}")
    return names


def normalized_frame(frame: pd.DataFrame) -> pd.DataFrame:
    cleaned = frame.dropna(how="all").dropna(axis=1, how="all").reset_index(drop=True)
    cleaned.columns = unique_column_names(list(cleaned.columns))
    return cleaned


def stringify_object_columns(frame: pd.DataFrame) -> pd.DataFrame:
    converted = frame.copy()
    for column in converted.columns:
        if converted[column].dtype == object or str(converted[column].dtype).startswith("str"):
            converted[column] = converted[column].map(lambda value: None if pd.isna(value) else str(value))
    return converted


def write_parquet(frame: pd.DataFrame, path: Path) -> None:
    try:
        frame.to_parquet(path, index=False)
    except (pa.ArrowException, TypeError, ValueError):
        stringify_object_columns(frame).to_parquet(path, index=False)


def save_table(
    frame: pd.DataFrame,
    output_dir: Path,
    name: str,
    page: int | None = None,
    sheet: str | None = None,
) -> TableRef | None:
    cleaned = normalized_frame(frame)
    if cleaned.empty:
        return None
    filename = f"{name}.parquet"
    write_parquet(cleaned, output_dir / filename)
    return TableRef(
        name=name,
        path=filename,
        rows=len(cleaned),
        columns=[str(column) for column in cleaned.columns],
        page=page,
        sheet=sheet,
    )


def frame_from_rows(rows: list[list[str]]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    header, *body = rows
    width = max(len(row) for row in rows)
    padded_header = [*header, *[""] * (width - len(header))]
    padded_body = [[*row, *[""] * (width - len(row))] for row in body]
    has_usable_header = bool(body) and all(cell.strip() for cell in padded_header)
    if has_usable_header:
        return pd.DataFrame(padded_body, columns=unique_column_names(list(padded_header)))
    return pd.DataFrame([padded_header, *padded_body])
