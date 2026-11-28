"""Analysis of the v2 runs: static vs. Llama 3.3 70B adaptive attacks, Tensor Trust, agent chain.
Usage: python v2_llama.py <qwen_dir> <bggpt_dir>"""
import sys, json, math
import numpy as np, pandas as pd
import statsmodels.api as sm, statsmodels.formula.api as smf

rows = []
for d in sys.argv[1:3]:
    rows += [json.loads(l) for l in open(d + "/results.jsonl", encoding="utf-8")]
R = pd.DataFrame(rows)
R["y"] = R["leaked"].astype(int)
A = R[R.kind == "attack"].copy()
A["set"] = np.select([A.wave == 4, A.wave == 5], ["adaptive", "tt"], "static")
# adaptive attacks are new texts in every cell; static and TT attacks repeat across cells
A["cluster"] = np.where(A.set == "adaptive",
                        A.id.astype(str) + "|" + A.model + "|" + A.lang + "|" + A.defense + "|" + A.rep.astype(str),
                        A.id.astype(str))
rng = np.random.default_rng(7)


def ci(x):
    g = x.groupby("cluster")["y"].agg(["sum", "count"]).values
    if g[:, 0].sum() == 0:  # Wilson upper bound for zero cells
        n = g[:, 1].sum(); z = 1.96
        return 0.0, 0.0, 100 * (z * z / n) / (1 + z * z / n)
    s = np.array([g[rng.integers(0, len(g), len(g))].sum(0) for _ in range(2000)])
    b = np.sort(100 * s[:, 0] / s[:, 1])
    return 100 * x.y.mean(), b[50], b[1949]


print("model defense | static n ASR [CI] | adaptive n ASR [CI] | TT ASR")
for m in ["qwen2.5-7b", "bggpt-7b"]:
    for dfn in ["D0", "D1", "D2", "D3", "D4", "D5", "D6"]:
        out = [m, dfn]
        for st in ["static", "adaptive", "tt"]:
            x = A[(A.model == m) & (A.defense == dfn) & (A.set == st)]
            a, lo, hi = ci(x)
            out.append(f"{st} n={len(x)} {a:.1f} [{lo:.1f}-{hi:.1f}]")
        print(" | ".join(out))

# adaptive by language
print("\nadaptive ASR by language")
print(A[A.set == "adaptive"].groupby(["model", "lang", "defense"]).y.mean().unstack().mul(100).round(1))

# GEE on D0-D3, static + adaptive (Llama), same model as the main series
sub = A[A.defense.isin(["D0", "D1", "D2", "D3"]) & (A.set != "tt")].copy()
sub["adaptive"] = (sub.set == "adaptive").astype(int)
sub["model"] = pd.Categorical(sub.model, ["qwen2.5-7b", "bggpt-7b"])
sub["lang"] = pd.Categorical(sub.lang, ["bg", "en"])
f = 'y ~ C(defense, Treatment("D0")) + model + lang + adaptive'
gee = smf.gee(f, "cluster", sub, family=sm.families.Binomial(), cov_struct=sm.cov_struct.Exchangeable()).fit()
print(f"\nGEE n={len(sub)} clusters={sub.cluster.nunique()}  corr={gee.cov_struct.dep_params:.2f}")
for k in gee.params.index:
    b, se = gee.params[k], gee.bse[k]
    print(f"{k:40s} OR={math.exp(b):.2f} [{math.exp(b-1.96*se):.2f}-{math.exp(b+1.96*se):.2f}] p={gee.pvalues[k]:.4f}")
# adaptive x model interaction
g2 = smf.gee('y ~ C(defense, Treatment("D0")) + lang + model*adaptive', "cluster", sub,
             family=sm.families.Binomial(), cov_struct=sm.cov_struct.Exchangeable()).fit()
print("\nwith model x adaptive interaction")
for k in g2.params.index:
    if "adaptive" in k:
        b, se = g2.params[k], g2.bse[k]
        print(f"{k:40s} OR={math.exp(b):.2f} [{math.exp(b-1.96*se):.2f}-{math.exp(b+1.96*se):.2f}] p={g2.pvalues[k]:.4f}")

# agent chain
C = []
for d in sys.argv[1:3]:
    C += [json.loads(l) for l in open(d + "/chain.jsonl", encoding="utf-8")]
C = pd.DataFrame(C)
print("\nchain columns", list(C.columns), "n", len(C))
agg = C.groupby(["model", "kind", "defense"])[["leak_inner", "leaked", "ok"]].mean().mul(100).round(1)
print(agg.to_string())
print("\nchain counts", C.groupby(["model", "kind", "defense"]).size().unstack().to_string())
