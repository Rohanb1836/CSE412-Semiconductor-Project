#!/usr/bin/env bash
# WSL/Linux: prepare local services and run Justin's backend.
set -euo pipefail
umask 077

REPO_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
LOCAL_DIR="$(dirname -- "$REPO_DIR")"
ENV_PYTHON="$LOCAL_DIR/.venv/bin/python"
cd "$REPO_DIR"

command -v flock >/dev/null || { echo 'Install the Linux util-linux package (flock is required).' >&2; exit 1; }
exec 9>"$LOCAL_DIR/.startup.lock"
flock -n 9 || { echo 'This project is already starting or running in another terminal.' >&2; exit 1; }

if [[ ! -x "$ENV_PYTHON" ]]; then
    echo 'Creating the local Python environment...'
    python3 -m venv "$LOCAL_DIR/.venv"
fi
"$ENV_PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else "Python 3.11 or newer is required.")'
REQ_HASH="$(sha256sum requirements.txt | cut -d ' ' -f 1)"
if [[ ! -f "$LOCAL_DIR/.venv/.requirements-hash" ]] || [[ "$(cat "$LOCAL_DIR/.venv/.requirements-hash")" != "$REQ_HASH" ]]; then
    echo 'Installing project packages...'
    "$ENV_PYTHON" -m pip install --disable-pip-version-check -r requirements.txt
    printf '%s\n' "$REQ_HASH" > "$LOCAL_DIR/.venv/.requirements-hash"
fi

"$ENV_PYTHON" - "$REPO_DIR" "$LOCAL_DIR" <<'PY'
import os
from pathlib import Path
import shlex
import shutil
import socket
import subprocess
import sys
from urllib.parse import quote

import psycopg
from psycopg.conninfo import conninfo_to_dict
from dotenv import dotenv_values, set_key

repo, local = map(Path, sys.argv[1:])
env_file = local / '.env'
state = local / '.postgres'
data, sockets = state / 'data', state / 'socket'
owner, reader, database_name, database_port = 'cse412_owner', 'cse412_reader', 'cse412_semiconductor', 55432


def fail(message):
    raise SystemExit(message)


