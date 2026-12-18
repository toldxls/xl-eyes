"""The release script (packaging/release.py): what it refuses, and that `main` and "Latest" move only at the end.

Its rules are functions of facts passed in — a list of releases, a run's jobs, a release's files — so they are tried
here without GitHub. What only a real release can show (the pushes themselves) is shown by a release candidate.
"""
import importlib.util, os, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('release_script', os.path.join(ROOT, 'packaging', 'release.py'))
R = importlib.util.module_from_spec(spec); spec.loader.exec_module(R)


def rel(tag, pre=False, draft=False, files='all'):
    v = tag.lstrip('v')
    names = [R.wheel_name(v), 'SHA256SUMS.txt', 'SHA256SUMS-packaged.txt'] + ['xl-eyes-%s%s' % (v, s) for s in R.BUILDS]
    if files != 'all':
        names = [n for n in names if files in n]
    return {'tag_name': tag, 'prerelease': pre, 'draft': draft, 'assets': [{'name': n, 'digest': 'sha256:' + '1' * 64} for n in names]}


def jobs(**over):
    """The jobs of a gate that passed whole."""
    names = (['windows-x64', 'macos-arm64', 'macos-x86_64'] + ['unit suite, pinned libraries (%s)' % n for n in ('windows-x64', 'macos-arm64', 'macos-x86_64')]
             + ['command line (%s)' % x for x in ('ubuntu-24.04, 3.9', 'ubuntu-latest, 3.12', 'ubuntu-latest, 3.14', 'windows-latest, 3.9', 'windows-latest, 3.12', 'windows-latest, 3.14', 'macos-latest, 3.12')]
             + ['upgrade from %s' % x for x in ('latest (ubuntu-latest)', 'latest (windows-latest)', 'v0.11.0 (ubuntu-latest)', 'v0.11.0 (windows-latest)')]
             + ['unit suite (ci.yml) / build (%s)' % x for x in ('3.9', '3.11', '3.12')]
             + ['the wheel', 'held as a pre-release', 'attach', 'self-update / windows-x64', 'self-update / macos-arm64', 'self-update / macos-x86_64', 'self-update / command line', 'every check passed'])
    out = [{'name': n, 'status': 'completed', 'conclusion': 'success'} for n in names]
    out += [{'name': n, 'status': 'completed', 'conclusion': 'skipped'} for n in ('the packaged files, as a set (a rehearsal)', 'the newest release with builds', 'self-update-rehearsal')]
    for j in out:
        if j['name'] in over:
            j['conclusion'] = over[j['name']]
    return out


RUN = {'id': 7, 'run_number': 3, 'name': 'Packaged builds', 'head_sha': 'a' * 40, 'status': 'completed', 'conclusion': 'success'}


