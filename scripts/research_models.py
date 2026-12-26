"""Let models weigh every feature together; called by ``research_insiders.py models``.

Trained on 2016-2021 only, settings picked by cross-validation inside those
years, then used once on 2022 onwards. Asks: do the purchases a model ranks
highest do better than the ones it ranks lowest?

The better model is then tested three more ways: year by year; against models
trained on shuffled returns, which show how good a top fifth luck alone gives;
and against *twins*, the 20 shares most alike that evening in turnover and
price pattern that no insider had bought lately, which shows whether it is the
insider or only the kind of share.

With ``--since 2026-12-23`` only purchases after the research are used: the
one test nothing here can have been fitted to. It needs a year or so of new data.
"""
import numpy as np
import pandas as pd
from backtest_insiders import CHECK_FROM
from research_insiders import HORIZONS, MatchedPrices, measure, show
from sklearn.base import clone
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import RidgeCV
from sklearn.model_selection import GridSearchCV, TimeSeriesSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import QuantileTransformer

FEATURES = [
    "turnover", "people", "people_week", "cfo", "ceo", "managers", "chair", "board_only", "in_person", "on_exchange",
    "value", "value_today", "value_to_turnover", "size_to_usual", "quiet_year", "first_time", "isolated", "sequence",
    "turned_buyer", "sellers", "record", "below_high", "half_year", "month_change", "week_change", "worst_day",
    "best_day", "price_to_paid", "delay",
]
SHUFFLES = 100
TWINS = 20


def tree_search() -> GridSearchCV:
    """A few small settings of the trees, compared on later years than they learned from."""
    return GridSearchCV(
        HistGradientBoostingRegressor(learning_rate=0.03, random_state=0),
        {"max_leaf_nodes": [4, 8], "min_samples_leaf": [100, 300], "max_iter": [50, 150]},
        cv=TimeSeriesSplit(n_splits=4, gap=300),
    )


def swedish_model(events: pd.DataFrame) -> tuple[HistGradientBoostingRegressor, float]:
    """The trees as trained on Swedish purchases of 2016-2021, and the level of their top fifth there."""
    train = events.dropna(subset=["r60"]).sort_values("day")
    train = train[train["day"] < "2021-10-01"]
    inputs = train[FEATURES].astype(float)
    model = tree_search().fit(inputs, train["r60"].clip(-0.5, 0.5)).best_estimator_
    return model, float(np.quantile(model.predict(inputs), 0.8))


def models(events: pd.DataFrame, since: str = CHECK_FROM, until: str = "2021-10-01") -> None:
    """Learn from purchases before ``until``, judge on those from ``since``."""
    events = events.dropna(subset=["r60"]).sort_values("day")
    train, later = events[events["day"] < until], events[events["day"] >= since]
    target = train["r60"].clip(-0.5, 0.5)
    years = TimeSeriesSplit(n_splits=4, gap=300)
    candidates = {
        "Linear": make_pipeline(
            QuantileTransformer(n_quantiles=200, output_distribution="normal", random_state=0),
            SimpleImputer(strategy="median"),
            RidgeCV(alphas=np.logspace(1, 6, 11), cv=years),
        ),
        "Trees": tree_search(),
    }
    results = {"All purchases": measure(later)}
    for name, model in candidates.items():
        inputs = train[FEATURES].astype(float)
        model.fit(inputs, target)
        # Fixed limits from the training years, so nothing about the check period is used.
        low, high = np.quantile(model.predict(inputs), [0.2, 0.8])
        predicted = model.predict(later[FEATURES].astype(float))
        results[f"{name}: ranked in the top fifth"] = measure(later[predicted >= high])
        results[f"{name}: ranked in the bottom fifth"] = measure(later[predicted <= low])
    print(f"\n## Models trained on purchases before {until}, used from {since}\n")
    show(results)

    trees = candidates["Trees"].best_estimator_
    print(f"\nTrees, chosen settings: {candidates['Trees'].best_params_}")
    top = _top_fifth(trees, train, later)
    print("\n## Trees, top fifth, year by year\n")
    show({year: measure(part) for year, part in top.groupby(top["day"].str[:4])})

    print("\n## Against twins without an insider purchase\n")
    twins = Twins(events)
    show({"All purchases": measure(twins.compare(later)), "Trees: ranked in the top fifth": measure(twins.compare(top))})

    random = np.random.default_rng(0)
    luck = []
    for _ in range(SHUFFLES):
        shuffled = pd.Series(random.permutation(target.to_numpy()), index=train.index)
        luck.append(measure(_top_fifth(clone(trees).fit(inputs, shuffled), train, later))["mean60"])
    real = measure(top)["mean60"]
    low, middle, high = np.nanquantile(luck, [0.05, 0.5, 0.95])
    print(f"\n## Trees against {SHUFFLES} models trained on shuffled returns\n")
    print(f"Real top fifth {real:+.1%}. Shuffled: median {middle:+.1%}, 5th to 95th percentile {low:+.1%} to {high:+.1%}, "
          f"highest {np.nanmax(luck):+.1%}; {np.mean(np.array(luck) >= real):.0%} were as good as the real one.")


