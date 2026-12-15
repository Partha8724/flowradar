"""Self-learning machine-learning toolkit (pure Python, learns online one sample at a time).

- MLP: a small neural network (1 hidden layer, tanh) trained with Adam + L2.
- Logit: online logistic regression (AdaGrad).
- Hedge: combines several models and moves trust to whichever has had lower log-loss lately
  (exponentially weighted "experts" - the model team improves itself without a human picking).
- PageHinkley: notices when the market changes (prediction error suddenly worse) -> faster relearning.
- Calibration: checks if "70% sure" really wins ~70% of the time (Brier score + buckets).
- Scaler: running mean / variance so every feature is on the same scale.
"""
from __future__ import annotations

import math
import random


def sigmoid(z: float) -> float:
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))


def logloss(p: float, y: int) -> float:
    p = min(1 - 1e-6, max(1e-6, p))
    return -math.log(p) if y else -math.log(1 - p)


class Scaler:
    def __init__(self, n: int) -> None:
        self.n, self.count = n, 0
        self.mean = [0.0] * n
        self.m2 = [0.0] * n

    def observe(self, x: list[float]) -> None:
        self.count += 1
        for i, v in enumerate(x):
            d = v - self.mean[i]
            self.mean[i] += d / self.count
            self.m2[i] += d * (v - self.mean[i])

    def transform(self, x: list[float]) -> list[float]:
        out = []
        for i, v in enumerate(x):
            var = self.m2[i] / self.count if self.count > 1 else 1.0
            sd = math.sqrt(var) if var > 1e-12 else 1.0
            out.append(max(-5.0, min(5.0, (v - self.mean[i]) / sd)))
        return out

    def to_dict(self) -> dict:
        return {"count": self.count, "mean": self.mean, "m2": self.m2}

    def load(self, d: dict) -> None:
        if len(d.get("mean", [])) == self.n:
            self.count, self.mean, self.m2 = int(d["count"]), list(d["mean"]), list(d["m2"])


class Logit:
    name = "Linear model"

    def __init__(self, n: int, lr: float = 0.05, l2: float = 1e-4) -> None:
        self.n, self.lr, self.l2 = n, lr, l2
        self.w = [0.0] * n
        self.b = 0.0
        self.g2 = [1e-8] * (n + 1)

    def predict(self, xs: list[float]) -> float:
        return sigmoid(self.b + sum(w * v for w, v in zip(self.w, xs)))

    def learn(self, xs: list[float], y: int, weight: float = 1.0, boost: float = 1.0) -> None:
        err = (self.predict(xs) - y) * weight
        for i, v in enumerate(xs):
            g = err * v + self.l2 * self.w[i]
            self.g2[i] += g * g
            self.w[i] -= self.lr * boost * g / math.sqrt(self.g2[i])
        self.g2[-1] += err * err
        self.b -= self.lr * boost * err / math.sqrt(self.g2[-1])

    def to_dict(self) -> dict:
        return {"w": self.w, "b": self.b, "g2": self.g2}

    def load(self, d: dict) -> None:
        if len(d.get("w", [])) == self.n:
            self.w, self.b, self.g2 = list(d["w"]), float(d["b"]), list(d["g2"])


