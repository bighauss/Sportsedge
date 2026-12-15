"""Paired, chronology-checked evaluation of a supplied CFB archive, never promotion."""
from collections import Counter, defaultdict
from hashlib import sha256
import math
from statistics import mean

from models.cfb import cfb_shared_score_challenger as S, sportsedge_cfb_model as F
from sportsedge.control_center import _utc
from sportsedge.control_center_pipeline import _json

FROZEN_SHA = "1f24cf1a925147a1601d0ba2f04ada30c4cf25173ab6df73bcb16016cff735be"
_MARKETS = {"moneyline":"home","spread":"home","total":"over","home_total":"over","away_total":"over"}
_MODELS = ("frozen","shared","baseline","draftkings")


def _points(h,a):
    return {"home":h,"away":a,"margin":h-a,"total":h+a}


def _final(game):
    try:
        f = game["final"]
        h,a = f["home"],f["away"]
        if type(h) is type(a) is int and min(h,a)>=0 and max(h,a)<=140 and h!=a:
            observed = _utc(f["observed_utc"])
            if observed > _utc(game["kickoff_utc"]):
                return (h,a),observed
    except (KeyError,ValueError,TypeError):
        pass
    return None


def _prob(d, market, line):
    c = d.price(market,_MARKETS[market],line)
    n = c["win"]+c["loss"]
    return (c["win"]/n if n else None,c["push"]/c["draws"])


def _frozen(market, line, h, a):
    m = {"moneyline":(h-a,0,F.SD_MARGIN),"spread":(h-a,-line if line is not None else 0,F.SD_MARGIN),
         "total":(h+a,line,F.SD_TOTAL),"home_total":(h,line,F.SD_TT),"away_total":(a,line,F.SD_TT)}
    return F.pgt(*m[market]),0.0


def _mk_key(q):
    if not isinstance(q,dict):
        return None
    market = q.get("market")
    if not isinstance(market,str) or market not in _MARKETS:
        return None
    line = q.get("line")
    if market=="moneyline":
        return (market,None) if line is None else None
    return market,S._line(line,signed=market=="spread")/2


def _summarize(rows):
    pushes = sum(y=="P" for _,y,_ in rows)
    # A model at P(push)=1 cannot be compared conditionally. Use the same
    # nonpush cohort for all four models, even in the equal-game view.
    decisions = [(gid,y,p) for gid,y,p in rows if y!="P"
                 and all(p[k][0] is not None for k in _MODELS)]

    def game_loss(samples, loss):
        by_game = defaultdict(list)
        for gid,p,y in samples:
            by_game[gid].append(loss(p,y))
        return mean(map(mean,by_game.values()))

    def brier(p,y):
        return (p-y)**2

    def log_loss(p,y):
        return -math.log(max(1e-12, p if y else 1-p))

    def model(label):
        all_binary = [(gid,p[label][0],y=="W") for gid,y,p in decisions]
        include_push = [(gid,p[label][1],y=="P") for gid,y,p in rows
                        if p[label][1] is not None]
        out = {}
        balanced = {"decision_games":len({gid for gid,_,_ in all_binary}),
                    "push_games":len({gid for gid,_,_ in include_push})}
        if all_binary:
            out["brier"] = mean(brier(p,y) for _,p,y in all_binary)
            out["log_loss"] = mean(log_loss(p,y) for _,p,y in all_binary)
            balanced["brier"] = game_loss(all_binary,brier)
            balanced["log_loss"] = game_loss(all_binary,log_loss)
            bins = defaultdict(list)
            for _,p,y in all_binary:
                bins[min(int(10*p),9)].append((p,y))
            out["calibration"] = [{"bin":k,"n":len(v),"mean_p":mean(p for p,_ in v),
                                   "observed":mean(y for _,y in v)} for k,v in sorted(bins.items())]
        if include_push:
            out["push_brier"] = mean(brier(p,y) for _,p,y in include_push)
            balanced["push_brier"] = game_loss(include_push,brier)
        if out:
            out.update(decisions=len(all_binary),decision_holds=len(rows)-pushes-len(all_binary),
                       push_sample=len(include_push),game_balanced=balanced)
        return out or None
    return {"pairs":len(rows),"pushes":pushes,"models":{k:model(k) for k in _MODELS}}


