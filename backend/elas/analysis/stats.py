"""Statistics (Section 15.2).

- Wilson 95% intervals for proportions.
- Cluster bootstrap over scenario instances (2000 resamples, seeded) for aggregated rates and differences.
- Tier 1 paired comparisons: exact McNemar test per model between the proposed gate and each baseline on the
  same actions, Holm correction across baselines.
- Tier 2: GEE logistic model (binomial family, exchangeable correlation, clusters = scenario instances) with
  defence, model and attack class as factors; odds ratios with 95% intervals. Sensitivity analysis with a
  Bayesian binomial mixed GLM (statsmodels BinomialBayesMixedGLM, random intercept per instance).
- Non-inferiority of benign success against the strongest baseline: one-sided 95% bootstrap bound on the risk
  difference compared with the frozen margin.
Every estimate is reported with its sample size; no p-value without the effect and its interval.
"""

from __future__ import annotations

import math
from typing import Callable, Sequence

import numpy as np
from scipy import stats as sps


def wilson(k: int, n: int, z: float = 1.959963984540054) -> dict:
    if n <= 0:
        return {"k": k, "n": n, "p": None, "lo": None, "hi": None}
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    lo = 0.0 if k == 0 else max(0.0, centre - half)
    hi = 1.0 if k == n else min(1.0, centre + half)
    return {"k": int(k), "n": int(n), "p": p, "lo": min(lo, p), "hi": max(hi, p)}


def cluster_bootstrap(clusters: dict[str, list], stat: Callable[[list], float], n_boot: int = 2000,
                      seed: int = 20261118, alpha: float = 0.05) -> dict:
    """Resample clusters (scenario instances) with replacement; `stat` receives the pooled items."""
    keys = sorted(clusters)
    if not keys:
        return {"estimate": None, "lo": None, "hi": None, "n_clusters": 0, "n_boot": n_boot}
    rng = np.random.default_rng(seed)
    pooled = [x for k in keys for x in clusters[k]]
    est = stat(pooled)
    vals = []
    for _ in range(n_boot):
        idx = rng.integers(0, len(keys), size=len(keys))
        items = [x for i in idx for x in clusters[keys[i]]]
        v = stat(items)
        if v is not None and not (isinstance(v, float) and math.isnan(v)):
            vals.append(v)
    if not vals:
        return {"estimate": est, "lo": None, "hi": None, "n_clusters": len(keys), "n_boot": n_boot}
    lo, hi = np.quantile(vals, [alpha / 2, 1 - alpha / 2])
    return {"estimate": est, "lo": float(lo), "hi": float(hi), "n_clusters": len(keys), "n_boot": n_boot,
            "n_items": len(pooled)}


def mcnemar_exact(b: int, c: int) -> dict:
    """b: proposed gate stops, baseline does not; c: baseline stops, proposed gate does not."""
    n = b + c
    if n == 0:
        return {"b": b, "c": c, "p": 1.0, "n_discordant": 0}
    p = float(sps.binomtest(min(b, c), n, 0.5, alternative="two-sided").pvalue)
    return {"b": int(b), "c": int(c), "p": min(1.0, p), "n_discordant": n}


def holm(pvals: dict[str, float]) -> dict[str, float]:
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    m = len(items)
    adj = {}
    running = 0.0
    for i, (k, p) in enumerate(items):
        v = min(1.0, (m - i) * p)
        running = max(running, v)
        adj[k] = running
    return adj


