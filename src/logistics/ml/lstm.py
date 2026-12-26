"""An LSTM neural network that reads the last 56 days and forecasts the next 30 at once.

One network is shared by every series. It is trained with three random starts and averaged,
because small networks can change noticeably from one start to another.
"""
import numpy as np
import torch
from torch import nn

from logistics.ml.features import H, Features
from logistics.ml.panel import Panel

LOOKBACK = 56
STEP = {"ours": 4, "m5": 9}
STEP_INPUTS = ["h", "weekday", "sin1", "cos1", "sin2", "cos2", "weekday4", "last_year", "event"]
STATIC_INPUTS = ["mean180", "sd28", "short28", "level"]
WEATHER_STEP, WEATHER_STATIC = ["typical_temp", "warming"], ["elevation"]


class Net(nn.Module):
    def __init__(self, past, step, static, groups, sites, hidden, dropout):
        super().__init__()
        self.lstm = nn.LSTM(past, hidden, batch_first=True)
        self.group, self.site = nn.Embedding(groups, 4), nn.Embedding(sites, 4)
        self.head = nn.Sequential(nn.Linear(hidden + step + static + 8, 64), nn.ReLU(), nn.Dropout(dropout), nn.Linear(64, 1))

    def forward(self, past, step, static, group, site):
        _, (state, _) = self.lstm(past)
        fixed = torch.cat([state[-1], static, self.group(group), self.site(site)], 1)
        fixed = fixed[:, None].expand(-1, H, -1)
        return self.head(torch.cat([fixed, step], 2)).squeeze(2)


def _inputs(p: Panel, f: Features, origins):
    x, key, scale = f.rows(origins)
    m = len(origins) * p.y.shape[1]
    o, s = key[0].reshape(m, H)[:, 0], key[1].reshape(m, H)[:, 0]
    scale = scale.reshape(m, H)[:, 0]
    y = np.where(np.isfinite(p.y), p.y, f.mean[28])              # gaps take the recent average
    back = o[:, None] + np.arange(-LOOKBACK + 1, 1)
    weekday = (p.days[0].dayofweek + back) % 7
    past = [y[back, s[:, None]] / scale[:, None], np.sin(2 * np.pi * weekday / 7), np.cos(2 * np.pi * weekday / 7)]
    if p.temp is not None:
        past.append(p.temp[back, s[:, None]] / 15)
    x["last_year"] = np.log(x.last_year.fillna(1))
    x = x.fillna(1)
    x["h"] /= H
    step_cols = STEP_INPUTS + (WEATHER_STEP if p.temp is not None else [])
    static_cols = STATIC_INPUTS + (WEATHER_STATIC if p.temp is not None else [])
    step = x[step_cols].to_numpy().reshape(m, H, -1)
    one_hot = np.eye(7)[x.weekday.to_numpy().astype(int)].reshape(m, H, 7)
    step = np.concatenate([np.delete(step, step_cols.index("weekday"), 2), one_hot], 2)
    static = x[static_cols].to_numpy().reshape(m, H, -1)[:, 0]
    return np.stack(past, 2), step, static, f.group[s], f.site[s], scale, o, s


def lstm(p: Panel, cut, origins, dataset, hidden=48, dropout=.2, learning_rate=2e-3, epochs=40, starts=3,
         jobs=4, **_):
    torch.set_num_threads(jobs)
    f = Features(p)
    train = _inputs(p, f, np.arange(cut - H - (cut - H - LOOKBACK) // STEP[dataset] * STEP[dataset], cut - H + 1, STEP[dataset]))
    new = _inputs(p, f, origins)
    o, s, scale = train[6], train[7], train[5]
    y = p.y[o[:, None] + np.arange(1, H + 1), s[:, None]] / scale[:, None]
    known = np.isfinite(y)
    mean = [np.zeros(1), train[1].mean((0, 1)), train[2].mean(0)]
    sd = [np.ones(1), train[1].std((0, 1)) + 1e-6, train[2].std(0) + 1e-6]

    def tensors(d):
        return [torch.tensor((d[i] - mean[i]) / sd[i], dtype=torch.float32) for i in range(3)] + [
            torch.tensor(d[i], dtype=torch.long) for i in (3, 4)]

    a, b = tensors(train), tensors(new)
    target = torch.tensor(np.where(known, y, 0), dtype=torch.float32)
    mask = torch.tensor(known, dtype=torch.float32)
    # The last 60 days before the cut decide when to stop; they do not overlap the forecasts being scored.
    hold = o + H > cut - 60
    fit_rows = np.flatnonzero(o + H <= cut - 60)
    hold = np.flatnonzero(hold)
    result = 0
    for start in range(starts):
        torch.manual_seed(42 + start)
        order = np.random.default_rng(42 + start)
        net = Net(a[0].shape[2], a[1].shape[2], a[2].shape[1], f.group.max() + 1, f.site.max() + 1, hidden, dropout)
        opt = torch.optim.Adam(net.parameters(), learning_rate, weight_decay=1e-4)
        best, best_state, waited = np.inf, None, 0

        def loss(i):
            miss = (net(*(t[i] for t in a)) - target[i]) ** 2 * mask[i]
            return miss.sum() / mask[i].sum()

        for _ in range(epochs):
            net.train()
            for i in np.array_split(order.permutation(fit_rows), max(1, len(fit_rows) // 128)):
                opt.zero_grad()
                value = loss(i)
                value.backward()
                nn.utils.clip_grad_norm_(net.parameters(), 1.0)
                opt.step()
            net.eval()
            with torch.no_grad():
                now = float(loss(hold))
            if now < best - 1e-4:
                best, best_state, waited = now, {k: v.clone() for k, v in net.state_dict().items()}, 0
            else:
                waited += 1
                if waited == 6:
                    break
        net.load_state_dict(best_state)
        net.eval()
        with torch.no_grad():
            result = result + net(*b).numpy() / starts
    out = np.maximum(result * new[5][:, None], 0)
    return out.reshape(len(origins), p.y.shape[1], H)
