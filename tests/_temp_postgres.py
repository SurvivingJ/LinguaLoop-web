"""A throwaway local Postgres for SQL tests (skipped where no binaries are installed).

    with temp_postgres() as pg:
        pg.query("SELECT 1;")            # psql -A -t, ON_ERROR_STOP, returns stdout
        p = pg.popen("SELECT pg_sleep(1);")   # a second concurrent session; p.communicate()
"""

from __future__ import annotations

import contextlib
import glob
import os
import shutil
import socket
import subprocess
import tempfile

import pytest


def _pg_bin():
    for d in sorted(glob.glob('/usr/lib/postgresql/*/bin'), reverse=True):
        if os.path.exists(os.path.join(d, 'initdb')):
            return d
    found = shutil.which('initdb')
    return os.path.dirname(found) if found else None


def _free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class TempPostgres:
    def __init__(self, bindir, work, port):
        self.bindir, self.work, self.port = bindir, work, port

    def _cmd(self):
        return [os.path.join(self.bindir, 'psql'), '-h', self.work, '-p', str(self.port),
                '-U', 'postgres', '-d', 'postgres', '-X', '-q', '-A', '-t', '-v', 'ON_ERROR_STOP=1']

    def query(self, sql, *, check=True):
        out = subprocess.run(self._cmd(), input=sql, capture_output=True, text=True, timeout=60)
        if check:
            assert out.returncode == 0, out.stderr
            return out.stdout
        return out

    def popen(self, sql):
        """Start a second session running ``sql``; the caller reads it with ``communicate()``."""
        p = subprocess.Popen(self._cmd(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True)
        p.stdin.write(sql)
        p.stdin.close()
        return p


@contextlib.contextmanager
def temp_postgres(prefix='tmp-pg-'):
    bindir = _pg_bin()
    if not bindir:
        pytest.skip('no Postgres binaries installed')
    as_user = []
    if os.geteuid() == 0:                       # initdb refuses to run as root
        if not shutil.which('runuser'):
            pytest.skip('running as root without runuser')
        try:
            import pwd
            pwd.getpwnam('postgres')
        except KeyError:
            pytest.skip('running as root and there is no postgres user')
        as_user = ['runuser', '-u', 'postgres', '--']

    work = tempfile.mkdtemp(prefix=prefix)
    os.chmod(work, 0o777)
    data, port = os.path.join(work, 'data'), _free_port()
    run = lambda *cmd: subprocess.run(as_user + list(cmd), capture_output=True, text=True, timeout=60)  # noqa: E731
    r = run(os.path.join(bindir, 'initdb'), '-D', data, '-A', 'trust', '-U', 'postgres', '--no-sync')
    if r.returncode:
        shutil.rmtree(work, ignore_errors=True)
        pytest.skip('initdb failed: ' + r.stderr[-300:])
    r = run(os.path.join(bindir, 'pg_ctl'), '-D', data, '-w', '-l', os.path.join(work, 'log'),
            '-o', f"-p {port} -k {work} -c listen_addresses='' -c fsync=off", 'start')
    if r.returncode:
        shutil.rmtree(work, ignore_errors=True)
        pytest.skip('postgres did not start: ' + r.stderr[-300:])
    try:
        pg = TempPostgres(bindir, work, port)
        pg.query('CREATE ROLE anon; CREATE ROLE authenticated; CREATE ROLE service_role;')
        yield pg
    finally:
        run(os.path.join(bindir, 'pg_ctl'), '-D', data, '-m', 'immediate', 'stop')
        shutil.rmtree(work, ignore_errors=True)
