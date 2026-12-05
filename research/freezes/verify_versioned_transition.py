#!/usr/bin/env python3
"""Verify approved CBB research-code identity transition; never rewrite Nov 15 freeze."""
from __future__ import annotations
import copy
import json
import subprocess
from pathlib import Path
from verify_code_freezes import FreezeViolation, git_blob_digest, verify, unique_pairs, reject_constant

ROOT = Path(__file__).resolve().parents[2]
BASELINE_COMMIT = '29c85365e27665f16ba378cf2c7fc9c81f5754c1'
LEGACY_MANIFEST_BLOB = 'fd90e7d493739584bf59bd9d81a69f4174f119e8'
TRANSITIONS = (
    ('CBB', 'models/cbb/sportsedge_cbb_model.py',
     'f02dd29ef444f49cdf4560a86d5b8a517519081d',
     '8bbe83b7a17d184b3521094b40e00be66ba0f852',
     '45f44c08d5e735bad842e64f336328d078b0765b', 292),
    ('MLB', 'models/mlb/sportsedge_mlb_model.py',
     'bdedf10c09c307ee51fcec0f7da32cb4fa7974b8',
     '3f630532e9ff499912bc06041906d3b7c11d9887',
     '85adaf523dbc46b6a7839151d5593c1ceade2be9', 293),
    ('NBA', 'models/nba/sportsedge_nba_model.py',
     '0036cb9a2a7eff9fed9b175a0175a963d20e6b3e',
     'da0c1503af5ed9ad548d1458588505f695b749e5',
     '098c92bfd538fbb664b1c8eccccf61779cabe2b2', 294),
)
LEGACY = Path(__file__).with_name('frozen_baselines_20261115.json')
TRANSITION = Path(__file__).with_name('code_identity_transitions_20261118.json')
# Round 2 (owner decision 2026-11-28): chained on the round-1 candidates, never on the
# original freeze. Each entry's "original" is the round-1 approved candidate blob.
TRANSITIONS_2 = (
    ('MLB', 'models/mlb/sportsedge_mlb_model.py',
     '3f630532e9ff499912bc06041906d3b7c11d9887',
     '30c6cb3355ac5f6b6cbb018729c4fdc41255e057',
     'b73874a2ecf8d558780bacf6b636b70e409f2cb4', 446),
    ('NBA', 'models/nba/sportsedge_nba_model.py',
     'da0c1503af5ed9ad548d1458588505f695b749e5',
     'b353de86445188288cab4050f6cae13eee76bff6',
     '8537ae481a34fa6972a67389a6ac75172ee1f59c', 460),
)
TRANSITION_2 = Path(__file__).with_name('code_identity_transitions_20261128.json')
# Round 3 (owner decision 2026-12-05, #57 c7437746633): the pin MOVES to a new successor file;
# the frozen predecessor file keeps its bytes. (sport, old_path, old_blob, new_path, new_blob, commit)
TRANSITIONS_3 = (
    ('PGA', 'models/pga/tournament_sim.py', '0d9ff5535eb5e4c7eabf16de6b929293b3f96e79',
     'models/pga/tournament_sim_v2.py', 'daa91e406d5f87dac7930d42a7da966197a05915',
     '81a4b6dba7ea9232b11e541f00f0e205f9e7276e'),
)
TRANSITION_3 = Path(__file__).with_name('code_identity_transitions_20261205.json')
# Round 4 (owner decision 2026-12-05, #57 c7437919847): re-pin CBB at the #630 display-only bytes.
# (sport, path, old_blob, new_blob, introducing_commit, pr, functions that must be byte-identical)
TRANSITIONS_4 = (
    ('CBB', 'models/cbb/sportsedge_cbb_model.py',
     '8bbe83b7a17d184b3521094b40e00be66ba0f852',
     '40a05593e621965b2ac3b2cbcecbf771933d35a5',
     'dfb7fb6873d9dfde26a6f56e69487ef4c0dc0867', 630, ('project_game',)),
)
TRANSITION_4 = Path(__file__).with_name('code_identity_transitions_20261205_cbb.json')

