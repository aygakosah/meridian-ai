import logging
from dataclasses import dataclass
from datetime import date, datetime

logger = logging.getLogger(__name__)


def _to_date(value: date) -> date:
    """Drop the time part if we were given a datetime (datetime is a subclass of date)."""
    return value.date() if isinstance(value, datetime) else value


@dataclass
class Shipment:
    order_id: str
    promised_date: date
    delivered_date: date | None = None  # None = not delivered yet

    def __post_init__(self) -> None:
        self.promised_date = _to_date(self.promised_date)
        if self.delivered_date is not None:
            self.delivered_date = _to_date(self.delivered_date)


def days_late(shipment: Shipment, today: date) -> int:
    """Return how many days late the shipment is (never negative).

    Raises ValueError if the shipment claims to be delivered after `today` (bad data).
    """
    today = _to_date(today)
    if shipment.delivered_date is None:
        return max(0, (today - shipment.promised_date).days)
    if shipment.delivered_date > today:
        raise ValueError(f"{shipment.order_id}: delivered date is in the future")
    return max(0, (shipment.delivered_date - shipment.promised_date).days)


def late_shipments(shipments: list[Shipment], today: date) -> list[Shipment]:
    """Return only the late shipments, the most late first.

    Shipments with invalid data are skipped and logged, so one bad record
    cannot break the whole report.
    """
    scored: list[tuple[int, Shipment]] = []
    for s in shipments:
        try:
            lateness = days_late(s, today)
        except ValueError as err:
            logger.warning("Skipping shipment: %s", err)
            continue
        if lateness > 0:
            scored.append((lateness, s))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [s for _, s in scored]