class Rules(unittest.TestCase):
    def test_a_build_to_update_from_passed_its_gate(self):
        rels = [rel('v0.23.0rc5', pre=True), rel('v0.23.0rc6', pre=True), rel('v0.23.0', pre=True), rel('v0.23.1', draft=True), rel('v0.22.1'), rel('v0.23.0rc4', pre=True)]
        # 0.23.0 is a FINAL version still held as a pre-release: its gate failed or has not ended — not a build to update from
        self.assertEqual(R.older(rels, 'v0.24.0', '-windows-x64.zip'), ('v0.23.0rc6', 'xl-eyes-0.23.0rc6-windows-x64.zip'))
        self.assertEqual(R.older(rels, 'v0.23.0rc6', 'wheel'), ('v0.23.0rc5', 'pxrd_review-0.23.0rc5-py3-none-any.whl'))
        self.assertIsNone(R.older(rels, 'v0.23.0rc5', '-windows-x64.zip'))            # nothing below it can update itself (rc4 could not send a token; 0.22.1 not at all)
        self.assertEqual(R.older(rels + [rel('v0.23.0', pre=False)], 'v0.24.0', 'wheel')[0], 'v0.23.0')   # … passed and marked: it is one
        self.assertIsNone(R.older([rel('v0.23.0rc6', pre=True, files='.whl')], 'v0.24.0', '-macos-arm64.dmg'))   # the file for THIS system must be there
        self.assertEqual(R.older(rels, 'v0.24.0', 'windows-x64.zip'), R.older(rels, 'v0.24.0', '-windows-x64.zip'))   # with its dash or without
        self.assertEqual(R.newest(rels), 'v0.23.0rc6')
        # as the workflows ask, on a command line: the answer on one line, nothing when there is none
        out = []
        with mock.patch.object(R, 'releases', return_value=rels), mock.patch.object(R.sys.stdout, 'write', out.append):
            self.assertEqual(R.main(['older', 'v0.24.0', 'macos-arm64.dmg']), 0); self.assertEqual(R.main(['older', 'v0.23.0rc5', 'wheel']), 0); self.assertEqual(R.main(['newest']), 0)
        self.assertEqual(out, ['v0.23.0rc6 xl-eyes-0.23.0rc6-macos-arm64.dmg\n', '\n', 'v0.23.0rc6\n'])
        self.assertIsNone(R.newest([rel('v0.23.0rc6', pre=True, files='windows'), rel('v0.22.1')]))       # all four builds, or it is not rehearsed against

    def test_a_commit_to_release(self):
        ok = dict(dirty=[], published=[rel('v0.22.1'), rel('v0.23.0rc6', pre=True)], main_is_behind=True, tag_exists=False)
        self.assertEqual(R.check_start('0.23.0', **ok), [])
        self.assertEqual(R.check_start('0.23.0rc7', **ok), [])
        self.assertEqual(R.check_start('0.22.2', **ok), [])                           # a candidate above it does not block a release below it
        for change, why in ((dict(dirty=[' M x.py']), 'not committed'), (dict(tag_exists=True), 'exists already'), (dict(main_is_behind=False), 'fast-forwarded'),
                            (dict(published=[rel('v0.23.0')]), 'not newer than')):
            got = R.check_start('0.23.0', **dict(ok, **change))
            self.assertEqual(len(got), 1, got); self.assertIn(why, got[0])
        for bad in ('0.23', 'v0.23.0', '0.23.0.dev1', '0.23.0+local', 'main'):
            self.assertTrue(any('not a version' in w for w in R.check_start(bad, **ok)), bad)
        self.assertTrue(R.check_start('0.22.1', **ok)); self.assertTrue(R.check_start('0.22.0', **ok))   # the same number, a lower one

    def test_the_gate_clears_a_release_only_whole(self):
        sha = 'a' * 40
        self.assertEqual(R.judge_run(RUN, jobs(), sha), [])
        self.assertTrue(R.judge_run(None, [], sha))
        for change, why in ((dict(head_sha='b' * 40), 'the tag names'), (dict(status='in_progress', conclusion=None), 'not finished'), (dict(conclusion='failure'), 'ended failure')):
            self.assertTrue(any(why in w for w in R.judge_run(dict(RUN, **change), jobs(), sha)), why)
        # one job failed, cancelled, skipped or missing — whichever it is — and the release is not cleared
        for name in ('macos-arm64', 'the wheel', 'attach', 'self-update / command line', 'unit suite (ci.yml) / build (3.9)', 'held as a pre-release', 'every check passed'):
            for bad in ('failure', 'cancelled', 'skipped', None):
                self.assertTrue(any(name in w for w in R.judge_run(RUN, jobs(**{name: bad}), sha)), (name, bad))
            missing = [j for j in jobs() if j['name'] != name]
            self.assertTrue(R.judge_run(RUN, missing, sha), name)
        self.assertTrue(R.judge_run(RUN, jobs() + [{'name': 'a job nobody listed', 'conclusion': 'failure'}], sha))
        self.assertTrue(R.judge_run(RUN, jobs() + [{'name': 'a job nobody listed', 'conclusion': 'skipped'}], sha))   # skipped is allowed to the rehearsal jobs only

    def test_the_files_are_the_gates(self):
        v = '0.23.0'; names = [R.wheel_name(v)] + ['xl-eyes-%s%s' % (v, s) for s in R.BUILDS]
        sums = '%s  %s\n' % ('1' * 64, names[0]); packed = ''.join('%s  %s\n' % ('1' * 64, n) for n in names[1:])
        digests = {n: '1' * 64 for n in names}
        self.assertEqual(R.judge_release(rel('v' + v, pre=True), v, sums, packed, digests), [])
        self.assertTrue(any('missing' in w for w in R.judge_release(rel('v' + v, files='.whl'), v, sums, packed, digests)))
        extra = rel('v' + v); extra['assets'].append({'name': 'something-else.zip'})
        self.assertTrue(any('not the gate' in w for w in R.judge_release(extra, v, sums, packed, digests)))
        self.assertTrue(any('no published SHA-256' in w for w in R.judge_release(rel('v' + v), v, '', packed, digests)))
        self.assertTrue(any('its bytes are' in w for w in R.judge_release(rel('v' + v), v, sums, packed, dict(digests, **{names[2]: '2' * 64}))))
        self.assertTrue(any('its bytes are' in w for w in R.judge_release(rel('v' + v), v, sums, packed, {})))     # a file whose bytes could not be told is not vouched for


