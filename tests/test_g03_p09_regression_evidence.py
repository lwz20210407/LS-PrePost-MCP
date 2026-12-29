"""Portable identity checks for G03/P09 host captures and immutable prior contexts."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

from tests.assembly_source_evidence import OPERATIONS
from tests.part_endpoint_evidence import SELECTORS, check_endpoint_source
from tests.quality_source_evidence import QUALITY, check_after_d75

ROOT=Path(__file__).resolve().parents[1]
FOLDER=ROOT/'docs/decisions/evidence/g03-p09-regressions'
INDEX=ROOT/'docs/decisions/evidence/contact-geometry-refresh/context.json'


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def strings(value):
    if isinstance(value,dict):
        for key,item in value.items():
            yield key
            yield from strings(item)
    elif isinstance(value,list):
        for item in value:
            yield from strings(item)
    elif isinstance(value,str):
        yield value


def test_g03_p09_host_capture_binds_exact_current_sources_without_done_upgrade():
    current_file=FOLDER.parent/'g03-p09-identity-refresh'/'evidence.json'
    data=read(current_file)
    assert hashlib.sha256(current_file.read_bytes().replace(b'\r\n',b'\n')).hexdigest()=='112293c216b05e5b04298a0ddb0695aaa634ca685eb4072521a4a5e4c36a560d'
    old=FOLDER/'evidence.json'
    assert hashlib.sha256(old.read_bytes().replace(b'\r\n',b'\n')).hexdigest()==data['previous']['evidence_sha256_lf']=='89ce78f9fc5cb493b41e1847c20c76b5d84d5f62202f851e233e92866b411306'
    assert data['previous']['actual_git_revision']==read(old)['actual_git_revision']!=data['actual_git_revision']
    assert data['previous']['report_sha256_lf']==read(old)['report_sha256_lf']
    assert hashlib.sha256((current_file.parent/'report.md').read_bytes().replace(b'\r\n',b'\n')).hexdigest()==data['report_sha256_lf']
    assert current_file.stat().st_size<512*1024 and data['solver_executed'] is False
    assert all(re.search(r'[A-Za-z]:[\\/]|\\\\[^\\]+\\',value) is None for value in strings(data))
    focused,absent=data['focused'],data['sdk_absence']
    for suite in (focused,absent):
        cases=suite['cases']
        assert len(cases)==len({(r['module'],r['name']) for r in cases})==suite['passed']+suite['skipped']
        assert sum(r['passed'] is True for r in cases)==suite['passed']
    assert {(r['module'],r['name']) for r in absent['cases']} < {(r['module'],r['name']) for r in focused['cases']}
    assert absent['observation']['blocked_import_count']>0
    assert data['status']=='partial' and data['verification_level']=='L1' and data['native_executed'] is False
    assert data['working_tree_dirty'] is False and data['source_before_after_equal'] is True
    assert data['focused']['passed']==110 and data['focused']['skipped']==0
    assert data['sdk_absence']['passed']==11 and data['sdk_absence']['skipped']==45
    assert data['sdk_absence']['complete_minimal_environment'] is False
    assert data['sdk_absence']['observation']['loaded_ansys_dyna_core_modules']==[]
    latest=FOLDER.parent/'g03-p09-set-inventory'/'evidence.json'
    raw=latest.read_bytes().replace(b'\r\n',b'\n')
    assert hashlib.sha256(raw).hexdigest()=='561136fb9e3cf1e4a55da7dd026b8cc1b6331aaf63a7a6405dd6c8646070cea3'
    fresh=read(latest)
    assert fresh['previous']==dict(
        path=current_file.relative_to(ROOT).as_posix(),
        actual_git_revision=data['actual_git_revision'],
        evidence_sha256_lf=hashlib.sha256(current_file.read_bytes().replace(b'\r\n',b'\n')).hexdigest(),
        report_sha256_lf=data['report_sha256_lf'],
    )
    assert fresh['schema_version']==3 and fresh['historical_individual_tests_available'] is True
    assert fresh['actual_git_revision']=='0e1c2ddb6ad22bdf036c151be5ca2b97acb51a27'
    assert fresh['source_tree']=='26e51b090a487ba922a55d5a71fa6b86b1e4325b'
    assert fresh['source_snapshot_sha256']=='29f755c5d77ae2f93974393747385c033665ee97c4da4a9a92c92545432fe808'
    assert fresh['source_file_count']==1107 and latest.stat().st_size<512*1024
    assert all(re.search(r'[A-Za-z]:[\\/]|\\\\[^\\]+\\',value) is None for value in strings(fresh))
    assert hashlib.sha256((latest.parent/'report.md').read_bytes().replace(b'\r\n',b'\n')).hexdigest()==fresh['report_sha256_lf']
    for key in ('task_ids','status','verification_level','native_executed','solver_executed',
                'source_before_after_equal','working_tree_dirty','test_modules_sha256_lf'):
        assert fresh[key]==data[key]
    assert len(fresh['test_modules_sha256_lf'])==8
    for path,token in fresh['test_modules_sha256_lf'].items():
        historical=subprocess.check_output(['git','show',fresh['actual_git_revision']+':'+path],cwd=ROOT,timeout=30)
        assert hashlib.sha256(historical.replace(b'\r\n',b'\n')).hexdigest()==token
    for suite in ('focused','sdk_absence'):
        for field in ('cases','passed','skipped'):
            assert fresh[suite][field]==data[suite][field]
    assert fresh['sdk_absence']['complete_minimal_environment'] is False
    observation=fresh['sdk_absence']['observation']
    assert observation['loaded_ansys_dyna_core_modules']==[] and observation['blocked_import_count']>0
    assert observation['native_executed'] is False and observation['exit_code']==0
    history=_source_blobs(data)
    active=_source_blobs(fresh)
    assert history.keys()==active.keys()
    assert [p for p in history if history[p]!=active[p]]==['src/ls_prepost_mcp/domain/model/operations.py']
    inventory=fresh
    future=FOLDER.parent/'g03-p09-part-scope'/'evidence.json'
    raw=future.read_bytes().replace(b'\r\n',b'\n')
    assert hashlib.sha256(raw).hexdigest()=='b186a5f326e826fb3568ed14ba5915143a437622c663f9994a628dbbce632e42'
    fresh=read(future)
    assert fresh['previous']==dict(
        path=latest.relative_to(ROOT).as_posix(),
        actual_git_revision=inventory['actual_git_revision'],
        evidence_sha256_lf=hashlib.sha256(latest.read_bytes().replace(b'\r\n',b'\n')).hexdigest(),
        report_sha256_lf=inventory['report_sha256_lf'],
    )
    assert fresh['schema_version']==4 and fresh['historical_individual_tests_available'] is True
    assert fresh['actual_git_revision']=='612b716bdc6fc79ab7f228a440b8d74fa89a3c64'
    assert fresh['source_tree']=='24f9fc978db50c05fc3b10eb8f87cb1d0ee93e12'
    assert fresh['source_snapshot_sha256']=='85f36d1c03402f719fd277fe48f967d5066e4ff84140e69efca63fed4d9668bb'
    assert fresh['source_file_count']==1116 and future.stat().st_size<512*1024
    assert hashlib.sha256(future.with_name('report.md').read_bytes().replace(b'\r\n',b'\n')).hexdigest()==fresh['report_sha256_lf']
    assert all(re.search(r'[A-Za-z]:[\\/]|\\\\[^\\]+\\',value) is None for value in strings(fresh))
    for key in ('task_ids','status','verification_level','native_executed','solver_executed',
                'source_before_after_equal','working_tree_dirty','test_modules_sha256_lf'):
        assert fresh[key]==inventory[key]
    for suite in ('focused','sdk_absence'):
        for field in ('cases','passed','skipped'):
            assert fresh[suite][field]==inventory[suite][field]
    assert fresh['sdk_absence']['complete_minimal_environment'] is False
    observation=fresh['sdk_absence']['observation']
    assert observation['loaded_ansys_dyna_core_modules']==[] and observation['blocked_import_count']>0
    assert observation['native_executed'] is False and observation['exit_code']==0
    history,active=active,_source_blobs(fresh)
    assert history.keys()==active.keys()
    assert {p for p in history if history[p]!=active[p]}=={
        'src/ls_prepost_mcp/domain/model/operations.py','src/ls_prepost_mcp/domain/model/selectors.py'}
    prior=fresh
    latest=FOLDER.parent/'g03-p09-feature-predicate'/'evidence.json'
    raw=latest.read_bytes().replace(b'\r\n',b'\n')
    assert hashlib.sha256(raw).hexdigest()=='0566b5903716413baeb8a087d824545997d15f058c933c8fc0581e4d20b7d364'
    fresh=read(latest)
    assert fresh['previous']==dict(
        path=future.relative_to(ROOT).as_posix(),actual_git_revision=prior['actual_git_revision'],
        evidence_sha256_lf=hashlib.sha256(future.read_bytes().replace(b'\r\n',b'\n')).hexdigest(),
        report_sha256_lf=prior['report_sha256_lf'],
    )
    assert fresh['schema_version']==5 and fresh['historical_individual_tests_available'] is True
    assert fresh['actual_git_revision']=='8efc07c5290709cfabffbe11b0b29e7fccf75ac0'
    assert fresh['source_tree']=='1ef73e38d2ba8f022492ed380d505181f08f9c09'
    assert fresh['source_snapshot_sha256']=='1669a0fcb2cbe0920f6168fcc19581925b271e0d70bd0d6f9d7e634be4d6423a'
    assert fresh['source_file_count']==1143 and latest.stat().st_size<512*1024
    assert hashlib.sha256(latest.with_name('report.md').read_bytes().replace(b'\r\n',b'\n')).hexdigest()==fresh['report_sha256_lf']
    assert all(re.search(r'[A-Za-z]:[\\/]|\\\\[^\\]+\\',value) is None for value in strings(fresh))
    for key in ('task_ids','status','verification_level','native_executed','solver_executed',
                'source_before_after_equal','working_tree_dirty','test_modules_sha256_lf'):
        assert fresh[key]==prior[key]
    for suite in ('focused','sdk_absence'):
        for field in ('cases','passed','skipped'):
            assert fresh[suite][field]==prior[suite][field]
    assert fresh['sdk_absence']['complete_minimal_environment'] is False
    observation=fresh['sdk_absence']['observation']
    assert observation['loaded_ansys_dyna_core_modules']==[] and observation['blocked_import_count']>0
    assert observation['native_executed'] is False and observation['exit_code']==0
    history,active=active,_source_blobs(fresh)
    assert history.keys()==active.keys()
    assert {p for p in history if history[p]!=active[p]}=={'src/ls_prepost_mcp/domain/model/selectors.py'}
    prior=fresh
    future=latest
    latest=FOLDER.parent/'g03-p09-segment-scope'/'evidence.json'
    raw=latest.read_bytes().replace(b'\r\n',b'\n')
    assert hashlib.sha256(raw).hexdigest()=='900488272c708a4f136ce21203a5fd3b5f0e99a89e10f403dbe995724b1b6d61'
    fresh=read(latest)
    assert fresh['previous']==dict(
        path=future.relative_to(ROOT).as_posix(),actual_git_revision=prior['actual_git_revision'],
        evidence_sha256_lf=hashlib.sha256(future.read_bytes().replace(b'\r\n',b'\n')).hexdigest(),
        report_sha256_lf=prior['report_sha256_lf'],
    )
    assert fresh['schema_version']==6 and fresh['historical_individual_tests_available'] is True
    assert fresh['actual_git_revision']=='b946e7b515ffe656b47f4b25f36d8f148b241640'
    assert fresh['source_tree']=='f3fdeb79e4812d94d75025cc13fa8c25a0e22401'
    assert fresh['source_snapshot_sha256']=='56e84cec7e53f2d1d6753b0d173b2165d2ae8b1bf536475063dc1daefbe1212b'
    assert fresh['source_file_count']==1181 and latest.stat().st_size<512*1024
    assert hashlib.sha256(latest.with_name('report.md').read_bytes().replace(b'\r\n',b'\n')).hexdigest()==fresh['report_sha256_lf']
    assert all(re.search(r'[A-Za-z]:[\\/]|\\\\[^\\]+\\',value) is None for value in strings(fresh))
    for key in ('task_ids','status','verification_level','native_executed','solver_executed',
                'source_before_after_equal','working_tree_dirty','test_modules_sha256_lf'):
        assert fresh[key]==prior[key]
    for suite in ('focused','sdk_absence'):
        for field in ('cases','passed','skipped'):
            assert fresh[suite][field]==prior[suite][field]
    assert fresh['sdk_absence']['complete_minimal_environment'] is False
    observation=fresh['sdk_absence']['observation']
    assert observation['loaded_ansys_dyna_core_modules']==[] and observation['blocked_import_count']>0
    assert observation['native_executed'] is False and observation['exit_code']==0
    history,active=active,_source_blobs(fresh)
    assert history.keys()==active.keys()
    assert {p for p in history if history[p]!=active[p]}=={
        'src/ls_prepost_mcp/domain/model/'+name+'.py' for name in ('geometry','operations','quality','selectors')}
    prior=fresh
    future=latest
    latest=FOLDER.parent/'g03-p09-pid-scope'/'evidence.json'
    raw=latest.read_bytes().replace(b'\r\n',b'\n')
    assert hashlib.sha256(raw).hexdigest()=='c5e836122e9cae300dc5da904e0e41a63b6da49a514c1139cf1f7f0b1cb01420'
    fresh=read(latest)
    assert fresh['previous']==dict(
        path=future.relative_to(ROOT).as_posix(),actual_git_revision=prior['actual_git_revision'],
        evidence_sha256_lf=hashlib.sha256(future.read_bytes().replace(b'\r\n',b'\n')).hexdigest(),
        report_sha256_lf=prior['report_sha256_lf'],
    )
    assert fresh['schema_version']==7 and fresh['historical_individual_tests_available'] is True
    assert fresh['actual_git_revision']=='e2d2d955d80acf9cccbd96d9871aa30ef209c9cc'
    assert fresh['source_tree']=='576dbf519536ddabd1978c8104509c5c2a1095e9'
    assert fresh['source_snapshot_sha256']=='161e6cceee604cae07299cf59851a2c5bffb7addd3d077eb8d6e87eafa89b5a8'
    assert fresh['source_file_count']==1240 and latest.stat().st_size<512*1024
    assert hashlib.sha256(latest.with_name('report.md').read_bytes().replace(b'\r\n',b'\n')).hexdigest()==fresh['report_sha256_lf']
    assert all(re.search(r'[A-Za-z]:[\\/]|\\\\[^\\]+\\',value) is None for value in strings(fresh))
    for key in ('task_ids','status','verification_level','native_executed','solver_executed',
                'source_before_after_equal','working_tree_dirty','test_modules_sha256_lf'):
        assert fresh[key]==prior[key]
    for suite in ('focused','sdk_absence'):
        for field in ('cases','passed','skipped'):
            assert fresh[suite][field]==prior[suite][field]
    assert fresh['sdk_absence']['complete_minimal_environment'] is False
    observation=fresh['sdk_absence']['observation']
    assert observation['loaded_ansys_dyna_core_modules']==[] and observation['blocked_import_count']>0
    assert observation['native_executed'] is False and observation['exit_code']==0
    history,active=active,_source_blobs(fresh)
    assert history.keys()==active.keys()
    assert {p for p in history if history[p]!=active[p]}=={
        'src/ls_prepost_mcp/domain/model/'+name+'.py' for name in ('operations','quality','selectors')}
    prior=fresh
    future=latest
    latest=FOLDER.parent/'g03-p09-contact-guards'/'evidence.json'
    raw=latest.read_bytes().replace(b'\r\n',b'\n')
    assert hashlib.sha256(raw).hexdigest()=='627791d0351803e7321a3cdc2872329e69018be9d255addc853940995252541c'
    fresh=read(latest)
    assert fresh['previous']==dict(
        path=future.relative_to(ROOT).as_posix(),actual_git_revision=prior['actual_git_revision'],
        evidence_sha256_lf=hashlib.sha256(future.read_bytes().replace(b'\r\n',b'\n')).hexdigest(),
        report_sha256_lf=prior['report_sha256_lf'],
    )
    assert fresh['schema_version']==8 and fresh['historical_individual_tests_available'] is True
    assert fresh['actual_git_revision']=='2b639fafde8049342b796d389fd52a68b3f0bb22'
    assert fresh['source_tree']=='13c19bc59e7451af88adbbf41e32613264735bd2'
    assert fresh['source_snapshot_sha256']=='0739c7e7ba92ab87e4c6d74f9044574826856cd4af6dec6ecbdaa9c10ce1c62d'
    assert fresh['source_file_count']==1277 and latest.stat().st_size<512*1024
    assert hashlib.sha256(latest.with_name('report.md').read_bytes().replace(b'\r\n',b'\n')).hexdigest()==fresh['report_sha256_lf']
    assert all(re.search(r'[A-Za-z]:[\\/]|\\\\[^\\]+\\',value) is None for value in strings(fresh))
    for key in ('task_ids','status','verification_level','native_executed','solver_executed',
                'source_before_after_equal','working_tree_dirty'):
        assert fresh[key]==prior[key]
    quality='tests/test_keyword_engine_quality.py'
    assert prior['test_modules_sha256_lf'][quality]=='f9033c767e554deaa8bce3eb42b91cfb926bafbf26fc47d71c03386a97f62dd7'
    assert fresh['test_modules_sha256_lf']=={
        **prior['test_modules_sha256_lf'], quality:'a149591f38fd67b94a300caf9db64255f04dfb63a0048ef3bc00e7ca900aecf1'}
    for name,expected in fresh['test_modules_sha256_lf'].items():
        assert hashlib.sha256((ROOT/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==expected
    for suite in ('focused','sdk_absence'):
        for field in ('cases','passed','skipped'):
            assert fresh[suite][field]==prior[suite][field]
    assert fresh['sdk_absence']['complete_minimal_environment'] is False
    observation=fresh['sdk_absence']['observation']
    assert observation['loaded_ansys_dyna_core_modules']==[] and observation['blocked_import_count']>0
    assert observation['native_executed'] is False and observation['exit_code']==0
    history,active=active,_source_blobs(fresh)
    assert history.keys()==active.keys()
    assert {p for p in history if history[p]!=active[p]}=={
        'src/ls_prepost_mcp/domain/model/'+name+'.py' for name in ('geometry','operations','quality')}
    prior=fresh
    future=latest
    latest=FOLDER.parent/'g03-p09-quality-coverage'/'evidence.json'
    raw=latest.read_bytes().replace(b'\r\n',b'\n')
    assert hashlib.sha256(raw).hexdigest()=='34a334e0e407f328633d1b8cf8f54e88af485e5b7e2575610388ea1a515168b1'
    fresh=read(latest)
    assert fresh['previous']==dict(
        path=future.relative_to(ROOT).as_posix(),actual_git_revision=prior['actual_git_revision'],
        evidence_sha256_lf=hashlib.sha256(future.read_bytes().replace(b'\r\n',b'\n')).hexdigest(),
        report_sha256_lf=prior['report_sha256_lf'],
    )
    assert fresh['schema_version']==9 and fresh['historical_individual_tests_available'] is True
    assert fresh['actual_git_revision']=='a443cb2110d84ec6e51b8ea3cbd551f17d9368cd'
    assert fresh['source_tree']=='44c2ceabddab922de1da85e5093cf109f612443e'
    assert fresh['source_snapshot_sha256']=='c1d1535d233ce516cdb6c4f7da41403715ca8322be6e16b8d8b1044e1c5c260e'
    assert fresh['source_file_count']==1282 and latest.stat().st_size<512*1024
    assert hashlib.sha256(latest.with_name('report.md').read_bytes().replace(b'\r\n',b'\n')).hexdigest()==fresh['report_sha256_lf']
    assert all(re.search(r'[A-Za-z]:[\\/]|\\\\[^\\]+\\',value) is None for value in strings(fresh))
    for key in ('task_ids','status','verification_level','native_executed','solver_executed',
                'source_before_after_equal','working_tree_dirty'):
        assert fresh[key]==prior[key]
    assert len(fresh['test_modules_sha256_lf'])==8
    assert fresh['test_modules_sha256_lf']==prior['test_modules_sha256_lf']
    assert fresh['capture_script_sha256']=='43bb441742dccf37595a83d67fa2996bef66984ef27b2db952b05f9866b8ad7e'
    assert fresh['driver_sha256']==prior['driver_sha256']
    assert (fresh['focused']['passed'],fresh['focused']['skipped'])==(110,0)
    assert (fresh['sdk_absence']['passed'],fresh['sdk_absence']['skipped'])==(11,45)
    for name,expected in fresh['test_modules_sha256_lf'].items():
        assert hashlib.sha256((ROOT/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==expected
    for suite in ('focused','sdk_absence'):
        for field in ('cases','passed','skipped'):
            assert fresh[suite][field]==prior[suite][field]
    assert fresh['sdk_absence']['complete_minimal_environment'] is False
    observation=fresh['sdk_absence']['observation']
    assert observation['loaded_ansys_dyna_core_modules']==[] and observation['blocked_import_count']>0
    assert observation['native_executed'] is False and observation['exit_code']==0
    history,active=active,_source_blobs(fresh)
    assert history.keys()==active.keys()
    assert {p for p in history if history[p]!=active[p]}=={'src/ls_prepost_mcp/domain/model/quality.py'}
    repeated=latest.with_name('recheck-62.json')
    raw=repeated.read_bytes().replace(b'\r\n',b'\n')
    assert hashlib.sha256(raw).hexdigest()=='9cd7e3d5de25b85b475d82e19b5d3e6f717f6e400f030dbf026050bdd8ab9c29'
    older,fresh=fresh,read(repeated)
    assert fresh['schema_version']==10 and fresh['historical_individual_tests_available'] is True
    assert fresh['actual_git_revision']=='426616d8770b2c9db0ccd2f9e13104891230b436'
    assert fresh['source_tree']=='84fa9528b71db30271b98daa337c49fe61ac10dc'
    assert fresh['source_snapshot_sha256']=='fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7'
    assert fresh['source_file_count']==1295
    assert fresh['previous']==dict(
        path=latest.relative_to(ROOT).as_posix(),actual_git_revision=older['actual_git_revision'],
        evidence_sha256_lf=hashlib.sha256(latest.read_bytes().replace(b'\r\n',b'\n')).hexdigest(),
        report_sha256_lf=older['report_sha256_lf'],
    )
    assert (ROOT/fresh['report'])==repeated.with_suffix('.md')
    assert hashlib.sha256((ROOT/fresh['report']).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==fresh['report_sha256_lf']
    for field in ('task_ids','status','verification_level','source_before_after_equal','native_executed','solver_executed',
                  'working_tree_dirty','test_modules_sha256_lf','driver_sha256'):
        assert fresh[field]==older[field]
    for suite in ('focused','sdk_absence'):
        for field in ('cases','passed','skipped','driver_sha256'):
            assert fresh[suite][field]==older[suite][field]
        for field in ('log_sha256','junit_sha256','observations_sha256'):
            assert re.fullmatch('[0-9a-f]{64}',fresh[suite][field])
    assert fresh['sdk_absence']['observation']==older['sdk_absence']['observation']
    assert fresh['sdk_absence']['complete_minimal_environment'] is False
    history,active=active,_source_blobs(fresh)
    assert history.keys()==active.keys()
    assert {p for p in history if history[p]!=active[p]}=={
        'src/ls_prepost_mcp/domain/model/geometry.py','src/ls_prepost_mcp/domain/model/operations.py',
    }
    current_run=repeated.with_name('recheck-68.json')
    raw=current_run.read_bytes().replace(b'\r\n',b'\n')
    assert hashlib.sha256(raw).hexdigest()=='cdc982585e66467dd6a4c60b01304a559919fe3ca78ea367bc845bcf15c80c77'
    older,fresh=fresh,read(current_run)
    assert fresh['schema_version']==11 and fresh['historical_individual_tests_available'] is True
    assert fresh['actual_git_revision']=='ee5d35c810e1eec60c47a9795940f082dfe33741'
    assert fresh['source_tree']=='887b47436ef1bd6127a2e9150dc469e8d9575bd4'
    assert fresh['source_snapshot_sha256']=='ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1'
    assert fresh['source_file_count']==1333
    assert fresh['previous']==dict(
        path=repeated.relative_to(ROOT).as_posix(),actual_git_revision=older['actual_git_revision'],
        evidence_sha256_lf=hashlib.sha256(repeated.read_bytes().replace(b'\r\n',b'\n')).hexdigest(),
        report_sha256_lf=older['report_sha256_lf'],
    )
    assert (ROOT/fresh['report'])==current_run.with_suffix('.md')
    assert hashlib.sha256((ROOT/fresh['report']).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==fresh['report_sha256_lf']
    for field in ('task_ids','status','verification_level','source_before_after_equal','native_executed','solver_executed',
                  'working_tree_dirty','test_modules_sha256_lf','driver_sha256'):
        assert fresh[field]==older[field]
    for suite in ('focused','sdk_absence'):
        for field in ('cases','passed','skipped','driver_sha256'):
            assert fresh[suite][field]==older[suite][field]
        for field in ('log_sha256','junit_sha256','observations_sha256'):
            assert re.fullmatch('[0-9a-f]{64}',fresh[suite][field])
    assert fresh['sdk_absence']['observation']==older['sdk_absence']['observation']
    assert fresh['sdk_absence']['complete_minimal_environment'] is False
    history,active=active,_source_blobs(fresh)
    assert history.keys()==active.keys()
    assert {p for p in history if history[p]!=active[p]}=={
        'src/ls_prepost_mcp/domain/model/quality.py','src/ls_prepost_mcp/domain/model/operations.py',
    }
    assert current_run.stat().st_size<512*1024
    assert all(re.search(r'[A-Za-z]:[\\/]|\\\\[^\\]+\\',value) is None for value in strings(fresh))
    assert fresh['capture_script_sha256']=='8668a423366efa368d3667c40fc5a38a55944f2a2f561b8d648714c8c067844a'
    captured=current_run.with_name('recheck-69.json')
    raw=captured.read_bytes().replace(b'\r\n',b'\n')
    assert hashlib.sha256(raw).hexdigest()=='016f097fe57ed20533e58ca52f0210e458424d310d5ca4765258db430f90fba8'
    older,fresh=fresh,read(captured)
    assert fresh['schema_version']==12 and fresh['historical_individual_tests_available'] is True
    assert fresh['actual_git_revision']=='ac0032ef9c150d93397ac839c71ffc1e3eca97bd'
    assert fresh['source_tree']=='b77cbf08fe1f0ac16a634a42beba4bbe55911771'
    assert fresh['source_snapshot_sha256']=='1e487e37ee5e92e11a436e41ffcedf6373bd71af8962f143fe9b47a6ddb82723'
    assert fresh['source_file_count']==1344
    assert fresh['previous']==dict(
        path=current_run.relative_to(ROOT).as_posix(),actual_git_revision=older['actual_git_revision'],
        evidence_sha256_lf=hashlib.sha256(current_run.read_bytes().replace(b'\r\n',b'\n')).hexdigest(),
        report_sha256_lf=older['report_sha256_lf'],
    )
    assert (ROOT/fresh['report'])==captured.with_suffix('.md')
    assert hashlib.sha256((ROOT/fresh['report']).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==fresh['report_sha256_lf']
    for field in ('task_ids','status','verification_level','source_before_after_equal','native_executed','solver_executed',
                  'working_tree_dirty','test_modules_sha256_lf','driver_sha256'):
        assert fresh[field]==older[field]
    for suite in ('focused','sdk_absence'):
        for field in ('cases','passed','skipped','driver_sha256'):
            assert fresh[suite][field]==older[suite][field]
        for field in ('log_sha256','junit_sha256','observations_sha256'):
            assert re.fullmatch('[0-9a-f]{64}',fresh[suite][field])
    assert fresh['sdk_absence']['observation']==older['sdk_absence']['observation']
    assert fresh['sdk_absence']['complete_minimal_environment'] is False
    history,active=active,_source_blobs(fresh)
    assert history.keys()==active.keys()
    assert {p for p in history if history[p]!=active[p]}=={
        'src/ls_prepost_mcp/domain/model/geometry.py','src/ls_prepost_mcp/domain/model/operations.py',
    }
    assert captured.stat().st_size<512*1024
    assert all(re.search(r'[A-Za-z]:[\\/]|\\\\[^\\]+\\',value) is None for value in strings(fresh))
    assert fresh['capture_script_sha256']=='467cd4ef88d5e39c214c7f9ef01213cb17909b133cb3c1b155be41b3c65e326f'
    paths=list(active)
    current=subprocess.check_output(['git','hash-object','--',*paths],cwd=ROOT,text=True,timeout=30).splitlines()
    assert active[QUALITY]=='3c390ffab88494e9b6dc48288b8057dfac081521'
    assert active[SELECTORS]=='d81982c6fff4853bc8a2e6121d1f2f418d6d0f0f'
    assert active[OPERATIONS]=='b2cd3135e1dfdd3b52ebe6c0e45ec20943234047'
    after={**active, OPERATIONS:'453a7ad8680125291235029db77045359993ef33', QUALITY:'dcc8378f1b951f581d8df46a5146b6babd1588b6',
           SELECTORS:'b9fdddcd3be56c991a0cd40efae72e475caf9a54'}
    assert dict(zip(paths,current,strict=True))==after
    for row in fresh['product_and_test_source_identity']:
        if row['path']==SELECTORS:
            check_endpoint_source(row['path'],row['sha256_lf'])
        else:
            check_after_d75(row['path'],row['sha256_lf'])


def _source_blobs(data):
    identities=data['product_and_test_source_identity']
    assert len(identities)==len({row['path'] for row in identities})==6
    paths=[row['path'] for row in identities]
    recorded=subprocess.check_output(['git','ls-tree','-r',data['actual_git_revision'],'--',*paths],cwd=ROOT,text=True,timeout=30).splitlines()
    blobs={row.split('\t',1)[1]:row.split('\t',1)[0].split()[2] for row in recorded}
    assert blobs=={row['path']:row['git_blob_id'] for row in identities}
    for item in identities:
        blob=subprocess.check_output(['git','cat-file','blob',item['git_blob_id']],cwd=ROOT,timeout=30)
        assert hashlib.sha256(blob.replace(b'\r\n',b'\n')).hexdigest()==item['sha256_lf']
    return blobs


def test_g03_p09_refresh_preserves_the_previous_seven_roles_and_mesh_archive():
    index=read(INDEX)
    previous=index['previous_current_before_G03_P09']
    assert len(previous)==7
    for task,row in previous.items():
        assert hashlib.sha256((ROOT/row['path']).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==row['sha256_lf']
        assert row['path']!=index['current'][task]['path']
        assert row['actual_git_revision']!=index['current'][task]['actual_git_revision']
    mesh=index['previous_mesh_readback_before_G03_P09']
    assert mesh['path']!=index['current_mesh_readback']['path']
    for name,key in (('evidence.json','evidence_sha256_lf'),('report.md','report_sha256_lf')):
        assert hashlib.sha256((ROOT/mesh['path']/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==mesh[key]


def test_g03_p09_report_keeps_original_failed_contexts_and_privacy():
    data=read(FOLDER/'evidence.json')
    assert data['g03_original_main']['failed']==1 and data['g03_original_main']['passed']==1
    assert data['g03_legacy']['failed']==3 and data['g03_legacy']['passed']==1
    assert data['p09_original_main']['failed']==4
    assert data['p09_original_main']['working_tree_dirty'] is True
    assert data['p09_original_main']['original_test_recovered_and_capture_hash_verified'] is True
    assert data['p09_original_main']['new_red_execution_claimed'] is False
    assert data['p09_original_main']['missing_endpoint_public_ok_was_already_false_due_to_dangling_reference'] is True
    assert data['g03_legacy']['actual_git_revision']!=data['g03_original_main']['actual_git_revision']
    assert all(row['identical'] for row in data['legacy_quality_byte_equality']['checks'])
    assert hashlib.sha256((FOLDER/data['report']).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==data['report_sha256_lf']
    assert (FOLDER/'evidence.json').stat().st_size<512*1024
    assert all(re.search(r'[A-Za-z]:[\\/]|\\\\[^\\]+\\',value) is None for value in strings(data))
