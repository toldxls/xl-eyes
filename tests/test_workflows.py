"""The release gate's own files, checked before they are pushed — a workflow is otherwise first run by GitHub, minutes
later, on a release. What is held here: every file parses and every bash step is valid bash; every action is named by
its exact commit and no checkout leaves credentials behind; nothing but the two jobs that must can write to the
repository, and no job marks a release Latest or pushes main (packaging/release.py finish does, and only it); the files
are attached only after every check; and the job names that `release.py finish` insists on are the names this workflow
gives its jobs.
"""
import importlib.util, itertools, os, re, shutil, subprocess, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FLOWS = os.path.join(ROOT, '.github', 'workflows')
try:
    import yaml
except ImportError:                                           # not one of the tool's libraries: where it is absent the text checks still run
    yaml = None


def text(name):
    with open(os.path.join(FLOWS, name), encoding='utf-8') as f:
        return f.read()


def names():
    return sorted(n for n in os.listdir(FLOWS) if n.endswith(('.yml', '.yaml')))


class Text(unittest.TestCase):
    def test_every_action_is_named_by_its_commit(self):
        for n in names():
            for ln in text(n).splitlines():
                m = re.match(r'\s*(?:- )?uses:\s*(\S+)', ln)
                if not m or m.group(1).startswith('./'):
                    continue
                self.assertRegex(m.group(1), r'^[\w.-]+/[\w./-]+@[0-9a-f]{40}$', '%s: %s — a tag can be moved to other code; name the commit (and the tag in a comment)' % (n, ln.strip()))
                self.assertRegex(ln, r'#\s*v\d', '%s: %s — say which version that commit is' % (n, ln.strip()))

    def test_no_checkout_leaves_its_credentials_in_the_folder(self):
        for n in names():
            lines = text(n).splitlines()
            for i, ln in enumerate(lines):
                if 'uses: actions/checkout@' in ln:
                    self.assertIn('persist-credentials: false', ' '.join(lines[i + 1:i + 4]), '%s line %d' % (n, i + 1))

    def test_nothing_here_marks_a_release_latest_or_moves_main(self):
        for n in names():
            body = '\n'.join(ln for ln in text(n).splitlines() if not ln.strip().startswith('#'))
            self.assertNotRegex(body, r'--latest\b', n)
            self.assertNotRegex(body, r'git\s+push', n)
            self.assertNotIn('continue-on-error', body, n)
            self.assertNotRegex(body, r'\balways\(\)', n)
        with open(os.path.join(ROOT, 'packaging', 'release.py'), encoding='utf-8') as f:
            finish = f.read()
        self.assertIn("'--prerelease=false', '--latest'", finish); self.assertIn("'%s:refs/heads/main' % sha", finish)    # the one place both are done