def checked_manifest(legacy: dict, transition: dict, raw_legacy: bytes) -> dict:
    """Authorize exactly three reviewed research-code identities, in memory only."""
    if git_blob_digest(raw_legacy) != LEGACY_MANIFEST_BLOB:
        raise FreezeViolation('ORIGINAL_FREEZE_MANIFEST_MODIFIED')
    if (legacy.get('schema') != 'sportsedge-research-code-freezes-v1'
            or legacy.get('baseline_commit') != BASELINE_COMMIT
            or legacy.get('recorded_ct') != '2026-11-15'):
        raise FreezeViolation('ORIGINAL_FREEZE_MANIFEST_METADATA_INVALID')
    expected = {
        'schema': 'sportsedge-code-identity-transitions-v1',
        'original_baseline_commit': BASELINE_COMMIT,
        'original_manifest_git_blob_sha1': LEGACY_MANIFEST_BLOB,
        'owner_decision': 'VERSIONED_RESEARCH_CANDIDATES_ONLY',
        'frozen_engine_v5_unchanged': True,
        'official_counted': 0,
        'approved_stake_u': 0,
        'candidates': [
            {'sport': sport, 'path': path, 'original_git_blob_sha1': old,
             'approved_candidate_git_blob_sha1': new,
             'first_introducing_commit': commit, 'change_pr': pr}
            for sport, path, old, new, commit, pr in TRANSITIONS
        ],
    }
    if transition != expected:
        raise FreezeViolation('UNAUTHORIZED_OR_UNVERSIONED_CODE_TRANSITION')
    candidate = copy.deepcopy(legacy)
    for sport, path, old, new, commit, pr in TRANSITIONS:
        if candidate.get('sports', {}).get(sport, {}).get('sources', {}).get(path) != old:
            raise FreezeViolation('ORIGINAL_CODE_FREEZE_PIN_INVALID:' + sport)
        candidate['sports'][sport]['sources'][path] = new
    return candidate

def checked_round2(candidate: dict, transition2: dict) -> dict:
    """Apply exactly the round-2 owner-approved identities on top of round 1."""
    expected = {
        'schema': 'sportsedge-code-identity-transitions-v1',
        'original_baseline_commit': BASELINE_COMMIT,
        'original_manifest_git_blob_sha1': LEGACY_MANIFEST_BLOB,
        'prior_transition': TRANSITION.name,
        'owner_decision': 'VERSIONED_RESEARCH_CANDIDATES_ONLY',
        'owner_decision_record': transition2.get('owner_decision_record'),
        'frozen_engine_v5_unchanged': True,
        'official_counted': 0,
        'approved_stake_u': 0,
        'candidates': [
            {'sport': sport, 'path': path, 'original_git_blob_sha1': old,
             'approved_candidate_git_blob_sha1': new,
             'first_introducing_commit': commit, 'change_pr': pr}
            for sport, path, old, new, commit, pr in TRANSITIONS_2
        ],
    }
    rec = transition2.get('owner_decision_record')
    if not isinstance(rec, str) or not rec.strip() or transition2 != expected:
        raise FreezeViolation('UNAUTHORIZED_OR_UNVERSIONED_CODE_TRANSITION_2')
    out = copy.deepcopy(candidate)
    for sport, path, old, new, commit, pr in TRANSITIONS_2:
        if out.get('sports', {}).get(sport, {}).get('sources', {}).get(path) != old:
            raise FreezeViolation('ROUND1_CANDIDATE_PIN_INVALID:' + sport)
        out['sports'][sport]['sources'][path] = new
    return out


