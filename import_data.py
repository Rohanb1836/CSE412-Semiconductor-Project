"""Load the real Two-Stage CSV collection into the existing cse412 schema.

Run from the repository: ../.venv/bin/python import_data.py
The application keeps its read-only login. This importer uses the local owner,
or IMPORT_DATABASE_URL for a separately configured writable connection.
"""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import csv
import gzip
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row
from dotenv import load_dotenv


REPOSITORY = Path(__file__).resolve().parent
COMMON = {'': 'outer_time', 'Phase': 'Phase', 'Sigma': 'Sigma', 'tL': 'tL', 'tN': 'tN'}
COLLECTION = 'supplied-two-stage-dataset'
EVIDENCE = 'Original CSV headers; CSE-412 Dataset Configuration.xlsx; Semiconductor Fabrication Factory.docx'
INTEGER = re.compile(r'[+-]?\d+\Z')
RUN_NAME = re.compile(r'\d+-\d+-\d+-\d+\Z')
SEGMENTS = {'D': ('Diffusion', (1, 5)), 'I': ('Implantation', (2, 4)), 'L': ('Lithography', (3, 6))}
RECORD_FIELDS = 'source_row_number,line_start,line_end,row_kind,field_count,raw_record,outer_time,"Phase","Sigma","tL","tN"'
OBSERVATION_FIELDS = 'source_row_number,column_number,raw_value,value_kind,numeric_value,integer_value'


class ImportConflict(ValueError):
    pass


@dataclass
class Source:
    path: Path
    sha256: str
    byte_size: int
    header: list[str]
    raw_header: str
    records: int
    full_width: int
    observations: int


def decoded_records(path):
    payload = path.read_bytes()
    lines = payload.decode('utf-8').splitlines(keepends=True)
    reader = csv.reader(lines)
    header = next(reader)
    previous = reader.line_num
    raw_header = ''.join(lines[:previous])
    records = []
    for number, values in enumerate(reader, 1):
        records.append((number, previous + 1, reader.line_num,
                        ''.join(lines[previous:reader.line_num]), values))
        previous = reader.line_num
    return payload, header, raw_header, records


def cell(raw):
    token = raw.strip()
    if not token:
        return 'blank', None, None
    if INTEGER.fullmatch(token):
        value = int(token)
        if not -(2 ** 63) <= value < 2 ** 63:
            raise ImportConflict('An integer token does not fit the existing bigint column.')
        return 'integer', None, value
    bag = token.startswith('{') and token.endswith('}')
    try:
        value = float(token[1:-1].strip() if bag else token)
    except ValueError:
        return ('text_bag' if bag else 'text'), None, None
    if math.isnan(value):
        return 'nan', value, None
    if math.isinf(value):
        return ('positive_infinity' if value > 0 else 'negative_infinity'), value, None
    return ('numeric_bag' if bag else 'finite_numeric'), value, None


def discover(source_root):
    if (source_root / 'Two-Stage Dataset').is_dir():
        source_root = source_root / 'Two-Stage Dataset'
    runs = sorted((p for p in source_root.iterdir() if p.is_dir() and RUN_NAME.fullmatch(p.name)),
                  key=lambda p: tuple(map(int, p.name.split('-'))))
    if not runs:
        raise ImportConflict('No simulation run folders were found in the source directory.')
    sources, profiles = {}, defaultdict(set)
    for run in runs:
        files = sorted(run.glob('*.csv'))
        if not files or not (run / 'tr.csv').is_file():
            raise ImportConflict(f'{run.name} has no factory transducer CSV.')
        for path in files:
            payload, header, raw_header, records = decoded_records(path)
            if not header or header[0] != '' or len(set(header)) != len(header) or not set(COMMON) <= set(header):
                raise ImportConflict(f'Unexpected or duplicate source headers in {run.name}/{path.name}.')
            full = observations = 0
            for number, _, _, _, values in records:
                if len(values) == len(header):
                    full += 1
                    observations += len(header) - len(COMMON)
                    if not values[0].strip() and number != 1:
                        raise ImportConflict(f'Unexpected untimed record in {run.name}/{path.name}.')
                    for name, raw in zip(header, values):
                        if name in COMMON:
                            if name != 'Phase' and raw.strip():
                                float(raw)
                        else:
                            kind, _, _ = cell(raw)
                            profiles[path.stem, name].add(kind)
                elif len(values) == 1 and number == len(records) and values[0].strip():
                    float(values[0])
                else:
                    raise ImportConflict(f'Unexpected record shape in {run.name}/{path.name}, row {number}.')
            sources[path] = Source(path, hashlib.sha256(payload).hexdigest(), len(payload), header,
                                   raw_header, len(records), full, observations)
    return runs, sources, profiles