def _inspect(game, training, min_prior, draws, as_of):
    try:
        freeze = _utc(game["freeze_utc"])
        if freeze >= _utc(game["kickoff_utc"]) or _utc(game["forecast"]["observed_utc"]) > freeze:
            return None,"FORECAST_NOT_PRE_FREEZE"
    except (KeyError,TypeError,ValueError):
        return None,"FORECAST_NOT_PRE_FREEZE"
    if game["forecast"].get("model_sha256") != FROZEN_SHA:
        return None,"FROZEN_MODEL_PIN_MISMATCH"
    result = _final(game)
    if result is None:
        return None,"MISSING_VERIFIABLE_FINAL"
    if as_of is not None and result[1] > as_of:
        return None,"FINAL_AFTER_REPLAY_AS_OF"
    past = [score for score,when in training if when<freeze]
    if len(past)<min_prior:
        return None,"INSUFFICIENT_PRIOR_FINALS"
    f = game["forecast"]
    try:
        joint = S.simulate(f["home"],f["away"],draws=draws,
                           seed=int.from_bytes(sha256(game["game_id"].encode()).digest()[:8],"big"))
    except (ValueError,KeyError,TypeError):
        return None,"INVALID_FROZEN_FORECAST"
    score,_ = result
    return (freeze,(f["home"],f["away"]),joint,S.ScoreDistribution(past),S.ScoreDistribution([score])),None