class Finish(unittest.TestCase):
    """`main` and "Latest" move together, last, and only for a final version whose gate passed."""
    def run_finish(self, version, why=(), prerelease=True, latest='v0.22.1', main_behind=True, dry=False):
        done = []
        state = {'latest': latest, 'main': 'c' * 40}
        def sh(*cmd, check=True, cwd=None):
            done.append(cmd)
            if cmd[:2] == ('git', 'push'):
                state['main'] = 'a' * 40
            if cmd[:3] == ('gh', 'release', 'edit'):
                state['latest'] = cmd[3]
            if cmd[:2] == ('git', 'merge-base'):
                return mock.Mock(returncode=0 if main_behind else 1, stdout='')
            if cmd[:2] == ('git', 'rev-parse'):
                return mock.Mock(returncode=0, stdout='a' * 40 + '\n')
            return '' if check else mock.Mock(returncode=0, stdout='')
        api = lambda path: {'tag_name': state['latest']} if path == 'releases/latest' else {'sha': state['main']}
        gate = lambda v: ({'prerelease': prerelease}, 'a' * 40, RUN, jobs(), list(why))
        out = []
        with mock.patch.object(R, 'sh', sh), mock.patch.object(R, 'api', api), mock.patch.object(R, 'gate_state', gate), mock.patch('builtins.print', lambda *a, **k: out.append(' '.join(str(x) for x in a))):
            rc = R.main(['finish', version] + (['--dry-run'] if dry else []))
        moved = [c for c in done if c[:2] == ('git', 'push') or c[:3] == ('gh', 'release', 'edit')]
        return rc, moved, '\n'.join(out)

    def test_a_final_version_moves_main_then_is_marked(self):
        rc, moved, out = self.run_finish('0.23.0')
        self.assertEqual(rc, 0, out)
        self.assertEqual(moved, [('git', 'push', 'origin', 'a' * 40 + ':refs/heads/main'),
                                 ('gh', 'release', 'edit', 'v0.23.0', '--repo', R.REPO, '--prerelease=false', '--latest')])   # in this order, nothing forced
        self.assertIn('every install is offered it now', out)

    def test_nothing_moves_otherwise(self):
        for kw, why in ((dict(why=['macos-arm64: failure']), 'macos-arm64: failure'), (dict(prerelease=False), 'not a pre-release any more'),
                        (dict(main_behind=False), 'no longer an ancestor'), (dict(latest='v0.23.0'), 'backwards'), (dict(latest='v0.24.0'), 'backwards')):
            rc, moved, out = self.run_finish('0.23.0', **kw)
            self.assertEqual((rc, moved), (1, []), kw); self.assertIn(why, out); self.assertIn('nothing was moved or marked', out)
        rc, moved, out = self.run_finish('0.23.0rc7')
        self.assertEqual((rc, moved), (0, [])); self.assertIn('left a pre-release, main not moved', out)   # a candidate: checked the same, then left
        rc, moved, out = self.run_finish('0.23.0', dry=True)
        self.assertEqual((rc, moved), (0, [])); self.assertIn('would now', out)


if __name__ == '__main__':
    unittest.main()