def writable_connection():
    load_dotenv(REPOSITORY.parent / '.env')
    supplied = os.getenv('IMPORT_DATABASE_URL', '').strip()
    if supplied:
        return supplied
    application = os.getenv('DATABASE_URL', '').strip()
    if application:
        parameters = conninfo_to_dict(application)
        if (parameters.get('host') == str(REPOSITORY.parent / '.postgres/socket')
                and parameters.get('dbname') == 'cse412_semiconductor'
                and parameters.get('user') == 'cse412_reader'):
            parameters['user'] = 'cse412_owner'
            return make_conninfo(**parameters)
    raise ImportConflict('Start the local application first, or set IMPORT_DATABASE_URL for a writable connection.')


class Importer:
    def __init__(self, connection):
        self.connection = connection
        self.cache = {}
        self.added_records = 0
        self.added_observations = 0

    def ensure(self, table, keys, values, identity=None, check=()):
        cache_key = table, tuple(keys.items())
        if cache_key in self.cache:
            return self.cache[cache_key]
        condition = sql.SQL(' AND ').join(sql.SQL('{} IS NOT DISTINCT FROM %s').format(sql.Identifier(k)) for k in keys)
        row = self.connection.execute(sql.SQL('SELECT * FROM cse412.{} WHERE {}').format(
            sql.Identifier(table), condition), tuple(keys.values())).fetchone()
        if row is None:
            fields = keys | values
            row = self.connection.execute(sql.SQL('INSERT INTO cse412.{} ({}) VALUES ({}) RETURNING *').format(
                sql.Identifier(table), sql.SQL(',').join(map(sql.Identifier, fields)),
                sql.SQL(',').join(sql.Placeholder() for _ in fields)), tuple(fields.values())).fetchone()
        else:
            for field in check:
                if row[field] != values[field]:
                    raise ImportConflict(f'Existing {table} metadata conflicts at {dict(keys)}: {field}.')
        result = row[identity] if identity else row
        self.cache[cache_key] = result
        return result

    def metadata(self, sources, profiles):
        self.products = {}
        for code, original, label, is_test in [('PA', 'Pa', 'Product a', False), ('PB', 'Pb', 'Product b', False), ('TW', 'Tw', 'Test wafer', True)]:
            self.products[code] = self.ensure('product_type', {'product_code': code}, {
                'source_code': original, 'product_name': label, 'is_test_product': is_test,
            }, 'product_type_id', ('source_code', 'is_test_product'))
        types = {name: self.ensure('component_type', {'type_name': name}, {'description': description}, 'component_type_id')
                 for name, description in [('Machine', 'Factory processing machine.'), ('Coordinator', 'Factory dispatch/queue coordinator.'),
                                           ('Transducer', 'Observer collecting factory/component trajectories.'), ('Generator', 'Source generator component; exact product mapping unresolved.')]}
        stages = {n: self.ensure('factory_stage', {'stage_number': n}, {'stage_name': f'Stage {n}'}, 'stage_id') for n in [1, 2]}
        segments, steps = {}, {}
        for code, (name, numbers) in SEGMENTS.items():
            segments[code] = self.ensure('process_segment', {'segment_code': code}, {
                'segment_name': name, 'description': f'Documented process segment used in Steps {numbers[0]} and {numbers[1]}.',
            }, 'segment_id')
            for number in numbers:
                steps[number] = self.ensure('processing_step', {'step_number': number}, {
                    'segment_id': segments[code], 'step_name': f'Step {number} ({name})', 'evidence_ref': EVIDENCE,
                }, 'step_id', ('segment_id',))
        self.components = {}
        for code in sorted({p.stem for p in sources}):
            stage = int(code[-1]) if code[-1:] in ['1', '2'] else None
            segment, machine = None, None
            if re.fullmatch('[a-g][12]', code):
                role, machine = 'Machine', code[0].upper()
                segment = 'D' if code[0] in 'ab' else 'I' if code[0] in 'cd' else 'L'
            elif re.fullmatch('(ab|cd|ee)[12]', code):
                role, segment = 'Coordinator', {'ab': 'D', 'cd': 'I', 'ee': 'L'}[code[:-1]]
            elif code == 'tr' or re.fullmatch('tr[dil][12]', code):
                role = 'Transducer'
                if code != 'tr':
                    segment = code[2].upper()
            elif code in ['ga', 'gpa', 'gtw']:
                role = 'Generator'
            else:
                raise ImportConflict(f'Component {code} has no reviewed source mapping.')
            values = {'component_type_id': types[role], 'stage_id': stages.get(stage), 'segment_id': segments.get(segment),
                      'machine_designation': machine, 'description': f'{role} {code}', 'evidence_ref': EVIDENCE,
                      'evidence_status': 'inferred' if role == 'Generator' else 'verified'}
            component = self.ensure('component', {'component_code': code}, values, 'component_id',
                                    ('component_type_id', 'stage_id', 'segment_id', 'machine_designation'))
            self.components[code] = component
            if role == 'Machine':
                for number in SEGMENTS[segment][1]:
                    self.ensure('component_step', {'component_id': component, 'step_id': steps[number]}, {
                        'role_description': f'Documented machine capability for Step {number}.', 'evidence_ref': EVIDENCE,
                    })
        self.variables = {}
        for name in sorted({COMMON.get(name, name) for source in sources.values() for name in source.header}):
            kind = ('unnamed_time_alias' if name == 'outer_time' else 'recorded_phase_label' if name == 'Phase'
                    else 'recorded_timing_field' if name in ['Sigma', 'tL', 'tN'] else 'recorded_source_field')
            self.variables[name] = self.ensure('variable', {'variable_name': name}, {
                'description': f'Original source field {name}; raw values and units are preserved independently.',
                'semantic_kind': kind, 'default_unit': None, 'evidence_status': 'unresolved', 'evidence_ref': EVIDENCE,
            }, 'variable_id')
        for source in sources.values():
            component = self.components[source.path.stem]
            for name in source.header:
                logical = COMMON.get(name, name)
                kinds = profiles.get((source.path.stem, name), set()) - {'blank'}
                expected = ('text' if name == 'Phase' else 'floating' if name in COMMON else
                            'integer' if kinds == {'integer'} else 'floating' if kinds and kinds <= {
                                'integer', 'finite_numeric', 'positive_infinity', 'negative_infinity', 'nan'} else
                            'bag' if kinds and kinds <= {'numeric_bag', 'text_bag'} else 'unknown')
                self.ensure('component_variable', {'component_id': component, 'variable_id': self.variables[logical]}, {
                    'semantic_kind': 'recorded_source_field', 'expected_value_type': expected, 'unit': None,
                    'evidence_status': 'inferred', 'evidence_ref': EVIDENCE,
                })

    def issue(self, run_id, file_id, row_number, code, detail, expected_component=None):
        keys = {'run_id': run_id, 'source_file_id': file_id, 'source_row_number': row_number,
                'column_number': None, 'expected_component_id': expected_component, 'issue_code': code}
        self.ensure('import_issue', keys, {'severity': 'warning', 'disposition': 'retained', 'detail': detail})

    def file(self, run_id, source):
        payload, header, raw_header, records = decoded_records(source.path)
        if hashlib.sha256(payload).hexdigest() != source.sha256:
            raise ImportConflict(f'Source changed during import: {source.path.name}.')
        component = self.components[source.path.stem]
        values = {'component_id': component, 'file_kind': 'csv', 'byte_size': source.byte_size, 'sha256': source.sha256,
                  'header_signature': hashlib.sha256(json.dumps(header, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest(),
                  'raw_header_record': raw_header, 'source_record_count': source.records,
                  'full_width_count': source.full_width, 'column_count': len(header), 'load_state': 'partial'}
        file_id = self.ensure('source_file', {'run_id': run_id, 'relative_path': source.path.name}, values,
                              'source_file_id', tuple(k for k in values if k != 'load_state'))
        for ordinal, name in enumerate(header, 1):
            self.ensure('source_column', {'source_file_id': file_id, 'column_number': ordinal}, {
                'component_id': component, 'raw_header': name, 'variable_id': self.variables[COMMON.get(name, name)],
                'target_field': COMMON.get(name, 'observation'),
            }, check=('component_id', 'raw_header', 'variable_id', 'target_field'))
        self.connection.execute('TRUNCATE _import_records, _import_observations')
        with self.connection.cursor().copy(f'COPY _import_records ({RECORD_FIELDS}) FROM STDIN') as copy:
            for number, first, last, raw, row in records:
                if len(row) == 1:
                    copy.write_row((number, first, last, 'timestamp_only', 1, raw, float(row[0]), None, None, None, None))
                    continue
                values = dict(zip(header, row))
                numeric = lambda key: float(values[key]) if values[key].strip() else None
                copy.write_row((number, first, last, 'initial_untimed' if not row[0].strip() else 'timed_full',
                                len(row), raw, numeric(''), values['Phase'], numeric('Sigma'), numeric('tL'), numeric('tN')))
        with self.connection.cursor().copy(f'COPY _import_observations ({OBSERVATION_FIELDS}) FROM STDIN') as copy:
            for number, _, _, _, row in records:
                if len(row) != len(header):
                    continue
                for ordinal, (name, raw) in enumerate(zip(header, row), 1):
                    if name not in COMMON:
                        kind, numeric, integer = cell(raw)
                        copy.write_row((number, ordinal, raw, kind, numeric, integer))
        self.connection.execute('ANALYZE _import_records')
        self.connection.execute('ANALYZE _import_observations')
        record_compare = '''ROW(a.line_start,a.line_end,a.row_kind,a.field_count,a.raw_record,a.outer_time,a."Phase",a."Sigma",a."tL",a."tN")
            IS DISTINCT FROM ROW(s.line_start,s.line_end,s.row_kind,s.field_count,s.raw_record,s.outer_time,s."Phase",s."Sigma",s."tL",s."tN")'''
        conflict = self.connection.execute(f'''SELECT a.source_row_number FROM cse412.source_record a
            LEFT JOIN _import_records s USING(source_row_number)
            WHERE a.source_file_id=%s AND (s.source_row_number IS NULL OR {record_compare}) LIMIT 1''', (file_id,)).fetchone()
        if conflict:
            raise ImportConflict(f'Existing source record conflicts in {source.path.parent.name}/{source.path.name}.')
        result = self.connection.execute(f'''INSERT INTO cse412.source_record(source_file_id,{RECORD_FIELDS})
            SELECT %s,{RECORD_FIELDS} FROM _import_records s WHERE NOT EXISTS
            (SELECT 1 FROM cse412.source_record a WHERE a.source_file_id=%s AND a.source_row_number=s.source_row_number)
            ORDER BY s.source_row_number''', (file_id, file_id))
        self.added_records += result.rowcount
        conflict = self.connection.execute('''SELECT s.source_row_number,s.column_number
            FROM _import_observations s JOIN cse412.source_record r ON r.source_file_id=%s AND r.source_row_number=s.source_row_number
            JOIN cse412.observation a ON a.record_id=r.record_id AND a.column_number=s.column_number
            WHERE ROW(a.raw_value,a.value_kind,a.numeric_value,a.integer_value) IS DISTINCT FROM
                  ROW(s.raw_value,s.value_kind,s.numeric_value,s.integer_value) LIMIT 1''', (file_id,)).fetchone()
        if conflict:
            raise ImportConflict(f'Existing observation conflicts in {source.path.parent.name}/{source.path.name}.')
        result = self.connection.execute('''INSERT INTO cse412.observation(record_id,source_file_id,column_number,raw_value,value_kind,numeric_value,integer_value)
            SELECT r.record_id,%s,s.column_number,s.raw_value,s.value_kind,s.numeric_value,s.integer_value
            FROM _import_observations s JOIN cse412.source_record r ON r.source_file_id=%s AND r.source_row_number=s.source_row_number
            WHERE NOT EXISTS(SELECT 1 FROM cse412.observation a WHERE a.record_id=r.record_id AND a.column_number=s.column_number)''',
            (file_id, file_id))
        self.added_observations += result.rowcount
        actual = self.connection.execute('''SELECT (SELECT count(*) FROM cse412.source_record WHERE source_file_id=%s) records,
            (SELECT count(*) FROM cse412.observation WHERE source_file_id=%s) observations''', (file_id, file_id)).fetchone()
        if actual != {'records': source.records, 'observations': source.observations}:
            raise ImportConflict(f'Unexpected extra or missing rows in {source.path.name}.')
        for number, _, _, _, row in records:
            if len(row) == 1:
                self.issue(run_id, file_id, number, 'TIMESTAMP_ONLY_FINAL', 'Final record contains only an outer timestamp; absent fields remain unrecorded.')
            elif not row[0].strip():
                self.issue(run_id, file_id, number, 'INITIAL_UNTIMED', 'Initial untimed outer token preserved without assigning zero.')
        self.connection.execute("UPDATE cse412.source_file SET load_state='complete' WHERE source_file_id=%s AND load_state<>'complete'", (file_id,))

    def run(self, folder, sources):
        parts = folder.name.split('-')
        experiment = self.ensure('experiment', {'experiment_code': 'cfg-' + '-'.join(parts[:3])}, {
            'description': f'Assigned configuration code for documented input tuple Pa={parts[0]}, Pb={parts[1]}, Tw={parts[2]}; not a simulator identifier.',
        }, 'experiment_id')
        for code, quantity in zip(['PA', 'PB', 'TW'], map(int, parts[:3])):
            self.ensure('experiment_product', {'experiment_id': experiment, 'product_type_id': self.products[code]}, {
                'input_quantity': quantity, 'quantity_unit': 'wafer', 'evidence_ref': EVIDENCE,
            }, check=('input_quantity', 'quantity_unit'))
        run_id = self.ensure('simulation_run', {'source_collection': COLLECTION, 'source_folder': folder.name}, {
            'experiment_id': experiment, 'mapping_status': 'provisional', 'seed': None, 'repetition_identifier': None,
            'encoded_count_token': parts[3], 'description': 'One supplied folder provisionally represents one observed execution.',
        }, 'run_id', ('experiment_id', 'encoded_count_token'))
        self.connection.execute('''CREATE TEMP TABLE _import_records(
            source_row_number integer PRIMARY KEY,line_start integer,line_end integer,row_kind text,field_count smallint,
            raw_record text,outer_time double precision,"Phase" text,"Sigma" double precision,"tL" double precision,"tN" double precision) ON COMMIT DROP''')
        self.connection.execute('''CREATE TEMP TABLE _import_observations(
            source_row_number integer,column_number smallint,raw_value text,value_kind text,numeric_value double precision,integer_value bigint,
            PRIMARY KEY(source_row_number,column_number)) ON COMMIT DROP''')
        paths = sorted(folder.glob('*.csv'))
        for path in paths:
            self.file(run_id, sources[path])
        expected = set(self.components) - {'ga', 'gpa', 'gtw'}
        for missing in sorted(expected - {p.stem for p in paths}):
            self.issue(run_id, None, None, 'MISSING_EXPECTED_FILE',
                       f'{missing}.csv is absent from this supplied run; no source file or values were invented.', self.components[missing])
        for path in sorted(folder.glob('*.txt')):
            payload = path.read_bytes()
            self.ensure('source_file', {'run_id': run_id, 'relative_path': path.name}, {
                'component_id': None, 'file_kind': 'log', 'byte_size': len(payload), 'sha256': hashlib.sha256(payload).hexdigest(),
                'header_signature': None, 'raw_header_record': None, 'source_record_count': None,
                'full_width_count': None, 'column_count': None, 'load_state': 'artifact_only',
            }, check=('component_id', 'file_kind', 'byte_size', 'sha256'))


def verify(connection, sources):
    rows = connection.execute('''SELECT r.source_folder,f.relative_path,f.source_record_count,
        f.loaded_records,f.loaded_observations,f.has_complete_coverage FROM cse412.source_file_coverage f
        JOIN cse412.simulation_run r USING(run_id) WHERE r.source_collection=%s AND f.file_kind='csv' ''', (COLLECTION,)).fetchall()
    expected = {(source.path.parent.name, source.path.name): source for source in sources.values()}
    if len(rows) != len(expected):
        raise ImportConflict('Registered CSV coverage differs from the supplied source inventory.')
    for row in rows:
        source = expected.get((row['source_folder'], row['relative_path']))
        if source is None or not row['has_complete_coverage'] or row['loaded_records'] != source.records or row['loaded_observations'] != source.observations:
            raise ImportConflict('Source coverage verification failed.')
    for source in sources.values():
        if hashlib.sha256(source.path.read_bytes()).hexdigest() != source.sha256:
            raise ImportConflict('An original source file changed during import.')


def export_dump(connection_url, output):
    executable = shutil.which('pg_dump')
    if executable is None:
        raise ImportConflict('pg_dump is required to export the database.')
    parameters = conninfo_to_dict(connection_url)
    environment = os.environ.copy()
    if 'password' in parameters:
        environment['PGPASSWORD'] = parameters.pop('password')
    with tempfile.NamedTemporaryFile(dir=output.parent, prefix='.database-dump-', delete=False) as temporary:
        temporary_path = Path(temporary.name)
        try:
            with tempfile.TemporaryFile() as errors:
                process = subprocess.Popen([executable, '--no-owner', '--no-privileges', '--schema=cse412',
                    '--format=plain', '--dbname=' + make_conninfo(**parameters)], stdout=subprocess.PIPE, stderr=errors, env=environment)
                with gzip.GzipFile(filename='', mode='wb', fileobj=temporary, mtime=0) as packed:
                    shutil.copyfileobj(process.stdout, packed)
                process.stdout.close()
                if process.wait():
                    raise ImportConflict('pg_dump failed; the previous saved dump was preserved.')
            temporary.flush()
            if temporary_path.stat().st_size >= 95 * 1024 * 1024:
                raise ImportConflict('Compressed dump exceeds the intended GitHub file-size budget.')
            temporary_path.replace(output)
        finally:
            temporary_path.unlink(missing_ok=True)
    print(f'Saved {output.name}: {output.stat().st_size / 1024 / 1024:.1f} MiB.', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=REPOSITORY.parent / 'Project Raw Data/Two-Stage Dataset')
    parser.add_argument('--export-dump', action='store_true', help='Also save the complete compressed database dump in the repository.')
    args = parser.parse_args()
    runs, sources, profiles = discover(args.source.resolve())
    print(f'Found {len(runs)} runs, {len(sources)} CSVs, {sum(s.records for s in sources.values()):,} records, '
          f'{sum(s.observations for s in sources.values()):,} observation cells.', flush=True)
    connection_url = writable_connection()
    with psycopg.connect(connection_url, autocommit=True, row_factory=dict_row) as connection:
        if not connection.execute("SELECT pg_try_advisory_lock(hashtext('cse412-full-import')) locked").fetchone()['locked']:
            raise ImportConflict('Another dataset import is already running.')
        importer = Importer(connection)
        with connection.transaction():
            importer.metadata(sources, profiles)
        for number, folder in enumerate(runs, 1):
            with connection.transaction():
                importer.run(folder, sources)
            print(f'Imported {number}/{len(runs)}: {folder.name}', flush=True)
        connection.execute('ANALYZE cse412.source_record')
        connection.execute('ANALYZE cse412.observation')
        verify(connection, sources)
        print(f'Verified complete CSV coverage. Added {importer.added_records:,} records and '
              f'{importer.added_observations:,} observations; existing matching rows retained.', flush=True)
        if args.export_dump:
            export_dump(connection_url, REPOSITORY / 'final_database_dump.sql.gz')


if __name__ == '__main__':
    try:
        main()
    except (ImportConflict, OSError, ValueError, psycopg.Error) as failure:
        # Provider keys and database passwords are never printed.
        print(f'Import stopped ({type(failure).__name__}). {failure if isinstance(failure, ImportConflict) else "Check the source files, writable connection, and PostgreSQL logs."}', flush=True)
        raise SystemExit(1)
