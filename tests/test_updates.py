from pathlib import Path
import subprocess

import pytest
from netcontrol import updates


def test_official_origin_and_advertised_ref(monkeypatch, tmp_path):
    current, latest = 'a' * 40, 'b' * 40
    def fake(root, *args):
        return {('rev-parse', '--show-toplevel'): str(tmp_path),
                ('remote', 'get-url', 'origin'): f'https://github.com/{updates.REPOSITORY}.git',
                ('rev-parse', 'HEAD'): current,
                ('ls-remote', '--exit-code', 'origin', 'refs/heads/main'): latest + '\trefs/heads/main'}[args]
    monkeypatch.setattr(updates, 'git', fake)
    assert updates.check(tmp_path) == updates.Revision(current, latest)
    monkeypatch.setattr(updates, 'git', lambda root, *args: str(tmp_path) if args[0] == 'rev-parse' else 'https://example.org/untrusted')
    with pytest.raises(updates.UpdateError, match='official'):
        updates.check(tmp_path)


def test_malformed_remote_revision(monkeypatch, tmp_path):
    monkeypatch.setattr(updates, 'validate_checkout', lambda root: None)
    monkeypatch.setattr(updates, 'git', lambda root, *args: 'untrusted-output')
    with pytest.raises(updates.UpdateError, match='valid main'):
        updates.check(tmp_path)


@pytest.mark.parametrize('branch,dirty,fetch,head', [
    ('feature', '', 'b', 'a'), ('main', '?? local.txt', 'b', 'a'),
    ('main', '', 'c', 'a'), ('main', '', 'b', 'c'),
])
def test_unsafe_update_refused_before_merge(monkeypatch, branch, dirty, fetch, head):
    commands = []
    def fake(root, *args):
        commands.append(args)
        if args == ('branch', '--show-current'): return branch
        if args == ('rev-parse', 'HEAD'): return head * 40
        if args[0] == 'status': return dirty
        if args == ('rev-parse', 'FETCH_HEAD'): return fetch * 40
        return ''
    monkeypatch.setattr(updates, 'validate_checkout', lambda root: None)
    monkeypatch.setattr(updates, 'git', fake)
    with pytest.raises(updates.UpdateError):
        updates.apply(Path('.'), updates.Revision('a' * 40, 'b' * 40))
    assert not any(c[0] == 'merge' for c in commands)


def test_real_git_fast_forward_and_divergence(monkeypatch, tmp_path):
    origin, checkout = tmp_path/'origin', tmp_path/'checkout'
    def run(*args, cwd=tmp_path):
        return subprocess.check_output(['git', *map(str,args)], cwd=cwd, text=True).strip()
    run('init', '-b', 'main', origin)
    for repo in [origin]:
        run('config', 'user.email', 'test@example.invalid', cwd=repo)
        run('config', 'user.name', 'Test', cwd=repo)
    (origin/'app.txt').write_text('old')
    run('add', '.', cwd=origin); run('commit', '-m', 'initial', cwd=origin)
    run('clone', origin, checkout)
    current = run('rev-parse', 'HEAD', cwd=checkout)
    (origin/'app.txt').write_text('new')
    run('commit', '-am', 'new', cwd=origin)
    latest = run('rev-parse', 'HEAD', cwd=origin)
    # Local fixture replaces only the trust-origin gate. All mutation commands are real Git.
    monkeypatch.setattr(updates, 'validate_checkout', lambda root: None)
    updates.apply(checkout, updates.Revision(current, latest))
    assert (checkout/'app.txt').read_text() == 'new'
    run('config', 'user.email', 'test@example.invalid', cwd=checkout)
    run('config', 'user.name', 'Test', cwd=checkout)
    (checkout/'local.txt').write_text('preserve')
    run('add', '.', cwd=checkout); run('commit', '-m', 'local work', cwd=checkout)
    local = run('rev-parse', 'HEAD', cwd=checkout)
    (origin/'app.txt').write_text('another')
    run('commit', '-am', 'next', cwd=origin)
    latest = run('rev-parse', 'HEAD', cwd=origin)
    with pytest.raises(updates.UpdateError):
        updates.apply(checkout, updates.Revision(local, latest))
    assert run('rev-parse', 'HEAD', cwd=checkout) == local
    assert (checkout/'local.txt').read_text() == 'preserve'