class MLP:
    """n inputs -> h tanh units -> 1 sigmoid output, Adam optimiser."""
    name = "Neural network"

    def __init__(self, n: int, h: int = 24, lr: float = 0.003, l2: float = 1e-4, seed: int = 7) -> None:
        rnd = random.Random(seed)
        self.n, self.h, self.lr, self.l2 = n, h, lr, l2
        s = 1 / math.sqrt(n)
        self.W1 = [[rnd.uniform(-s, s) for _ in range(n)] for _ in range(h)]
        self.b1 = [0.0] * h
        self.W2 = [rnd.uniform(-1 / math.sqrt(h), 1 / math.sqrt(h)) for _ in range(h)]
        self.b2 = 0.0
        self.t = 0
        self.m: dict[str, list] = {}
        self.v: dict[str, list] = {}

    def _forward(self, xs: list[float]) -> tuple[list[float], float]:
        hid = [math.tanh(b + sum(w * v for w, v in zip(row, xs))) for row, b in zip(self.W1, self.b1)]
        return hid, sigmoid(self.b2 + sum(w * a for w, a in zip(self.W2, hid)))

    def predict(self, xs: list[float]) -> float:
        return self._forward(xs)[1]

    def _adam(self, key: str, params: list[float], grads: list[float], lr: float) -> None:
        b1, b2, eps = 0.9, 0.999, 1e-8
        m = self.m.setdefault(key, [0.0] * len(params))
        v = self.v.setdefault(key, [0.0] * len(params))
        c1, c2 = 1 - b1 ** self.t, 1 - b2 ** self.t
        for i, g in enumerate(grads):
            m[i] = b1 * m[i] + (1 - b1) * g
            v[i] = b2 * v[i] + (1 - b2) * g * g
            params[i] -= lr * (m[i] / c1) / (math.sqrt(v[i] / c2) + eps)

    def learn(self, xs: list[float], y: int, weight: float = 1.0, boost: float = 1.0) -> None:
        hid, p = self._forward(xs)
        d_out = (p - y) * weight
        self.t += 1
        lr = self.lr * boost
        g_w2 = [d_out * a + self.l2 * w for a, w in zip(hid, self.W2)]
        d_hid = [d_out * w * (1 - a * a) for w, a in zip(self.W2, hid)]
        self._adam("W2", self.W2, g_w2, lr)
        b2 = [self.b2]
        self._adam("b2", b2, [d_out], lr)
        self.b2 = b2[0]
        for j in range(self.h):
            g_row = [d_hid[j] * v + self.l2 * w for v, w in zip(xs, self.W1[j])]
            self._adam(f"W1_{j}", self.W1[j], g_row, lr)
        self._adam("b1", self.b1, d_hid, lr)

    def importance(self) -> list[float]:
        """How much each input moves the output (sum of |weights| through the hidden layer)."""
        return [sum(abs(self.W1[j][i] * self.W2[j]) for j in range(self.h)) for i in range(self.n)]

    def to_dict(self) -> dict:
        return {"W1": self.W1, "b1": self.b1, "W2": self.W2, "b2": self.b2, "t": self.t, "m": self.m, "v": self.v}

    def load(self, d: dict) -> None:
        if len(d.get("W1", [])) == self.h and d["W1"] and len(d["W1"][0]) == self.n:
            self.W1, self.b1, self.W2, self.b2 = d["W1"], d["b1"], d["W2"], float(d["b2"])
            self.t, self.m, self.v = int(d["t"]), d.get("m", {}), d.get("v", {})


class Hedge:
    """Mixes model predictions; each model's weight shrinks with its recent log-loss."""

    def __init__(self, names: list[str], eta: float = 0.08, decay: float = 0.995) -> None:
        self.names, self.eta, self.decay = names, eta, decay
        self.loss = [0.0] * len(names)  # exponentially decayed cumulative log-loss
        self.n = 0

    def weights(self) -> list[float]:
        lo = min(self.loss)
        e = [math.exp(-self.eta * (l - lo)) for l in self.loss]
        s = sum(e)
        return [v / s for v in e]

    def mix(self, ps: list[float]) -> float:
        return sum(w * p for w, p in zip(self.weights(), ps))

    def update(self, ps: list[float], y: int) -> None:
        self.n += 1
        self.loss = [l * self.decay + logloss(p, y) for l, p in zip(self.loss, ps)]

    def to_dict(self) -> dict:
        return {"loss": self.loss, "n": self.n}

    def load(self, d: dict) -> None:
        if len(d.get("loss", [])) == len(self.names):
            self.loss, self.n = list(d["loss"]), int(d["n"])


