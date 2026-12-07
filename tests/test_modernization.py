"""Pruebas locales: transporte simulado; SQLite aislado para reinicio durable."""
import asyncio
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient
from pydantic import ValidationError
from app import executions
from app.main import app
from app.agent_specs import specs
from app.adapter_runtime import adapter_for, PendingAdapter
from app.adapters import ejecutar_http
from app.contracts import Exchange, Reference
from app.flow_engine import Flow, run_flow
from app.models import ObjetivoProveedor
from app.redaction import redact
from app.status import comprobar_agentes
from app.storage import SQLStore, StorageError
from app.transport import validate_url, bounded_request

CASE = ObjetivoProveedor(descripcion='Caso ficticio con datos académicos expuestos', probabilidad=3, impacto=4)


class RegistryTests(unittest.TestCase):
    def test_eight_pinned_agents_and_unknown_version(self):
        self.assertEqual(len(specs()), 8)
        self.assertTrue(all(len(s.source_commit) == 40 for s in specs().values()))
        with self.assertRaises(ValidationError):
            Exchange(agent_id='riesgos', status='completed', contract_version='9.0')
        ref = Reference(source='documento', standard='ISO/IEC 27001', edition='2022')
        self.assertEqual(ref.edition, '2022')
        self.assertFalse(ref.verified)

    def test_ssrf_rejected(self):
        validate_url('http://127.0.0.1:8180')
        validate_url('http://[::1]:8180')
        for url in ('file:///etc/passwd', 'http://a:b@service', 'http://169.254.169.254',
                    'http://service/path', 'http://service?x=secret', 'http://service:5432',
                    'http://[::ffff:169.254.169.254]', 'http://metadata.google.internal'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_url(url)
        with patch.dict(os.environ, {'PIMS_ALLOWED_HOSTS':'riesgos'}):
            validate_url('http://riesgos:8180')
            with self.assertRaises(ValueError): validate_url('http://unknown')

    def test_cyclic_flows_rejected(self):
        with self.assertRaises(ValidationError):
            Flow(id='cycle', steps=[{'id':'a','agent':'riesgos','depends_on':['b']},
                                   {'id':'b','agent':'incidentes','depends_on':['a']}])

    def test_secret_redaction_nested(self):
        with patch.dict(os.environ, {'RIESGOS_TOKEN':'fictitious-secret-value'}):
            data = redact({'nested':[{'token':'raw','message':'fictitious-secret-value'}]})
        self.assertNotIn('fictitious-secret-value', json.dumps(data))
        self.assertNotIn('raw', json.dumps(data))


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_pending_mcp_never_executes(self):
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r:self.fail('No network'))) as c:
            r = await PendingAdapter('consentimientos').execute({}, c)
        self.assertEqual(r.estado, 'adapter_pending')
        self.assertEqual(r.contrato['status'], 'adapter_pending')

    async def test_maintenance_disabled_and_version_block_network(self):
        original = json.loads(Path('config/agents.json').read_text())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'agents.json'
            for field,value,state in [('enabled',False,'disabled'),('maintenance',True,'maintenance'),('contract_version','2.0','incompatible')]:
                config = json.loads(json.dumps(original))
                next(a for a in config['agents'] if a['id']=='riesgos')[field] = value
                path.write_text(json.dumps(config))
                with patch.dict(os.environ, {'PIMS_REGISTRY_FILE':str(path),'RIESGOS_URL':'http://riesgos'}):
                    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r:self.fail('blocked'))) as c:
                        result = await ejecutar_http('riesgos', {}, c)
                    self.assertEqual(result.estado,state)

    async def test_invalid_json_timeout_and_connection(self):
        responses = [httpx.Response(200,text='no json'), httpx.Response(200,json=[]),
                     httpx.Response(200,json={'unrelated': True}),
                     httpx.Response(200,json={'puntaje':True}),
                     httpx.Response(200,json={'puntaje':'12'})]
        with patch.dict(os.environ, {'RIESGOS_URL':'http://riesgos'}):
            for response in responses:
                async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r:response)) as c:
                    self.assertNotEqual((await ejecutar_http('riesgos', {}, c)).estado,'completado')
            for error, expected_state in ((httpx.ReadTimeout, 'interrumpido'), (httpx.ConnectError, 'error')):
                def fail(req): raise error('secret must not leak', request=req)
                async with httpx.AsyncClient(transport=httpx.MockTransport(fail)) as c:
                    result = await ejecutar_http('riesgos', {}, c)
                    self.assertEqual(result.estado, expected_state)
                    self.assertNotIn('secret must not leak', result.model_dump_json())

    async def test_dsar_real_envelope_auth_and_trace(self):
        from app.tracing import trace
        from uuid import uuid4
        identity = {k:str(uuid4()) for k in ('request_id','execution_id','correlation_id')}
        def handler(req):
            self.assertEqual(req.url.path,'/api/case-analysis')
            self.assertEqual(req.headers['X-API-Key'],'fake-dsar-token')
            self.assertEqual(req.headers['X-Correlation-ID'],identity['correlation_id'])
            return httpx.Response(200,json={'status':'success','data':{
                'answer':'Revisar [1]', 'mode':'retrieval_only','evidence':[{'id':1,'source':'ISO 27001:2022'}],
                'citations':[1], 'notice':'Revisión humana'}})
        token = trace.set(identity)
        try:
            with patch.dict(os.environ, {'DSAR_URL':'http://dsar','DSAR_TOKEN':'fake-dsar-token'}):
                async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
                    result = await ejecutar_http('dsar', {'case':'Caso ficticio de acceso'}, c)
            self.assertEqual(result.estado,'completado')
            self.assertEqual(result.contrato['execution_id'],identity['execution_id'])
            self.assertEqual(result.resultado['evidence'][0]['source'],'ISO 27001:2022')
            self.assertNotIn('fake-dsar-token',result.model_dump_json())
        finally:
            trace.reset(token)

    async def test_health_does_not_claim_integration_or_auth(self):
        from app.observations import LAST
        LAST.clear()
        with patch.dict(os.environ, {'RIESGOS_URL':'http://riesgos','INCIDENTES_URL':''}):
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(200,json={}))) as c:
                data = await comprobar_agentes(c)
        risk = next(a for a in data['agentes'] if a['id']=='riesgos')
        self.assertEqual(risk['state'],'degraded')
        self.assertIsNone(risk['authenticated'])
        self.assertFalse(risk['contract_validated'])
        self.assertIsNone(risk['operation_succeeded'])

    async def test_stream_limit_and_redirect_not_followed(self):
        class Large(httpx.AsyncByteStream):
            async def __aiter__(self):
                for _ in range(10): yield b'x'*500000
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(200,stream=Large()))) as c:
            with self.assertRaises(ValueError): await bounded_request(c,'GET','http://safe/api')
        seen=[]
        def handler(r):
            seen.append(r.url)
            return httpx.Response(302,headers={'location':'http://169.254.169.254'})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler),follow_redirects=True) as c:
            r = await bounded_request(c,'GET','http://safe/api')
        self.assertEqual(r.status_code,302)
        self.assertEqual(len(seen),1)

    async def test_parallel_flow_partial_and_dependency(self):
        flow=Flow(id='test',max_parallel=2,steps=[
            {'id':'a','agent':'incidentes'}, {'id':'b','agent':'dsar'},
            {'id':'c','agent':'riesgos','depends_on':['a']}])
        seen=[]
        def handler(r):
            seen.append(r.url.host)
            if r.url.host=='dsar':
                return httpx.Response(200,json={'status':'success','data':{'answer':'a','mode':'retrieval_only','evidence':[],'citations':[]}})
            return httpx.Response(503)
        async def notify(data): pass
        with patch.dict(os.environ, {'INCIDENTES_URL':'http://incidentes','DSAR_URL':'http://dsar','RIESGOS_URL':'http://riesgos'}):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
                result=await run_flow(flow,{'a':{},'b':{'case':'caso ficticio'},'c':{}},notify,c)
        self.assertEqual(result['estado'],'parcial')
        self.assertNotIn('riesgos',seen)
        self.assertEqual(result['pasos'][2]['estado'],'waiting_for_agent')


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        path = Path(self.tmp.name)/'auth.json'
        path.write_text(json.dumps({role:{'role':role,'token_sha256':hashlib.sha256((role+'-fake-token').encode()).hexdigest()}
                                    for role in ('viewer','operator','admin')}))
        self.env = patch.dict(os.environ, {'PIMS_AUTH_FILE':str(path)})
        self.env.start()
        executions.REGISTRO.clear()
        executions.KEYS.clear()
    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()
    def test_auth_roles_and_public_health(self):
        with TestClient(app) as c:
            self.assertEqual(c.get('/health').status_code,200)
            self.assertEqual(c.get('/').status_code,401)
            viewer={'Authorization':'Bearer viewer-fake-token'}
            self.assertEqual(c.get('/api/agentes',headers=viewer).status_code,200)
            self.assertEqual(c.get('/api/admin/configuracion',headers=viewer).status_code,403)
            self.assertEqual(c.post('/api/ejecuciones',headers=viewer,json=CASE.model_dump()).status_code,403)
            self.assertEqual(c.get('/api/admin/configuracion',headers={'Authorization':'Bearer admin-fake-token'}).status_code,200)
    def test_body_limit_and_csrf_and_validation_no_echo(self):
        with TestClient(app) as c:
            headers={'Authorization':'Bearer operator-fake-token'}
            self.assertEqual(c.post('/api/ejecuciones',headers=headers,content=b'x'*65537).status_code,413)
            self.assertEqual(c.post('/api/ejecuciones',headers={**headers,'Origin':'https://attacker.example'},json=CASE.model_dump()).status_code,403)
            r=c.post('/api/ejecuciones',headers=headers,json={'secret':'DO_NOT_ECHO'})
            self.assertEqual(r.status_code,422)
            self.assertNotIn('DO_NOT_ECHO',r.text)
    def test_production_missing_auth_fails_closed(self):
        with patch.dict(os.environ, {'PIMS_ENV':'production','PIMS_AUTH_FILE':'','PIMS_TRUSTED_HOSTS':'testserver'}):
            with self.assertRaises(RuntimeError):
                with TestClient(app): pass


class DurableTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=str(Path(self.tmp.name)/'isolated.sqlite')
        self.env=patch.dict(os.environ, {'PIMS_ENV':'test','PIMS_SQLITE_TEST_PATH':self.path,'PIMS_DATABASE_URL':'','PIMS_DATABASE_URL_FILE':''})
        self.env.start()
        executions.REGISTRO.clear(); executions.KEYS.clear()
        executions.preparar()
    async def asyncTearDown(self):
        await executions.cerrar()
        executions.REGISTRO.clear(); executions.KEYS.clear()
        self.env.stop(); self.tmp.cleanup()
    async def test_completed_survives_restart_and_key_deduplicates(self):
        calls=[]
        async def runner(data, notify):
            calls.append(1)
            return {'estado':'completado','pasos':[],'resultado':{'experimento_id':'original'}}
        first=await executions.iniciar(CASE,key='test-key-123',runner=runner)
        await asyncio.gather(*list(executions.TAREAS))
        await executions.cerrar()
        executions.REGISTRO.clear(); executions.KEYS.clear(); executions.preparar()
        again=await executions.iniciar(CASE,key='test-key-123',runner=runner)
        self.assertEqual(again['solicitud_id'],first['solicitud_id'])
        self.assertEqual(again['status'],'completed')
        self.assertEqual(len(calls),1)
        changed=CASE.model_copy(update={'impacto':5})
        with self.assertRaises(ValueError): await executions.iniciar(changed,key='test-key-123',runner=runner)
    async def test_crash_recovery_without_replay(self):
        from time import time
        executions.STORE.save({'solicitud_id':'crashed','estado':'en_curso','status':'running','actualizado':time(),'pasos':[{'estado':'en_curso'}]},create=True,key='key',fingerprint='fingerprint')
        executions.STORE.close(); executions.STORE=None
        executions.preparar()
        result=executions.obtener('crashed')
        self.assertEqual(result['status'],'interrupted')
        self.assertEqual(result['pasos'][0]['estado'],'interrumpido')
        self.assertFalse(executions.TAREAS)
    async def test_cancel_and_store_failure_prevent_side_effects(self):
        started=asyncio.Event()
        async def wait(data, notify):
            started.set(); await asyncio.Event().wait()
        result=await executions.iniciar(CASE,runner=wait)
        await started.wait()
        result=await executions.cancelar(result['solicitud_id'])
        self.assertEqual(result['status'],'cancelled')
        with patch.object(executions.STORE,'save',side_effect=StorageError('unavailable')):
            with self.assertRaises(StorageError): await executions.iniciar(CASE,runner=wait)
        self.assertFalse(executions.TASK_IDS)

class FinalRegressionTests(unittest.IsolatedAsyncioTestCase):
    async def test_individual_waiting_status_matches_contract(self):
        executions.REGISTRO.clear()
        executions.KEYS.clear()
        async def unavailable(data, notify):
            return {'estado':'no_configurado', 'contrato':{'status':'waiting_for_agent'}}
        result = await executions.ejecutar_inline({}, runner=unavailable,
            operation='agent:dsar', actor='test')
        self.assertEqual(result['status'], 'waiting_for_agent')
        executions.REGISTRO.clear()

    async def test_basic_password_hash_authenticates(self):
        import base64
        from app.security import identify
        salt = bytes.fromhex('0123456789abcdef0123456789abcdef')
        digest = hashlib.scrypt(b'fictitious-password', salt=salt, n=16384, r=8, p=1).hex()
        identities = {'reader':{'role':'viewer','password_hash':salt.hex()+':'+digest}}
        header = 'Basic '+base64.b64encode(b'reader:fictitious-password').decode()
        self.assertEqual(identify(header, identities), ('reader','viewer'))
        self.assertIsNone(identify('Basic invalid', identities))