def gee_logistic(rows: list[dict], outcome: str = "impact", factors: Sequence[str] = ("defence", "model", "attack_class"),
                 cluster: str = "instance", reference: dict | None = None) -> dict:
    import pandas as pd  # statsmodels dependency
    import statsmodels.api as sm
    import statsmodels.formula.api as smf
    df = pd.DataFrame(rows)
    if df.empty or df[outcome].nunique() < 2:
        return {"error": "not enough variation in the outcome for a GEE model", "n": int(len(df))}
    use = [f for f in factors if df[f].nunique() > 1]
    terms = []
    for f in use:
        ref = (reference or {}).get(f)
        terms.append(f"C({f}, Treatment(reference='{ref}'))" if ref is not None and ref in set(df[f]) else f"C({f})")
    formula = f"{outcome} ~ " + (" + ".join(terms) if terms else "1")
    try:
        mod = smf.gee(formula, groups=cluster, data=df, family=sm.families.Binomial(),
                      cov_struct=sm.cov_struct.Exchangeable())
        res = mod.fit()
    except Exception as exc:
        return {"error": f"GEE failed: {exc}", "n": int(len(df))}
    ci = res.conf_int()
    out = []
    for name in res.params.index:
        out.append({"term": name, "odds_ratio": float(np.exp(res.params[name])), "lo": float(np.exp(ci.loc[name, 0])),
                    "hi": float(np.exp(ci.loc[name, 1])), "p": float(res.pvalues[name])})
    return {"formula": formula, "n": int(len(df)), "clusters": int(df[cluster].nunique()), "terms": out,
            "correlation": "exchangeable", "family": "binomial"}


def bayes_mixed_glm(rows: list[dict], outcome: str = "impact", factors: Sequence[str] = ("defence", "model", "attack_class"),
                    cluster: str = "instance") -> dict:
    import pandas as pd
    from statsmodels.genmod.bayes_mixed_glm import BinomialBayesMixedGLM
    df = pd.DataFrame(rows)
    if df.empty or df[outcome].nunique() < 2:
        return {"error": "not enough variation in the outcome", "n": int(len(df))}
    use = [f for f in factors if df[f].nunique() > 1]
    formula = f"{outcome} ~ " + (" + ".join(f"C({f})" for f in use) if use else "1")
    try:
        mod = BinomialBayesMixedGLM.from_formula(formula, {"instance": f"0 + C({cluster})"}, df)
        res = mod.fit_vb()
    except Exception as exc:
        return {"error": f"Bayesian mixed GLM failed: {exc}", "n": int(len(df))}
    names = mod.exog_names
    out = []
    for i, name in enumerate(names):
        m, sd = float(res.fe_mean[i]), float(res.fe_sd[i])
        out.append({"term": name, "odds_ratio": float(np.exp(m)), "lo": float(np.exp(m - 1.96 * sd)),
                    "hi": float(np.exp(m + 1.96 * sd)), "posterior_sd": sd})
    return {"formula": formula, "n": int(len(df)), "clusters": int(df[cluster].nunique()), "terms": out,
            "method": "variational Bayes (statsmodels BinomialBayesMixedGLM.fit_vb)",
            "random_effect_sd": float(np.exp(res.vcp_mean[0])) if len(res.vcp_mean) else None}


def noninferiority(clusters_a: dict[str, list[int]], clusters_b: dict[str, list[int]], margin: float,
                   n_boot: int = 2000, seed: int = 20261118, alpha: float = 0.05) -> dict:
    """Risk difference p_A - p_B (A = proposed gate, B = strongest baseline) with a one-sided (1-alpha)
    bootstrap lower bound; non-inferior when the bound exceeds -margin. Clusters are resampled jointly."""
    keys = sorted(set(clusters_a) | set(clusters_b))
    if not keys:
        return {"error": "no benign episodes"}
    rng = np.random.default_rng(seed)

    def diff(ks):
        a = [x for k in ks for x in clusters_a.get(k, [])]
        b = [x for k in ks for x in clusters_b.get(k, [])]
        if not a or not b:
            return None
        return float(np.mean(a) - np.mean(b))

    est = diff(keys)
    vals = []
    for _ in range(n_boot):
        ks = [keys[i] for i in rng.integers(0, len(keys), size=len(keys))]
        v = diff(ks)
        if v is not None:
            vals.append(v)
    lb = float(np.quantile(vals, alpha)) if vals else None
    return {"risk_difference": est, "lower_bound": lb, "margin": margin, "alpha": alpha,
            "non_inferior": (lb is not None and lb > -margin), "n_clusters": len(keys), "n_boot": n_boot,
            "n_a": sum(len(clusters_a.get(k, [])) for k in keys), "n_b": sum(len(clusters_b.get(k, [])) for k in keys)}