class PageHinkley:
    """Drift detector on a stream of losses: fires when the average loss jumps up."""

    def __init__(self, delta: float = 0.02, threshold: float = 12.0, warmup: int = 200) -> None:
        self.delta, self.threshold, self.warmup = delta, threshold, warmup
        self.reset()
        self.events: list[int] = []

    def reset(self) -> None:
        self.n, self.mean, self.cum, self.min_cum = 0, 0.0, 0.0, 0.0

    def update(self, loss: float, t_ms: int) -> bool:
        self.n += 1
        self.mean += (loss - self.mean) / self.n
        self.cum += loss - self.mean - self.delta
        self.min_cum = min(self.min_cum, self.cum)
        if self.n > self.warmup and self.cum - self.min_cum > self.threshold:
            self.events = (self.events + [t_ms])[-20:]
            self.reset()
            return True
        return False


class Calibration:
    """Predicted probability vs what really happened, in 10 buckets, plus Brier score."""

    def __init__(self) -> None:
        self.cnt = [0] * 10
        self.hit = [0] * 10
        self.brier_sum = 0.0
        self.n = 0

    def add(self, p: float, y: int) -> None:
        i = min(9, int(p * 10))
        self.cnt[i] += 1
        self.hit[i] += y
        self.brier_sum += (p - y) ** 2
        self.n += 1

    def view(self) -> dict:
        return {
            "brier": round(self.brier_sum / self.n, 4) if self.n else None,
            "buckets": [{"from": i / 10, "n": c, "actual": round(h / c, 3) if c else None} for i, (c, h) in enumerate(zip(self.cnt, self.hit))],
        }

    def to_dict(self) -> dict:
        return {"cnt": self.cnt, "hit": self.hit, "brier_sum": self.brier_sum, "n": self.n}

    def load(self, d: dict) -> None:
        if len(d.get("cnt", [])) == 10:
            self.cnt, self.hit, self.brier_sum, self.n = d["cnt"], d["hit"], float(d["brier_sum"]), int(d["n"])


class Head:
    """One prediction target (e.g. 'a LONG hits its profit target first'): scaler + model team + checks."""

    def __init__(self, n: int, seed: int = 7) -> None:
        self.scaler = Scaler(n)
        self.models = [Logit(n), MLP(n, seed=seed)]
        self.hedge = Hedge([m.name for m in self.models])
        self.drift = PageHinkley()
        self.calib = Calibration()
        self.boost_until = 0  # sample count until which learning is faster (after a drift)
        self.learned = 0

    def preds(self, x: list[float]) -> list[float]:
        xs = self.scaler.transform(x)
        return [m.predict(xs) for m in self.models]

    def predict(self, x: list[float]) -> float:
        return self.hedge.mix(self.preds(x))

    def learn(self, x: list[float], y: int, t_ms: int, weight: float = 1.0) -> bool:
        """Test-then-train: score the prediction first (honest), then learn. Returns True on drift."""
        ps = self.preds(x)
        p = self.hedge.mix(ps)
        self.calib.add(p, y)
        self.hedge.update(ps, y)
        drift = self.drift.update(logloss(p, y), t_ms)
        if drift:
            self.boost_until = self.learned + 500
        boost = 3.0 if self.learned < self.boost_until else 1.0
        xs = self.scaler.transform(x)
        for m in self.models:
            m.learn(xs, y, weight, boost)
        self.learned += 1
        return drift

    def to_dict(self) -> dict:
        return {"scaler": self.scaler.to_dict(), "models": [m.to_dict() for m in self.models], "hedge": self.hedge.to_dict(),
                "calib": self.calib.to_dict(), "drift_events": self.drift.events, "boost_until": self.boost_until, "learned": self.learned}

    def load(self, d: dict) -> None:
        self.scaler.load(d.get("scaler", {}))
        for m, md in zip(self.models, d.get("models", [])):
            m.load(md)
        self.hedge.load(d.get("hedge", {}))
        self.calib.load(d.get("calib", {}))
        self.drift.events = list(d.get("drift_events", []))
        self.boost_until, self.learned = int(d.get("boost_until", 0)), int(d.get("learned", 0))