def evaluate(raw, expected_sha256, *, min_prior=50, draws=8192, as_of_utc=None):
    """Score matched archives; caller still attests upstream evidence.

    With a replay clock, later valid freezes are reported separately rather
    than included in the as-of market census.
    """
    if not isinstance(raw,bytes) or len(raw)>64*1024*1024 or sha256(raw).hexdigest()!=expected_sha256:
        raise ValueError("BUNDLE_HASH_MISMATCH")
    if type(min_prior) is not int or min_prior<1 or type(draws) is not int or not 1<=draws<=100000:
        raise ValueError("INVALID_EVALUATION_SETTINGS")
    doc = _json(raw)
    if doc.get("schema") != 1 or not isinstance(doc.get("games"),list):
        raise ValueError("BUNDLE_SCHEMA_INVALID")
    cutoff = _utc(doc["holdout_utc"])
    as_of = _utc(as_of_utc) if as_of_utc is not None else None
    if as_of is not None and as_of < cutoff:
        raise ValueError("REPLAY_AS_OF_BEFORE_HOLDOUT")
    ids, training, test = set(),[],[]
    future_freeze_games = 0
    for g in doc["games"]:
        gid = g["game_id"]
        if not isinstance(gid,str) or not gid or gid != gid.strip():
            raise ValueError("INVALID_GAME_ID")
        if gid in ids:
            raise ValueError("DUPLICATE_GAME_ID")
        ids.add(gid)
        kickoff = _utc(g["kickoff_utc"])
        if kickoff < cutoff:
            result = _final(g)
            if result and result[1]<cutoff:
                training.append(result)
        else:
            if as_of is not None:
                try:
                    freeze = _utc(g.get("freeze_utc"))
                except (TypeError,ValueError):
                    pass  # Preserve malformed evidence in the held census.
                else:
                    if as_of < freeze < kickoff:
                        future_freeze_games += 1
                        continue
            test.append(g)
    held = Counter()
    score_holds = Counter()
    score_errors = defaultdict(lambda: defaultdict(list))
    markets = defaultdict(list)
    attempted = score_games = 0
    missing_boards = 0
    family_attempted = Counter()
    for game in test:
        board = game.get("board")
        if not isinstance(board,dict) or not isinstance(board.get("pairs"),list):
            missing_boards += 1
            quotes = []
        else:
            quotes = board["pairs"]
        declared = board.get("expected_pairs") if isinstance(board,dict) else None
        declared = declared if type(declared) is int and declared >= 0 else len(quotes)
        attempted += max(len(quotes),declared)
        for quote in quotes:
            market = quote.get("market") if isinstance(quote,dict) else None
            family_attempted[market if isinstance(market,str) and market in _MARKETS
                             else "unattributed"] += 1
        family_attempted["unattributed"] += max(0,declared-len(quotes))
        status,why = _inspect(game,training,min_prior,draws,as_of)
        if not status:
            score_holds[why] += 1
        if status:
            freeze,(h,a),joint,baseline,actual = status
            score_games += 1
            teams = {"frozen":(h,a),"shared":tuple(map(mean,zip(*joint.pairs))),
                     "baseline":tuple(map(mean,zip(*baseline.pairs)))}
            final = _points(*actual.pairs[0])
            for label, estimates in teams.items():
                for metric,p in _points(*estimates).items():
                    score_errors[label][metric].append(p-final[metric])
        if not (isinstance(board,dict) and board.get("complete") is True
                and type(board.get("expected_pairs")) is int and board["expected_pairs"] >= 0
                and declared==len(quotes)):
            held["BOARD_NOT_COMPLETE"] += max(len(quotes),declared)
            continue
        if why:
            held[why] += len(quotes)
            continue
        keys = []
        for q in quotes:
            try:
                keys.append(_mk_key(q))
            except (ValueError,TypeError):
                keys.append(None)
        counts = Counter(keys)
        for q,key in zip(quotes,keys):
            if not key:
                held["UNSUPPORTED_MARKET" if not isinstance(q,dict) or not isinstance(q.get("market"),str)
                     or q.get("market") not in _MARKETS
                     else "INVALID_MARKET_LINE"] += 1
                continue
            if counts[key] != 1:
                held["DUPLICATE_MARKET_PAIR"] += 1
                continue
            p1,p2 = q.get("price_main"),q.get("price_complement")
            if q.get("book") not in ("DK","DraftKings") or any(
                    type(p) is not int or not 100<=abs(p)<=100000 for p in (p1,p2)):
                held["MALFORMED_OR_ONE_SIDED_QUOTE"] += 1
                continue
            try:
                valid = _utc(q["captured_utc"])<=freeze
            except (KeyError,TypeError,ValueError):
                valid = False
            if not valid:
                held["QUOTE_NOT_PRE_FREEZE"] += 1
                continue
            market,line = key
            y = actual.price(market,_MARKETS[market],line)
            outcome = "W" if y["win"] else "P" if y["push"] else "L"
            markets[market].append((game["game_id"],outcome,{"frozen":_frozen(market,line,h,a),
                "shared":_prob(joint,market,line),"baseline":_prob(baseline,market,line),
                "draftkings":(F.novig(p1,p2)[0],None)}))
    scored = sum(map(len,markets.values()))
    family_coverage = {}
    for market in (*_MARKETS,"unattributed"):
        n_scored = len(markets.get(market,()))
        n_attempted = family_attempted[market]
        family_coverage[market] = {"attempted_pairs":n_attempted,"scored_pairs":n_scored,
                                   "held_pairs":n_attempted-n_scored}
    assert sum(family_attempted.values())==attempted
    assert scored+sum(held.values())==attempted
    return {"status":"MATCHED_RESEARCH_NOT_VALIDATED","source_authenticated":False,
            "bundle_sha256":expected_sha256,"holdout_utc":cutoff,"as_of_utc":as_of,"missing_boards":missing_boards,
            "future_freeze_games":future_freeze_games,
            "coverage":{"attempted_pairs":attempted,"scored_pairs":scored,
                        "held_pairs":attempted-scored,"attempted_games":len(test),"score_games":score_games},
            "family_coverage":family_coverage,
            "reason_counts":{k:v for k,v in sorted(held.items()) if v},"score_holds":dict(score_holds),
            "scores":{k:{kind:{"mae":mean(map(abs,errors)),"bias":mean(errors),"n":len(errors)}
                         for kind,errors in v.items()} for k,v in score_errors.items()},
            "markets":{k:_summarize(v) for k,v in markets.items()},"official_counted":0}
