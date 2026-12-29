"""0.3.0 composite tour: events + order flow + MTF audit + portfolio."""
import json

from smc_zone_backtester import (EventBus, audit_no_lookahead, check_stream,
                                 enriched_sweeps, generate_synthetic,
                                 orderflow_profile, run_portfolio)


def main() -> None:
    aaa = generate_synthetic(600, seed=1)
    bbb = generate_synthetic(500, seed=2, start_price=50.0)

    profile = orderflow_profile(aaa, bins=16)
    print("POC", round(profile["poc_price"], 2),
          "value area", round(profile["value_area_low"], 2),
          "-", round(profile["value_area_high"], 2))

    sweeps = enriched_sweeps(aaa, mtf_factors=[4, 12])
    print("enriched sweeps:", len(sweeps),
          "best quality:", max((s["quality"] for s in sweeps), default=None))

    print("MTF no-look-ahead audit:", audit_no_lookahead(aaa, [4, 12])["ok"])

    bus = EventBus()
    bus.subscribe("trade_closed", lambda e: None)  # your observer here
    portfolio = run_portfolio({"AAA": aaa, "BBB": bbb},
                              weights={"AAA": 3, "BBB": 1}, bus=bus)
    summary = {k: v for k, v in portfolio.to_dict().items()
               if k != "equity_curve"}
    print(json.dumps(summary, indent=2))
    print("events:", len(bus), bus.counts(),
          "stream ok:", check_stream(bus.history)["ok"])


if __name__ == "__main__":
    main()