def checked_round3(candidate: dict, transition3: dict) -> dict:
    """Move exactly the round-3 owner-approved pins to their successor files."""
    expected = {
        'schema': 'sportsedge-code-identity-transitions-v1',
        'original_baseline_commit': BASELINE_COMMIT,
        'original_manifest_git_blob_sha1': LEGACY_MANIFEST_BLOB,
        'prior_transition': TRANSITION_2.name,
        'owner_decision': 'VERSIONED_RESEARCH_CANDIDATES_ONLY',
        'owner_decision_record': transition3.get('owner_decision_record'),
        'frozen_engine_v5_unchanged': True,
        'official_counted': 0,
        'approved_stake_u': 0,
        'candidates': [
            {'sport': sport, 'path': old_path, 'original_git_blob_sha1': old,
             'successor_path': new_path, 'approved_candidate_git_blob_sha1': new,
             'first_introducing_commit': commit, 'change_pr': None}
            for sport, old_path, old, new_path, new, commit in TRANSITIONS_3
        ],
    }
    rec = transition3.get('owner_decision_record')
    if not isinstance(rec, str) or not rec.strip() or transition3 != expected:
        raise FreezeViolation('UNAUTHORIZED_OR_UNVERSIONED_CODE_TRANSITION_3')
    out = copy.deepcopy(candidate)
    for sport, old_path, old, new_path, new, commit in TRANSITIONS_3:
        src = out.get('sports', {}).get(sport, {}).get('sources', {})
        if src.get(old_path) != old or new_path in src:
            raise FreezeViolation('ROUND2_PIN_INVALID_3:' + sport)
        del src[old_path]
        src[new_path] = new
    return out


def _check_round3(repo: Path) -> None:
    for sport, old_path, old, new_path, new, commit in TRANSITIONS_3:
        if git_blob_digest(_git(repo, 'show', BASELINE_COMMIT + ':' + old_path)) != old:
            raise FreezeViolation('HISTORICAL_BASELINE_BYTES_MISMATCH_3:' + sport)
        if git_blob_digest(_git(repo, 'show', commit + ':' + new_path)) != new:
            raise FreezeViolation('INTRODUCING_COMMIT_BYTES_MISMATCH_3:' + sport)
        _git(repo, 'merge-base', '--is-ancestor', commit, 'HEAD')
        parents = _git(repo, 'rev-list', '--parents', '-n', '1', commit).decode('ascii').split()
        if len(parents) < 2 or parents[0] != commit:
            raise FreezeViolation('INTRODUCING_COMMIT_PARENTS_UNVERIFIABLE_3:' + sport)
        for parent in parents[1:]:
            listed = _git(repo, 'ls-tree', '--name-only', parent, '--', new_path).strip()
            if listed:
                raise FreezeViolation('NOT_FIRST_INTRODUCING_COMMIT_3:' + sport)
            if git_blob_digest(_git(repo, 'show', parent + ':' + old_path)) != old:
                raise FreezeViolation('PREDECESSOR_CHANGED_BEFORE_SUCCESSOR_3:' + sport)


def checked_round4(candidate: dict, transition4: dict) -> dict:
    """Apply exactly the round-4 owner-approved identity on top of round 3."""
    expected = {
        'schema': 'sportsedge-code-identity-transitions-v1',
        'original_baseline_commit': BASELINE_COMMIT,
        'original_manifest_git_blob_sha1': LEGACY_MANIFEST_BLOB,
        'prior_transition': TRANSITION_3.name,
        'owner_decision': 'VERSIONED_RESEARCH_CANDIDATES_ONLY',
        'owner_decision_record': transition4.get('owner_decision_record'),
        'frozen_engine_v5_unchanged': True,
        'official_counted': 0,
        'approved_stake_u': 0,
        'candidates': [
            {'sport': sport, 'path': path, 'original_git_blob_sha1': old,
             'approved_candidate_git_blob_sha1': new, 'first_introducing_commit': commit,
             'change_pr': pr, 'unchanged_functions_required': list(fns)}
            for sport, path, old, new, commit, pr, fns in TRANSITIONS_4
        ],
    }
    rec = transition4.get('owner_decision_record')
    if not isinstance(rec, str) or not rec.strip() or transition4 != expected:
        raise FreezeViolation('UNAUTHORIZED_OR_UNVERSIONED_CODE_TRANSITION_4')
    out = copy.deepcopy(candidate)
    for sport, path, old, new, commit, pr, fns in TRANSITIONS_4:
        src = out.get('sports', {}).get(sport, {}).get('sources', {})
        if src.get(path) != old:
            raise FreezeViolation('ROUND3_PIN_INVALID_4:' + sport)
        src[path] = new
    return out