def _top_fifth(model, train: pd.DataFrame, later: pd.DataFrame) -> pd.DataFrame:
    """The later purchases above the level that the model's top fifth had in the training years."""
    limit = np.quantile(model.predict(train[FEATURES].astype(float)), 0.8)
    return later[model.predict(later[FEATURES].astype(float)) >= limit]


class Twins:
    """Compares a purchase with the shares most alike that evening that had no insider purchase for a month."""

    def __init__(self, events: pd.DataFrame, prices: MatchedPrices | None = None) -> None:
        self.prices = prices = prices or MatchedPrices()
        close = pd.DataFrame(prices.last)
        with np.errstate(invalid="ignore", divide="ignore"):
            daily = close.pct_change(fill_method=None)
            self.traits = [
                prices.turnover,
                1 - prices.last / prices.high,
                prices.half_year,
                close.pct_change(21, fill_method=None).to_numpy(),
                close.pct_change(5, fill_method=None).to_numpy(),
                daily.rolling(10, min_periods=5).min().to_numpy(),
                daily.rolling(10, min_periods=5).max().to_numpy(),
            ]
        self.bought = {
            prices.column[symbol]: np.sort([prices.next_day(day) for day in group["day"]])
            for symbol, group in events.groupby("symbol")
        }
        self._evenings: dict[int, tuple[np.ndarray, np.ndarray]] = {}

    def _evening(self, entry: int) -> tuple[np.ndarray, np.ndarray]:
        """Which shares can be a twin, and every share's rank (0 to 1) in each trait."""
        if entry not in self._evenings:
            known = self.prices.groups(entry) >= 0
            ranks = np.stack([
                pd.Series(np.where(known, trait[entry - 1], np.nan)).rank(pct=True).to_numpy() for trait in self.traits
            ])
            free = known.copy()
            for column, entries in self.bought.items():
                earlier = np.searchsorted(entries, entry)
                if earlier and entry - entries[earlier - 1] <= 22:
                    free[column] = False
            self._evenings[entry] = free, ranks
        return self._evenings[entry]

    def compare(self, events: pd.DataFrame) -> pd.DataFrame:
        """The same purchases, with returns minus the twins' average instead of the peers'."""
        values: dict[int, list[float]] = {horizon: [] for horizon in HORIZONS}
        for symbol, day in zip(events["symbol"], events["day"], strict=True):
            entry, column = self.prices.next_day(day), self.prices.column[symbol]
            free, ranks = self._evening(entry)
            distance = np.nansum((ranks - ranks[:, [column]]) ** 2, axis=0)
            distance[~free] = np.inf
            distance[column] = np.inf
            nearest = np.argsort(distance)[:TWINS]
            for horizon in HORIZONS:
                returns = self.prices.returns(entry, horizon)
                values[horizon].append(returns[column] - np.nanmean(returns[nearest]))
        return events.assign(**{f"r{horizon}": found for horizon, found in values.items()})
