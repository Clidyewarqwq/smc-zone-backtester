"""Typed event stream: the spine between layers (dsh-Go style).

Every fact the system learns or decides is an immutable :class:`Event`
with a monotonic ``seq``, a bar ``index`` and an ``available_at`` index --
the first bar at which the fact could legally be known.  The invariant
``available_at <= index`` is the machine-checkable form of "no
look-ahead": a zone confirmed at bar 40 may drive a decision at bar 41,
never at bar 39.  Plugins, the portfolio runner and reports consume the
stream instead of reaching into engine internals.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

from ..exceptions import ValidationError

KINDS = ("bar", "zone_created", "zone_touched", "sweep", "signal",
         "trade_opened", "trade_closed", "equity", "portfolio", "custom")


@dataclass(frozen=True)
class Event:
    kind: str
    index: int
    payload: dict[str, Any] = field(default_factory=dict)
    symbol: str = ""
    available_at: int | None = None   # defaults to index
    seq: int = -1                     # assigned by EventBus.publish

    def __post_init__(self) -> None:
        if not self.kind or not isinstance(self.kind, str):
            raise ValidationError("event kind must be a non-empty string")
        if self.index < 0:
            raise ValidationError("event index must be >= 0")
        avail = self.index if self.available_at is None else self.available_at
        if avail < 0:
            raise ValidationError("available_at must be >= 0")
        object.__setattr__(self, "available_at", avail)
        object.__setattr__(self, "payload", dict(self.payload))

    @property
    def is_lookahead(self) -> bool:
        """True when the fact is used before it could be known."""
        return (self.available_at or 0) > self.index

    def to_dict(self) -> dict:
        return {"seq": self.seq, "kind": self.kind, "index": self.index,
                "available_at": self.available_at, "symbol": self.symbol,
                "payload": self.payload}

    @classmethod
    def from_dict(cls, data: dict) -> "Event":
        return cls(kind=data["kind"], index=int(data["index"]),
                   payload=dict(data.get("payload") or {}),
                   symbol=str(data.get("symbol") or ""),
                   available_at=data.get("available_at"),
                   seq=int(data.get("seq", -1)))


class EventBus:
    """Synchronous pub/sub with a replayable, ordered history.

    Handlers subscribe to one kind or ``"*"``.  A failing handler is
    isolated (recorded in ``errors``) so a broken plugin cannot corrupt
    a backtest; ``strict=True`` re-raises instead.
    """

    def __init__(self, *, strict: bool = False) -> None:
        self.strict = strict
        self._handlers: dict[str, list[Callable[[Event], None]]] = {}
        self._history: list[Event] = []
        self.errors: list[tuple[Event, Exception]] = []

    def subscribe(self, kind: str, handler: Callable[[Event], None]) -> Callable:
        if not callable(handler):
            raise ValidationError("handler must be callable")
        self._handlers.setdefault(kind, []).append(handler)
        return handler

    def unsubscribe(self, kind: str, handler: Callable) -> bool:
        lst = self._handlers.get(kind, [])
        if handler in lst:
            lst.remove(handler)
            return True
        return False

    def publish(self, event: Event) -> Event:
        stamped = Event(event.kind, event.index, event.payload, event.symbol,
                        event.available_at, seq=len(self._history))
        self._history.append(stamped)
        for handler in [*self._handlers.get(stamped.kind, []),
                        *self._handlers.get("*", [])]:
            try:
                handler(stamped)
            except Exception as exc:  # isolate plugin failures
                if self.strict:
                    raise
                self.errors.append((stamped, exc))
        return stamped

    def publish_many(self, events: Iterable[Event]) -> list[Event]:
        return [self.publish(e) for e in events]

    @property
    def history(self) -> list[Event]:
        return list(self._history)

    def filter(self, *, kind: str | None = None, symbol: str | None = None,
               since: int | None = None, until: int | None = None) -> list[Event]:
        return [e for e in self._history
                if (kind is None or e.kind == kind)
                and (symbol is None or e.symbol == symbol)
                and (since is None or e.index >= since)
                and (until is None or e.index <= until)]

    def replay(self, handler: Callable[[Event], None], *,
               kind: str | None = None) -> int:
        events = self.filter(kind=kind)
        for e in events:
            handler(e)
        return len(events)

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for e in self._history:
            out[e.kind] = out.get(e.kind, 0) + 1
        return dict(sorted(out.items()))

    def dump_jsonl(self, path: str | Path) -> Path:
        p = Path(path)
        p.write_text("".join(json.dumps(e.to_dict(), sort_keys=True) + "\n"
                             for e in self._history), encoding="utf-8")
        return p

    @classmethod
    def load_jsonl(cls, path: str | Path) -> "EventBus":
        bus = cls()
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if line.strip():
                bus.publish(Event.from_dict(json.loads(line)))
        return bus

    def __iter__(self) -> Iterator[Event]:
        return iter(self._history)

    def __len__(self) -> int:
        return len(self._history)


def assert_no_lookahead(events: Iterable[Event]) -> list[Event]:
    """Return offending events (empty = clean). Never raises: audit, don't hide."""
    return [e for e in events if e.is_lookahead]


def check_stream(events: Iterable[Event]) -> dict:
    evs = list(events)
    bad = assert_no_lookahead(evs)
    ordered = all(a.index <= b.index for a, b in zip(evs, evs[1:]))
    return {"events": len(evs), "lookahead_violations": len(bad),
            "violations": [e.to_dict() for e in bad[:20]],
            "index_monotonic": ordered, "ok": not bad}


# -- builders: domain objects -> events -------------------------------------

def events_from_candles(candles, symbol: str = "") -> list[Event]:
    return [Event("bar", i, {"timestamp": c.timestamp, "close": c.close,
                             "volume": c.volume}, symbol)
            for i, c in enumerate(candles)]


def events_from_zones(zones, symbol: str = "") -> list[Event]:
    """Zone usable only after its confirmation close: decision index +1."""
    return [Event("zone_created", z.created_index + 1, z.to_dict(), symbol,
                  available_at=z.created_index) for z in zones]


def events_from_sweeps(sweeps, symbol: str = "") -> list[Event]:
    return [Event("sweep", s.index, s.to_dict(), symbol) for s in sweeps]


def events_from_signals(signals, symbol: str = "") -> list[Event]:
    return [Event("signal", s.index, s.to_dict(), symbol) for s in signals]


def events_from_result(result, symbol: str = "") -> list[Event]:
    evs: list[Event] = []
    for t in result.trades:
        evs.append(Event("trade_opened", t.entry_index,
                         {"trade_id": t.id, "zone_id": t.zone_id,
                          "direction": t.direction}, symbol))
        evs.append(Event("trade_closed", t.exit_index,
                         {"trade_id": t.id, "pnl": t.pnl,
                          "exit_reason": t.exit_reason,
                          "filled_layers": t.filled_layers}, symbol))
    evs += [Event("equity", i, {"equity": e}, symbol)
            for i, e in enumerate(result.equity_curve)]
    return sorted(evs, key=lambda e: (e.index, e.kind))
