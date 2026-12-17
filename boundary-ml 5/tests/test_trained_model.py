import unittest
from unittest.mock import Mock
from boundary_ml.trained_model import TrainedModel,parse_score,windows,level
from boundary_ml.schemas import AnalyzeRequest,Analysis
from boundary_ml.trained_prompt import normalize_ocr

class TrainedModelTests(unittest.TestCase):
    def test_protect_adapter_and_model_label(self):
        from boundary_ml.trained_model import assets, MODEL_NAME
        from pathlib import Path
        self.assertEqual(Path(assets()['adapter']).name, 'carekoala-lora-v5-protect.gguf')
        self.assertIn('V5 Protect', MODEL_NAME)
        model = TrainedModel()
        model.score_window = Mock(return_value=(8, 'self_harm'))
        request = AnalyzeRequest(conversation_id='protect', messages=[
            {'id': 'M1', 'speaker': 'other', 'text': 'test message'}])
        result = model.analyze(request)
        self.assertEqual(result.model, MODEL_NAME)
        self.assertEqual(result.score, 8)
        self.assertTrue(result.contact_guardian)

    def test_ocr_normalization_preserves_other_scripts_and_numbers(self):
        self.assertEqual(normalize_ocr("Ｈｅｌｌｏ wo\u200brld hеllo"), "Hello world hello")
        for text in ["Привет Россия", "你好世界", "नमस्ते", "10:30 2026", "a b\nc", "👩‍💻"]:
            self.assertEqual(normalize_ocr(text), text)

    def test_normalization_precedes_windowing_and_preserves_evidence(self):
        request = AnalyzeRequest(conversation_id="ocr", messages=[
            {"id": "M1", "speaker": "other", "text": "x" * 520},
            {"id": "M2", "speaker": "other", "text": "s\u200bample " * 70},
        ])
        model = TrainedModel()
        model.score_window = Mock(side_effect=[(0, "safe"), (6, "harassment")])
        result = model.analyze(request)
        self.assertEqual(result.windows, 2)
        self.assertEqual(model.score_window.call_args.args[0], ("sample " * 70).strip())
        self.assertEqual(result.concerns[0].evidence_ids, ["M2"])
        self.assertIn("\u200b", request.messages[1].text)

    def test_strict_score_parser(self):
        self.assertEqual(parse_score('10, "category": "self_harm"'),(10,'self_harm'))
        for value in ['11, "category":"safe"','true, "category":"safe"','-1, "category":"safe"','7.5, "category":"safe"','7, "category":"invented"','oops']:
            with self.assertRaises((ValueError,TypeError)):parse_score(value)
    def test_thresholds(self):
        self.assertEqual([level(x) for x in [0,3,4,6,7,8,9,10]],['none','none','watch','alert','alert','alert','emergency','emergency'])
    def test_notifications_begin_at_six(self):
        request=AnalyzeRequest(conversation_id='threshold',messages=[{'id':'M1','speaker':'other','text':'test content'}])
        model=TrainedModel()
        for score in range(11):
            model.score_window=Mock(return_value=(score,'self_harm'))
            result=model.analyze(request)
            self.assertEqual(result.contact_guardian,score>=6)
            self.assertEqual(result.status,'concern_detected' if score>=6 else 'no_clear_concern')
    def test_all_windows_scored_and_late_alert_preserved(self):
        text='\n'.join(('safe '+str(i)+' x'*250) for i in range(12))+'\nlate warning'
        chunks=windows(text)
        self.assertGreater(len(chunks),8)
        self.assertTrue(all(len(w)<=520 for w in chunks))
        request=AnalyzeRequest(conversation_id='test',messages=[{'id':f'M{i}','speaker':'other','text':chunk} for i,chunk in enumerate(chunks)])
        model=TrainedModel();model.score_window=Mock(side_effect=lambda t:(9,'self_harm') if 'late warning' in t else (0,'safe'))
        result=model.analyze(request)
        self.assertEqual(result.score,9);self.assertTrue(result.contact_guardian)
        self.assertEqual(model.score_window.call_count,len(chunks))
        self.assertIn(f'M{len(chunks)-1}',result.concerns[0].evidence_ids)
    def test_score_policy_cannot_disagree(self):
        with self.assertRaises(ValueError):Analysis(status='no_clear_concern',score=8,category='self_harm',level='alert',contact_guardian=False)