@unittest.skipUnless(yaml, 'PyYAML is not installed')
class Parsed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.flows = {n: yaml.safe_load(text(n)) for n in names()}
        cls.gate = cls.flows['packaged-builds.yml']['jobs']

    def test_every_need_is_a_job(self):
        for n, flow in self.flows.items():
            for jid, job in flow['jobs'].items():
                needs = job.get('needs') or []
                for need in ([needs] if isinstance(needs, str) else needs):
                    self.assertIn(need, flow['jobs'], '%s: %s needs %s' % (n, jid, need))

    def test_the_files_are_attached_only_after_every_check_and_cleared_only_after_the_update_was_tried(self):
        self.assertEqual(set(self.gate['attach']['needs']), {'hold', 'build', 'pinned-unit', 'command-line', 'upgrade', 'unit', 'wheel'})
        self.assertEqual(set(self.gate['rehearse']['needs']), set(self.gate['attach']['needs']) - {'hold'})
        self.assertEqual(set(self.gate['ready']['needs']), {'attach', 'self-update'})
        self.assertEqual(self.gate['self-update']['needs'], 'attach')
        for jid in ('hold', 'attach', 'self-update', 'ready'):
            self.assertEqual(self.gate[jid].get('if'), "github.event_name == 'release'", jid)
        for jid in ('command-line', 'upgrade', 'wheel'):
            self.assertIsNone(self.gate[jid].get('if'), '%s must run for every event: attach waits for it' % jid)
        # the two that install by hash sit out the Monday run and nothing else: attach still waits for them on a release
        for jid in ('build', 'pinned-unit'):
            self.assertEqual(self.gate[jid].get('if'), "github.event_name != 'schedule'", jid)

    def test_a_run_asks_for_one_apple_silicon_mac(self):
        # every job that asks for one of GitHub's Apple-silicon machines is a chance of never being given it, and one
        # job without a machine holds the whole run: before the files are attached, ONE job asks
        asked = []
        for jid, job in self.gate.items():
            cells = ((job.get('strategy') or {}).get('matrix') or {}).get('include', [])
            asked += [jid for c in cells if c.get('os') == 'macos-latest'] + [jid for o in [job.get('runs-on')] if o == 'macos-latest']
        self.assertEqual(asked, ['build'])
        # … so what else needs that Mac is done by the build's job, after the build is packed and handed over: the
        # unit suite on the pinned libraries and the command-line install, each the other job's own step, line for line,
        # on the Apple-silicon machine only, each in a copy of the commit of its own
        build = self.gate['build']
        names = [st.get('name') or st.get('uses') for st in build['steps']]
        handed = max(i for i, st in enumerate(build['steps']) if 'upload-artifact' in str(st.get('uses')))
        tail = build['steps'][handed + 1:]
        self.assertEqual(len(tail), 6, names[handed + 1:])
        for st in tail:
            self.assertEqual(st.get('if'), "matrix.name == 'macos-arm64'", st.get('name'))
        self.assertFalse([st.get('name') for st in build['steps'][:handed + 1] if 'macos-arm64' in str(st.get('if'))])
        mine = {st['name']: st for st in tail if 'run' in st}
        theirs = {st['name']: st for jid in ('pinned-unit', 'command-line') for st in self.gate[jid]['steps'] if 'run' in st and st['name'] in mine}
        self.assertEqual(sorted(mine), ['Unit suite on the pinned libraries', 'pip install, as INSTALL.md says', 'pxrd — the same checks as the packaged builds'])
        for name, st in mine.items():
            self.assertEqual((st['run'], st.get('shell')), (theirs[name]['run'], theirs[name].get('shell')), name)
        self.assertEqual(build['env'], self.gate['pinned-unit']['env']); self.assertEqual(build['env'], self.gate['command-line']['env'])
        copies = [st['with']['path'] for st in tail if 'actions/checkout' in str(st.get('uses'))]
        self.assertEqual(len(set(copies)), 2, copies)
        self.assertEqual([mine[n].get('working-directory') for n in ('Unit suite on the pinned libraries', 'pip install, as INSTALL.md says')], copies)
        # the unit suite runs on the Python the build froze; the install on a Python of its own, one `command-line` installs on
        order = [st.get('name') for st in tail]
        py = [i for i, st in enumerate(tail) if 'setup-python' in str(st.get('uses'))]
        self.assertEqual(len(py), 1)
        self.assertLess(order.index('Unit suite on the pinned libraries'), py[0]); self.assertLess(py[0], order.index('pip install, as INSTALL.md says'))
        self.assertIn(str(tail[py[0]]['with']['python-version']), [str(c['python']) for c in self.gate['command-line']['strategy']['matrix']['include']])
        # the other two systems keep the unit suite as a job of their own
        self.assertEqual([c['name'] for c in self.gate['pinned-unit']['strategy']['matrix']['include']], ['windows-x64', 'macos-x86_64'])

    def test_the_monday_run_asks_only_what_a_week_can_change(self):
        # a job that installs by hash from the same commit cannot answer differently a week later, and a job that needs
        # a Mac is a chance of never being given one (GitHub's Apple-silicon machines are at times short): a Monday
        # run asks for no Mac at all
        monday = [(jid, job) for jid, job in self.gate.items() if 'schedule' not in (job.get('if') or '') and "== 'release'" not in (job.get('if') or '')
                  and "== 'push'" not in (job.get('if') or '') and 'newest-release' not in str(job.get('needs') or '')]
        self.assertEqual(sorted(jid for jid, _ in monday), ['command-line', 'unit', 'upgrade', 'wheel'])
        def machines(flow_jobs):
            for job in flow_jobs:
                if 'uses' in job:
                    yield from machines(self.flows[os.path.basename(job['uses'])]['jobs'].values()); continue
                matrix = (job.get('strategy') or {}).get('matrix') or {}
                yield from [str(c.get('os')) for c in matrix.get('include', [])] + [str(o) for o in matrix.get('os', [])] + [str(job.get('runs-on'))]
        on = sorted(set(machines(job for _, job in monday)) - {'${{ matrix.os }}'})
        self.assertTrue(on and not [m for m in on if 'mac' in m], on)
        for jid, job in monday:
            if 'steps' in job:
                self.assertNotIn('-r packaging/requirements-build.txt', ' '.join(st.get('run', '') for st in job['steps']), jid)     # the pinned set: installed by a build only
        # what a build asked of PyPI every time is still asked on a Monday: the pinned hashes, and which pins are behind
        asked = [st for st in self.gate['wheel']['steps'] if 'pin.py --verify' in st.get('run', '')]
        self.assertEqual(len(asked), 1)
        self.assertEqual(asked[0].get('if'), "github.event_name == 'schedule'")
        for flag in ('--check', '--verify', '--outdated'):
            self.assertIn('packaging/pin.py ' + flag, asked[0]['run'])

    def test_only_the_two_jobs_that_must_can_write(self):
        for n, flow in self.flows.items():
            top = (flow.get('permissions') or {})
            self.assertIn(top.get('contents'), ('read', None), n)
            if n != 'rerun-unstarted.yml':
                self.assertEqual(top.get('contents'), 'read', '%s: say it — a workflow without the line holds whatever the repository grants' % n)
            for jid, job in flow['jobs'].items():
                writes = sorted(k for k, v in (job.get('permissions') or {}).items() if v == 'write')
                want = ['contents'] if (n, jid) in (('packaged-builds.yml', 'hold'), ('packaged-builds.yml', 'attach')) else []
                self.assertEqual(writes, want, '%s: %s' % (n, jid))
        # … and neither of the two runs anything that was built or downloaded: no interpreter is started on a file of the release
        for jid in ('hold', 'attach'):
            for step in self.gate[jid]['steps']:
                self.assertNotRegex(step.get('run') or '', r'(?m)selfupdate_test|smoke\.py|^\s*(python\S* -m )?pip install|xl-eyes(\.exe)? ', jid)

    def test_the_python_a_build_freezes_is_the_one_the_pins_are_for(self):
        spec = importlib.util.spec_from_file_location('pin_script', os.path.join(ROOT, 'packaging', 'pin.py'))
        pin = importlib.util.module_from_spec(spec); spec.loader.exec_module(pin)
        want = '%d.%d.' % pin.FROZEN
        for jid in ('build', 'pinned-unit'):
            # (the build's job ends, on Apple silicon, with the command-line install on a Python of its own: not this one)
            versions = [str(s['with']['python-version']) for s in self.gate[jid]['steps'] if 'setup-python' in str(s.get('uses')) and not s.get('if')]
            self.assertEqual(len(versions), 1, jid)
            self.assertTrue(versions[0].startswith(want) and versions[0].count('.') == 2, '%s freezes Python %s; the pins are for %s (an exact version, not a line)' % (jid, versions[0], want + 'x'))
        with open(os.path.join(ROOT, 'packaging', 'requirements-build.txt'), encoding='utf-8') as f:
            self.assertIn('CPython %d.%d' % pin.FROZEN, f.read())

    def test_every_job_stops_by_itself(self):
        for n, flow in self.flows.items():
            for jid, job in flow['jobs'].items():
                if 'uses' in job:
                    continue                                  # a called workflow: its own jobs carry the limit
                self.assertLessEqual(job.get('timeout-minutes', 10 ** 6), 40, '%s: %s — a hung job holds a release run for six hours otherwise' % (n, jid))

    @unittest.skipUnless(shutil.which('bash'), 'no bash here')
    def test_every_bash_step_is_bash(self):
        bad = []
        for n, flow in self.flows.items():
            for jid, job in flow['jobs'].items():
                runs_on = str(job.get('runs-on', ''))
                for i, step in enumerate(job.get('steps') or []):
                    shell = step.get('shell') or ('bash' if 'windows' not in runs_on and 'matrix' not in runs_on else None)
                    if 'run' not in step or shell != 'bash':
                        continue
                    script = re.sub(r'\$\{\{.*?\}\}', 'X', step['run'])
                    with tempfile.NamedTemporaryFile('w', suffix='.sh', delete=False, encoding='utf-8') as f:
                        f.write(script)
                    try:
                        r = subprocess.run(['bash', '-n', f.name], capture_output=True, text=True)
                    finally:
                        os.unlink(f.name)
                    if r.returncode != 0:
                        bad.append('%s: %s step %d (%s): %s' % (n, jid, i + 1, step.get('name'), r.stderr.strip()[:200]))
        self.assertEqual(bad, [], '\n'.join(bad))

    # -------------------------------------------------------- the names release.py finish insists on
    def job_names(self, flow, prefix=''):
        """Every job as GitHub will name it in a run: the name with its matrix values filled in; a called workflow's
        jobs behind the caller's name."""
        out = []
        for jid, job in flow['jobs'].items():
            label = job.get('name') or jid
            if 'uses' in job:
                called = self.flows[os.path.basename(job['uses'])]
                out += self.job_names(called, prefix + label + ' / ')
                continue
            matrix = (job.get('strategy') or {}).get('matrix') or {}
            combos = matrix.get('include') if 'include' in matrix and len(matrix) == 1 else [dict(zip(matrix, vals)) for vals in itertools.product(*[v for v in matrix.values()])] if matrix else [{}]
            for combo in combos:
                out.append(prefix + re.sub(r'\$\{\{\s*matrix\.([\w-]+)\s*\}\}', lambda m: str(combo.get(m.group(1), m.group(0))), label))
        return out

    NEVER = 'The job was not acquired by Runner of type hosted even after multiple attempts'

    def go_rerun(self, jobs, event='push', head='a' * 40, branch_head='a' * 40, attempt=1, meanwhile=None):
        # the rerun step itself, with stand-ins for `gh` (it answers as GitHub does) and `sleep` (it notes the wait)
        job = yaml.safe_load(text('rerun-unstarted.yml'))['jobs']['rerun']
        script = job['steps'][0]['run']
        self.assertNotIn('${{', script)
        self.assertEqual(job['env']['ATTEMPT'], '${{ github.event.workflow_run.run_attempt }}')
        # `meanwhile`: what changes on GitHub while the step waits — the stand-in `sleep` writes it into the state
        with tempfile.TemporaryDirectory() as d:
            import json
            with open(os.path.join(d, 'sleep'), 'w') as f:
                f.write('''#!%s
import json, os, sys
d = os.path.dirname(os.path.abspath(__file__))
open(os.path.join(d, 'slept.txt'), 'a').write(sys.argv[1] + '\\n')
p = os.path.join(d, 'state.json'); s = json.load(open(p))
m = json.loads(%r)
s['run'].update(m.get('run', {})); s['branch_head'] = m.get('branch_head', s['branch_head'])
json.dump(s, open(p, 'w'))
''' % (shutil.which('python3'), json.dumps(meanwhile or {})))
            os.chmod(os.path.join(d, 'sleep'), 0o755)
            with open(os.path.join(d, 'state.json'), 'w') as f:
                json.dump({'run': {'event': event, 'head_branch': 'main', 'head_sha': head, 'run_attempt': attempt, 'status': 'completed'}, 'branch_head': branch_head,
                           'jobs': {'jobs': [{'id': i, 'name': n, 'conclusion': c} for i, (n, c, _) in enumerate(jobs, 1)]},
                           'notes': {str(i): note for i, (_, _, note) in enumerate(jobs, 1)}}, f)
            with open(os.path.join(d, 'gh'), 'w') as f:
                f.write('''#!%s
import json, os, sys
d = os.path.dirname(os.path.abspath(__file__)); a = sys.argv[1:]; s = json.load(open(os.path.join(d, 'state.json')))
log = os.path.join(d, 'asked.txt')
if a[0] == 'api':
    p = a[1]
    if '/check-runs/' in p: print(s['notes'][p.split('/check-runs/')[1].split('/')[0]])
    elif '/commits/' in p: print(s['branch_head'])
    elif '/jobs' in p: print(json.dumps(s['jobs']))
    else: print(json.dumps(s['run']))
elif a[:2] == ['run', 'rerun']:
    if os.path.exists(log):
        sys.exit('job cannot be rerun')                      # the next attempt has begun: GitHub takes no second request
    open(log, 'w').write(' '.join(a))
else:
    sys.exit('not expected: %%r' %% a)
''' % shutil.which('python3'))
            os.chmod(os.path.join(d, 'gh'), 0o755)
            p = subprocess.run(['bash', '-c', script], capture_output=True, text=True, cwd=d,
                               env=dict(os.environ, PATH=d + os.pathsep + os.environ['PATH'], GITHUB_REPOSITORY='o/r', RUN='77',
                                        ATTEMPT=str(attempt), ENDED='cancelled'))
            asked = open(os.path.join(d, 'asked.txt')).read() if os.path.exists(os.path.join(d, 'asked.txt')) else None
            self.slept = open(os.path.join(d, 'slept.txt')).read().split() if os.path.exists(os.path.join(d, 'slept.txt')) else []
            return p.returncode, asked, p.stdout + p.stderr

    @unittest.skipUnless(yaml and os.name == 'posix' and shutil.which('bash') and shutil.which('jq'), 'needs PyYAML, bash and jq')
    def test_jobs_never_given_a_machine_are_run_again_in_one_request(self):
        # the step itself, with a stand-in for `gh` that answers as GitHub does — including its refusal of a second
        # rerun request once the first has begun the next attempt (two unstarted jobs once left the second never run)
        go, NEVER = self.go_rerun, self.NEVER
        ok = ('build', 'success', '')
        code, asked, said = go([ok, ('macos-arm64', 'cancelled', NEVER), ('unit (macos-arm64)', 'cancelled', NEVER)])
        self.assertEqual((code, asked), (0, 'run rerun 77 --repo o/r --failed'), said)        # two of them: one request, and it is not refused
        code, asked, said = go([ok, ('macos-arm64', 'cancelled', NEVER)])
        self.assertEqual((code, asked), (0, 'run rerun 77 --repo o/r --failed'), said)
        for jobs, why in (([ok, ('macos-arm64', 'cancelled', NEVER), ('windows-x64', 'cancelled', '')], 'cancelled by hand as well'),
                          ([ok, ('macos-arm64', 'cancelled', NEVER), ('macos-x86_64', 'failure', '')], 'a job ran and failed: no second try for it'),
                          ([ok, ('macos-x86_64', 'failure', '')], 'a failure alone'), ([ok], 'nothing cancelled')):
            code, asked, said = go(jobs)
            self.assertEqual((code, asked), (0, None), why + '\n' + said)
        code, asked, said = go([ok, ('macos-arm64', 'cancelled', NEVER)], branch_head='b' * 40)
        self.assertEqual((code, asked), (0, None), said); self.assertIn('no longer its branch', said)     # superseded: its rerun would cancel the newer run
        code, asked, said = go([ok, ('macos-arm64', 'cancelled', NEVER)], event='release', branch_head='b' * 40)
        self.assertEqual((code, asked), (0, 'run rerun 77 --repo o/r --failed'), said)                    # a release's gate is of its tag, never superseded

    @unittest.skipUnless(yaml and os.name == 'posix' and shutil.which('bash') and shutil.which('jq'), 'needs PyYAML, bash and jq')
    def test_only_a_release_is_waited_for(self):
        # a release stays a pre-release until every job has run, so a shortage is waited out for it: the first rerun
        # at once, the later ones after a wait — and what was true before the wait is asked again after it.
        # Anything else gets one more try and is then left as it is: the next change is checked anyway.
        go, NEVER, ok = self.go_rerun, self.NEVER, ('build', 'success', '')
        short = [ok, ('macos-arm64', 'cancelled', NEVER)]
        for event in ('push', 'schedule', 'workflow_dispatch'):
            code, asked, said = go(short, event=event, attempt=1)
            self.assertEqual((code, asked, self.slept), (0, 'run rerun 77 --repo o/r --failed', []), said)
            for attempt in (2, 3, 5):
                code, asked, said = go(short, event=event, attempt=attempt)
                self.assertEqual((code, asked, self.slept), (0, None, []), said); self.assertIn('not run again', said)
        code, asked, said = go(short, event='release', attempt=6)
        self.assertEqual((code, asked, self.slept), (0, None, []), said)
        waits = {}
        for attempt in (1, 2, 3, 4, 5):
            code, asked, said = go(short, event='release', attempt=attempt)
            self.assertEqual((code, asked), (0, 'run rerun 77 --repo o/r --failed'), said)
            waits[attempt] = self.slept
        self.assertEqual(waits[1], [], 'the first rerun is asked for at once')
        self.assertEqual([len(waits[a]) for a in (2, 3, 4, 5)], [1, 1, 1, 1])
        secs = [int(waits[a][0]) for a in (2, 3, 4, 5)]
        self.assertEqual(secs, sorted(secs)); self.assertGreaterEqual(secs[0], 15 * 60, 'no shorter than the quarter of an hour GitHub itself looks for')
        job = yaml.safe_load(text('rerun-unstarted.yml'))['jobs']['rerun']
        self.assertGreater(job['timeout-minutes'] * 60, secs[-1], 'the job outlives its longest wait')
        self.assertIn('run_attempt < 6', job['if'])                  # five reruns: the attempts the loop above walked
        # nothing is waited for when there is nothing to run again
        code, asked, said = go([ok, ('macos-x86_64', 'failure', '')], event='release', attempt=3)
        self.assertEqual((code, asked, self.slept), (0, None, []), said)
        # started again by hand during the wait: the next attempt is theirs
        for meanwhile in ({'run': {'run_attempt': 4, 'status': 'queued'}}, {'run': {'run_attempt': 4}}):
            code, asked, said = go(short, event='release', attempt=3, meanwhile=meanwhile)
            self.assertEqual((code, asked, len(self.slept)), (0, None, 1), said); self.assertIn('left alone', said)

    def test_what_finish_asks_of_a_run_is_what_this_workflow_runs(self):
        spec = importlib.util.spec_from_file_location('release_script_w', os.path.join(ROOT, 'packaging', 'release.py'))
        R = importlib.util.module_from_spec(spec); spec.loader.exec_module(R)
        have = self.job_names(self.flows['packaged-builds.yml'])
        for pattern, count in R.REQUIRED:
            hits = [n for n in have if re.fullmatch(pattern, n)]
            self.assertEqual(len(hits), count, '%r: %s' % (pattern, hits))
        covered = [n for n in have if any(re.fullmatch(p, n) for p, _ in R.REQUIRED) or any(re.fullmatch(p, n) for p in R.MAY_SKIP)]
        self.assertEqual(sorted(set(have) - set(covered)), [], 'a job of the gate that finish would not know what to make of')
        # no name is claimed by two patterns (a job counted twice would hide a missing one)
        for n in have:
            self.assertLessEqual(sum(1 for p, _ in R.REQUIRED if re.fullmatch(p, n)), 1, n)


if __name__ == '__main__':
    unittest.main()