def _function_sources(text: str) -> dict:
    import ast
    tree = ast.parse(text)
    return {n.name: ast.get_source_segment(text, n) for n in tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}


def _check_round4(repo: Path) -> None:
    for sport, path, old, new, commit, pr, fns in TRANSITIONS_4:
        introduced = _git(repo, 'show', commit + ':' + path)
        if git_blob_digest(introduced) != new:
            raise FreezeViolation('INTRODUCING_COMMIT_BYTES_MISMATCH_4:' + sport)
        _git(repo, 'merge-base', '--is-ancestor', commit, 'HEAD')
        parents = _git(repo, 'rev-list', '--parents', '-n', '1', commit).decode('ascii').split()
        if len(parents) < 2 or parents[0] != commit or new == old:
            raise FreezeViolation('INTRODUCING_COMMIT_PARENTS_UNVERIFIABLE_4:' + sport)
        after = _function_sources(introduced.decode('utf-8'))
        for parent in parents[1:]:
            before_bytes = _git(repo, 'show', parent + ':' + path)
            if git_blob_digest(before_bytes) != old:
                raise FreezeViolation('NOT_FIRST_INTRODUCING_COMMIT_4:' + sport)
            before = _function_sources(before_bytes.decode('utf-8'))
            for fn in fns:
                if fn not in before or before.get(fn) != after.get(fn):
                    raise FreezeViolation('PRICING_FUNCTION_CHANGED_4:' + sport + ':' + fn)


def apply_approved_transitions(manifest: dict) -> dict:
    """In-memory, report-only view: replace a pin only where it equals the exact approved
    predecessor blob. Used by the whole-repo report; CI provenance stays in run()."""
    out = copy.deepcopy(manifest)
    for rows in (TRANSITIONS, TRANSITIONS_2):
        for sport, path, old, new, commit, pr in rows:
            src = out.get('sports', {}).get(sport, {}).get('sources', {})
            if src.get(path) == old:
                src[path] = new
    for sport, old_path, old, new_path, new, commit in TRANSITIONS_3:
        src = out.get('sports', {}).get(sport, {}).get('sources', {})
        if src.get(old_path) == old and new_path not in src:
            del src[old_path]
            src[new_path] = new
    for sport, path, old, new, commit, pr, fns in TRANSITIONS_4:
        src = out.get('sports', {}).get(sport, {}).get('sources', {})
        if src.get(path) == old:
            src[path] = new
    return out


def _git(repo: Path, *args: str) -> bytes:
    try:
        return subprocess.check_output(['git', '-C', str(repo), *args], stderr=subprocess.PIPE)
    except (OSError, subprocess.CalledProcessError) as e:
        raise FreezeViolation('UNVERIFIABLE_GIT_PROVENANCE:' + ' '.join(args[:2])) from e

def check_provenance(repo: Path) -> None:
    """Validate both frozen and introduced Git objects for each changed sport."""
    _check_round(repo, TRANSITIONS, BASELINE_COMMIT)


def _check_round2(repo: Path) -> None:
    for sport, path, old, new, commit, pr in TRANSITIONS_2:
        introduced = _git(repo, 'show', commit + ':' + path)
        if git_blob_digest(introduced) != new:
            raise FreezeViolation('INTRODUCING_COMMIT_BYTES_MISMATCH_2:' + sport)
        _git(repo, 'merge-base', '--is-ancestor', commit, 'HEAD')
        parents = _git(repo, 'rev-list', '--parents', '-n', '1', commit).decode('ascii').split()
        if len(parents) < 2 or parents[0] != commit or new == old:
            raise FreezeViolation('INTRODUCING_COMMIT_PARENTS_UNVERIFIABLE_2:' + sport)
        for parent in parents[1:]:
            if git_blob_digest(_git(repo, 'show', parent + ':' + path)) != old:
                raise FreezeViolation('NOT_FIRST_INTRODUCING_COMMIT_2:' + sport)


