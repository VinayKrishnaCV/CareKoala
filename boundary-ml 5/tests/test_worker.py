import os
import subprocess
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from boundary_ml.api import SESSION, app,run_inference
from boundary_ml.schemas import AnalyzeRequest

class WorkerTests(unittest.TestCase):
    payload = {"conversation_id": "test", "messages": [{"id": "M1", "speaker": "other", "text": "hello"}], "boundaries": []}

    @patch.dict(os.environ, {"CAREKOALA_MOCK": "1"})
    @patch("boundary_ml.api.run_inference")
    def test_screen_batch_runs_once_even_in_mock_environment(self, run):
        reply = '{"status":"no_clear_concern","concerns":[]}'
        run.return_value = subprocess.CompletedProcess([], 0, f'[{reply},{reply}]', '')
        client = TestClient(app, headers={"Authorization": "Bearer " + SESSION.decode()})
        self.assertTrue(client.get("/health").json()["screen_batches"])
        response = client.post("/analyze/screen", json={"requests": [self.payload] * 2})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 2)
        run.assert_called_once()
        self.assertEqual(len(run.call_args.args[0].requests), 2)

    @patch("boundary_ml.api.run_inference")
    def test_screen_batch_is_bounded_and_fails_closed_on_incomplete_response(self, run):
        client = TestClient(app, headers={"Authorization": "Bearer " + SESSION.decode()})
        for rows in ([], [self.payload] * 5, [self.payload, dict(self.payload, conversation_id="other")]):
            self.assertEqual(client.post("/analyze/screen", json={"requests": rows}).status_code, 422)
        run.assert_not_called()
        run.return_value = subprocess.CompletedProcess([], 0, '[]', '')
        response = client.post("/analyze/screen", json={"requests": [self.payload]})
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("hello", response.text)

    @unittest.skipUnless(os.name=='nt','Windows tree cleanup')
    @patch('boundary_ml.api.subprocess.run')
    @patch('boundary_ml.api.subprocess.Popen')
    def test_timeout_terminates_model_descendants_before_return(self,popen,run):
        child=popen.return_value;child.pid=12345
        child.communicate.side_effect=[subprocess.TimeoutExpired('worker',180),('','')]
        with self.assertRaises(subprocess.TimeoutExpired):run_inference(AnalyzeRequest.model_validate(self.payload))
        self.assertEqual(run.call_args.args[0],['taskkill','/PID','12345','/T','/F'])
        self.assertEqual(child.communicate.call_count,2)

    @patch.dict(os.environ, {"CAREKOALA_MOCK": "0"})
    @patch("boundary_ml.api.run_inference")
    def test_worker_is_waited_for_and_release_remains_available(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, '{"status":"no_clear_concern","concerns":[],"clarifying_question":null}', '')
        client = TestClient(app, headers={"Authorization": "Bearer " + SESSION.decode()})
        self.assertEqual(client.post('/analyze', json=self.payload).status_code, 200)
        self.assertEqual(run.call_args.args[0].conversation_id,'test')
        self.assertEqual(client.post('/model/release').status_code, 200)

    @patch.dict(os.environ, {"CAREKOALA_MOCK": "0"})
    @patch("boundary_ml.api.run_inference", side_effect=subprocess.TimeoutExpired('worker', 180))
    def test_timeout_is_safe_and_releases_lock(self, run):
        client = TestClient(app, headers={"Authorization": "Bearer " + SESSION.decode()})
        self.assertEqual(client.post('/analyze', json=self.payload).status_code, 503)
        self.assertEqual(client.post('/model/release').status_code, 200)


class RealEndpointTests(unittest.TestCase):
    @patch.dict(os.environ, {"CAREKOALA_MOCK": "1"})
    @patch("boundary_ml.api.run_inference")
    def test_real_endpoint_cannot_silently_use_mock(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, '{"status":"no_clear_concern","concerns":[],"clarifying_question":null}', '')
        response=TestClient(app, headers={"Authorization": "Bearer " + SESSION.decode()}).post('/analyze/real',json=WorkerTests.payload)
        self.assertEqual(response.status_code,200)
        run.assert_called_once()
