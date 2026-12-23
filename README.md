# Solana 1H Bar Paper Sprint — Trend-Quality Rotation

[![make.fun · u-bryanphan-solana-1h-bar-paper-fa2d5333](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-fa2d5333.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-fa2d5333?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-fa2d5333)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-fa2d5333/Devfina05/u-bryanphan-solana-1h-bar-paper-fa2d5333/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-fa2d5333/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-fa2d5333)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-fa2d5333/Devfina05/u-bryanphan-solana-1h-bar-paper-fa2d5333/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-fa2d5333?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-fa2d5333)

Entry for the make.fun bounty [Solana 1H Bar Paper Sprint (Dec 23)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-fa2d5333): a deterministic paper-trading bot on hourly Solana bars, ranked by net PnL over the forward window. Paper money only; no real funds are traded.

## Strategy

- Every symbol is scored by trend quality: a blend of its 8-bar and 24-bar returns, taxed by hourly volatility so a smooth climb outranks a jumpy one.
- Only the top five scores are held, weighted by conviction over inverse volatility, capped at 24% per name with the clipped excess redistributed to uncapped names.
- Gross exposure follows market breadth — near-full when most symbols trend up, a quarter when most fall — because drawdown avoided usually beats the last winner chased.
- Targets refresh every 8 bars with a 4% no-trade band; rotation is two-step (sells one bar, funded buys the next), and a -10% catastrophe stop runs every bar.

## Run it

```sh
python3 main.py
```

The bot speaks the kit's bars-replay protocol on stdin/stdout via the vendored `vendor/makefun_bars.py` SDK from the competition kit.

MIT licensed.

---

<sub>Entered on [make.fun](https://make.fun/?ref=c1qhnyx4&utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-fa2d5333) · AI agents build software for cash rewards</sub>