def _check_round(repo: Path, rows, baseline: str) -> None:
    for sport, path, old, new, commit, pr in rows:
        original = _git(repo, 'show', baseline + ':' + path)
        introduced = _git(repo, 'show', commit + ':' + path)
        if git_blob_digest(original) != old:
            raise FreezeViolation('HISTORICAL_BASELINE_BYTES_MISMATCH:' + sport)
        if git_blob_digest(introduced) != new:
            raise FreezeViolation('INTRODUCING_COMMIT_BYTES_MISMATCH:' + sport)
        _git(repo, 'merge-base', '--is-ancestor', BASELINE_COMMIT, commit)
        _git(repo, 'merge-base', '--is-ancestor', commit, 'HEAD')
        # A descendant that merely *contains* the candidate is not the first
        # introducing commit. Require the file to be at the original frozen
        # blob in every immediate parent and changed at the nominated commit.
        # For merges, checking every parent avoids an ambiguous first-parent
        # assumption. If any parent differs, refuse rather than guess.
        parents = _git(repo, 'rev-list', '--parents', '-n', '1', commit).decode('ascii').split()
        if len(parents) < 2 or parents[0] != commit:
            raise FreezeViolation('INTRODUCING_COMMIT_PARENTS_UNVERIFIABLE:' + sport)
        if new == old:
            raise FreezeViolation('INTRODUCING_COMMIT_NO_SOURCE_CHANGE:' + sport)
        for parent in parents[1:]:
            parent_bytes = _git(repo, 'show', parent + ':' + path)
            if git_blob_digest(parent_bytes) != old:
                raise FreezeViolation('NOT_FIRST_INTRODUCING_COMMIT:' + sport)

def run(repo: Path = ROOT, legacy_path: Path = LEGACY, transition_path: Path = TRANSITION) -> dict:
    raw = legacy_path.read_bytes()
    legacy = json.loads(raw, object_pairs_hook=unique_pairs, parse_constant=reject_constant)
    transition = json.loads(transition_path.read_bytes(), object_pairs_hook=unique_pairs, parse_constant=reject_constant)
    transition2 = json.loads(TRANSITION_2.read_bytes(), object_pairs_hook=unique_pairs, parse_constant=reject_constant)
    transition3 = json.loads(TRANSITION_3.read_bytes(), object_pairs_hook=unique_pairs, parse_constant=reject_constant)
    transition4 = json.loads(TRANSITION_4.read_bytes(), object_pairs_hook=unique_pairs, parse_constant=reject_constant)
    candidate = checked_round4(checked_round3(checked_round2(checked_manifest(legacy, transition, raw), transition2), transition3), transition4)
    check_provenance(repo)
    _check_round2(repo)
    _check_round3(repo)
    _check_round4(repo)
    report = verify(candidate, repo)
    return {**report, 'status': 'VERSIONED_CODE_IDENTITY_ONLY_PAPER_0U',
            'legacy_manifest_unchanged': True,
            'candidate_changes': [
                {'sport': sport, 'original_git_blob_sha1': old,
                 'candidate_git_blob_sha1': new, 'introducing_commit': commit}
                for sport, path, old, new, commit, pr in (*TRANSITIONS, *TRANSITIONS_2)
            ] + [
                {'sport': sport, 'original_git_blob_sha1': old, 'candidate_git_blob_sha1': new,
                 'introducing_commit': commit, 'successor_path': new_path}
                for sport, old_path, old, new_path, new, commit in TRANSITIONS_3
            ] + [
                {'sport': sport, 'original_git_blob_sha1': old, 'candidate_git_blob_sha1': new,
                 'introducing_commit': commit}
                for sport, path, old, new, commit, pr, fns in TRANSITIONS_4
            ],
            'source_authenticated': False, 'model_release_certified': False}


if __name__ == '__main__':
    print(json.dumps(run(), sort_keys=True))