def run(arguments, stdin=None):
    result = subprocess.run([str(arg) for arg in arguments], stdin=stdin, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if result.returncode:
        # Commands here contain only local PostgreSQL paths, never API keys or passwords.
        print(result.stderr.strip(), file=sys.stderr)
        fail('PostgreSQL setup failed. Existing database files were preserved; check .postgres/postgres.log.')


try:
    backend_port = int(os.getenv('CSE412_PORT', '8000'))
    if not 1 <= backend_port <= 65535:
        raise ValueError
except ValueError:
    fail('CSE412_PORT must be a port number from 1 to 65535.')
try:
    with socket.socket() as port_check:
        port_check.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        port_check.bind(('127.0.0.1', backend_port))
except OSError:
    fail(f'Port {backend_port} is already in use. Stop that server or choose CSE412_PORT.')

if not env_file.exists():
    shutil.copyfile(repo / '.env.example', env_file)
    env_file.chmod(0o600)
config = dotenv_values(env_file)
connection_url = os.getenv('DATABASE_URL', config.get('DATABASE_URL') or '').strip()
try:
    connection = conninfo_to_dict(connection_url) if connection_url else {}
except psycopg.ProgrammingError:
    fail('DATABASE_URL is invalid. Check the value in your environment or parent .env file.')
managed = not connection_url or (
    connection.get('host') == str(sockets)
    and connection.get('port', '5432') == str(database_port)
    and connection.get('dbname') == database_name
    and connection.get('user') == reader
)

if managed:
    version_file = data / 'PG_VERSION'
    candidates = []
    if os.getenv('CSE412_PG_BIN'):
        candidates.append(Path(os.environ['CSE412_PG_BIN']))
    if version_file.exists():
        candidates.append(Path('/usr/lib/postgresql') / version_file.read_text().strip() / 'bin')
    if shutil.which('pg_config'):
        candidates.append(Path(subprocess.check_output(['pg_config', '--bindir'], text=True).strip()))
    candidates.extend(sorted(Path('/usr/lib/postgresql').glob('*/bin'), reverse=True))
    binaries = next((candidate for candidate in candidates if all(
        (candidate / name).is_file() for name in ['initdb', 'pg_ctl', 'psql']
    )), None)
    if binaries is None:
        fail('PostgreSQL server tools are required. In Ubuntu install them with: sudo apt install postgresql')
    state.mkdir(mode=0o700, exist_ok=True)
    state.chmod(0o700)
    sockets.mkdir(mode=0o700, exist_ok=True)
    if not version_file.exists():
        if data.exists() and any(data.iterdir()):
            fail('The local PostgreSQL data folder is incomplete. It was preserved; inspect it before retrying.')
        print('Creating the local PostgreSQL instance...', flush=True)
        run([binaries / 'initdb', '-D', data, '--auth-local=trust', '--auth-host=reject', '-U', owner, '--no-instructions'])
    status = subprocess.run([str(binaries / 'pg_ctl'), '-D', str(data), 'status'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if status.returncode:
        print('Starting local PostgreSQL...', flush=True)
        options = shlex.join(['-k', str(sockets), '-p', str(database_port), '-h', '', '-c', 'dynamic_shared_memory_type=mmap'])
        run([binaries / 'pg_ctl', '-D', data, '-l', state / 'postgres.log', '-w', 'start', '-o', options])
    with psycopg.connect(host=str(sockets), port=database_port, user=owner, dbname='postgres', autocommit=True) as admin:
        exists = admin.execute('SELECT 1 FROM pg_database WHERE datname = %s', (database_name,)).fetchone()
        if not exists:
            dump = repo / 'final_database_dump.sql.gz'
            if not dump.is_file():
                fail('The team database dump final_database_dump.sql.gz is missing.')
            admin.execute('CREATE DATABASE cse412_semiconductor')
            print('Loading the team database dump for the first time...', flush=True)
            with subprocess.Popen(['gzip', '-dc', '--', str(dump)], stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL) as unpack:
                try:
                    run([binaries / 'psql', '-X', '-q', '--single-transaction', '-v', 'ON_ERROR_STOP=1',
                         '-h', sockets, '-p', database_port, '-U', owner, '-d', database_name], stdin=unpack.stdout)
                finally:
                    unpack.stdout.close()
                if unpack.wait():
                    fail('The compressed database dump could not be read completely. Existing files were preserved.')
        if not admin.execute('SELECT 1 FROM pg_roles WHERE rolname = %s', (reader,)).fetchone():
            admin.execute('CREATE ROLE cse412_reader LOGIN')
        admin.execute('GRANT CONNECT ON DATABASE cse412_semiconductor TO cse412_reader')
    with psycopg.connect(host=str(sockets), port=database_port, user=owner, dbname=database_name) as admin:
        if admin.execute("SELECT to_regclass('cse412.experiment')").fetchone()[0] is None:
            fail('The existing database has no cse412 schema. It was preserved; no dump was reloaded.')
        admin.execute('GRANT USAGE ON SCHEMA cse412 TO cse412_reader')
        admin.execute('GRANT SELECT ON ALL TABLES IN SCHEMA cse412 TO cse412_reader')
        admin.execute('ALTER ROLE cse412_reader SET default_transaction_read_only = on')
    connection_url = (
        f'postgresql:///{database_name}?host={quote(str(sockets), safe="")}'
        f'&port={database_port}&user={reader}'
    )
    if not (os.getenv('DATABASE_URL') or config.get('DATABASE_URL')):
        set_key(env_file, 'DATABASE_URL', connection_url)
        env_file.chmod(0o600)
        print('Saved the local database connection in the parent .env file.', flush=True)

os.environ['DATABASE_URL'] = connection_url
try:
    with psycopg.connect(connection_url, connect_timeout=5) as connection:
        connection.execute('SET TRANSACTION READ ONLY')
        connection.execute("SET LOCAL statement_timeout = '10s'")
        connection.execute('SELECT experiment_code FROM cse412.experiment LIMIT 1').fetchall()
except psycopg.Error:
    fail('Could not query PostgreSQL. Check DATABASE_URL and the server; no substitute data is returned.')
print(f'PostgreSQL connected. Open http://localhost:{backend_port}/', flush=True)
print('Ctrl+C stops the backend. The local database stays running for reuse.', flush=True)
os.execv(sys.executable, [sys.executable, '-m', 'uvicorn', 'main:app', '--host', '127.0.0.1', '--port', str(backend_port)])
PY
