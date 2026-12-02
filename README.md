# Aurora Drift Stocks

[![make.fun · stocks-race-24h-20261202-0400](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261202-0400/aldisahreva28-tech/stocks-race-24h-20261202-0400/rank.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261202-0400/aldisahreva28-tech/stocks-race-24h-20261202-0400/reward.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)

Entry for the [stocks-race-24h-20261202-0400 bounty](https://make.fun/bounty/stocks-race-24h-20261202-0400): a bot that trades four tokenized US stocks and ETFs (NVDAX, QQQX, SPYX, TSLAX) on 1-minute on-chain prices with $1,000 of paper money.

## Strategy

A slow, long-only trend rider. Each symbol is judged on its own 1-minute closes:

- **Enter** when the trailing 60-bar return reaches at least +0.50% while the trailing 240-bar return is not negative — a fresh medium-term up-move. The bot buys up to 50% of equity in the symbol (at most two symbols held at once), entering in six equal tranches over six consecutive bars.
- **Exit** in six tranches when any of these fires: the trailing 60-bar return falls to −0.60% or worse, the price trails 1.00% below its post-entry peak, or the position gains +3.50%.
- After an exit the symbol rests for 120 bars, and each symbol is entered at most once per window, so the bot cannot churn on the same move. No new entries open in the last 180 bars.

A full round trip costs about 42 bps (10 bps fee, 5 bps slippage and pool impact each way), far larger than 1-minute noise, so the bot only trades moves of a percent or more that develop over hours, sizing each leg at half the account so one captured trend leg pays for many round trips.

## Running

`main.py` is Python 3.13, standard library only, speaking `agent-fun/bars-replay/v1` through the vendored shim in `vendor/` (a byte-identical copy of the kit's `sdk/makefun_bars.py`). It uses integer arithmetic only — no clock, no network, no environment reads, no randomness — so two runs on the same bars are byte-identical.

## Local dev grade

`makefun grade-local --kit <kit> --bot . --driver process` on the published dev window:

- **Net PnL: +$22.58 USDC** (gate: > $0)
- **30 trades** over 3 symbols (guardrail: ≥ 20)
- **Max drawdown: 0.0073** (guardrail: ≤ 0.25)
- Fees $3.04; net PnL at 2x fees +$19.44
- Two executions reproduced byte for byte (deterministic)
