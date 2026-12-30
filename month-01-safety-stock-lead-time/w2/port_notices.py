"""Public notices about port delays, kept in port_notices.csv with the page each came from.

This is the only file in the tutorial with real-world facts in it. Everything else is fictional.
To add a notice, read the page in full and add a row.
"""

import csv
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

NOTICES = Path(__file__).parent / "port_notices.csv"
BY_SEA = {"VN", "IN"}  # origin countries we assume reach Europe by ship


class PortNotice(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    dc: str = Field(description="The Northfield DC that we map this port to")
    min_days: float = Field(ge=0, description="Low end of the published delay")
    max_days: float = Field(ge=0, description="High end of the published delay")
    what_is_late: str = Field(min_length=1, description="What the publisher says is running late")
    as_of: date = Field(description="The date the publisher gives for these conditions")
    publisher: str = Field(min_length=1)
    url: HttpUrl

    @model_validator(mode="after")
    def range_is_in_order(self):
        if self.max_days < self.min_days:
            raise ValueError("max_days must not be below min_days")
        return self


def read_notices(path: Path = NOTICES) -> list[PortNotice]:
    with open(path, encoding="utf-8", newline="") as f:
        return [PortNotice.model_validate(row) for row in csv.DictReader(f)]
