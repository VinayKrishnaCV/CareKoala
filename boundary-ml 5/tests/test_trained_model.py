import unittest
from unittest.mock import Mock
from boundary_ml.trained_model import TrainedModel,parse_score,windows,level
from boundary_ml.schemas import AnalyzeRequest,Analysis
from boundary_ml.trained_prompt import normalize_ocr

class TrainedModelTests(unittest.TestCase):
    def test_screen_cache_preserves_local_ids_and_does_not_survive_next_capture(self):
        requests = [AnalyzeRequest(conversation_id="one", messages=[
            {"id": identifier, "speaker": "other", "text": "same window"}
        ]) for identifier in ("M1", "M40")]
        model = TrainedModel()
        model.score_window = Mock(side_effect=[(7, "harassment"), (0, "safe")])
        responses = model.analyze_screen(requests)
        self.assertEqual([r.concerns[0].evidence_ids for r in responses], [["M1"], ["M40"]])
        self.assertEqual(model.score_window.call_count, 1)
        self.assertEqual(model.analyze_screen(requests)[0].score, 0)
        self.assertEqual(model.score_window.call_count, 2)

    def test_full_window_keeps_even_the_last_of_forty_short_rows(self):
        request = AnalyzeRequest(conversation_id="forty", messages=[
            {"id": f"M{i}", "speaker": "other", "text": "sample" if i < 40 else "warning"}
            for i in range(1, 41)
        ])
        model = TrainedModel()
        model.score_window = Mock(return_value=(7, "harassment"))
        result = model.analyze(request)
        self.assertEqual(result.windows, 1)
        self.assertEqual(result.concerns[0].evidence_ids, [row.id for row in request.messages])

    def test_unrelated_substrings_do_not_displace_the_scored_message(self):
        texts = ["I"] * 12 + ["x" * 520, "specific concern: I need help"]
        request = AnalyzeRequest(conversation_id="duplicates", messages=[
            {"id": f"M{i}", "speaker": "other", "text": text}
            for i, text in enumerate(texts, 1)
        ])
        model = TrainedModel()
        model.score_window = lambda t: (8, "self_harm") if "specific concern" in t else (0, "safe")
        self.assertEqual(model.analyze(request).concerns[0].evidence_ids, ["M14"])

    def test_identical_windows_scored_once_per_request_and_never_across_requests(self):
        request = AnalyzeRequest(conversation_id="repeat", messages=[
            {"id": name, "speaker": "other", "text": "z" * 520}
            for name in ("first", "second", "third")
        ])
        model = TrainedModel()
        model.score_window = Mock(side_effect=[(6, "harassment"), (0, "safe")])
        result = model.analyze(request)
        self.assertEqual(result.windows, 3)
        self.assertEqual(result.concerns[0].evidence_ids, ["first"])
        self.assertEqual(model.analyze(request).score, 0)
        self.assertEqual(model.score_window.call_count, 2)

    def test_long_and_multiline_source_ids_survive_splitting(self):
        from boundary_ml.trained_model import message_windows
        messages = [("a", "intro\nsecond line"), ("b", "b" * 550), ("c", "tail")]
        self.assertEqual(list(message_windows(messages)), [
            ("intro\nsecond line", ["a"]), ("b" * 520, ["b"]),
            ("b" * 30 + "\ntail", ["b", "c"]),
        ])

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

    def test_ocr_repairs_capital_i_only_inside_recognized_words(self):
        for source, expected in [
            ("I need heIp for myseIf.", "I need help for myself."),
            ("stiII feeI aIone", "still feel alone"),
            ("pIeasｅ he\u200bIp", "please help"),
            ("I made dinner for myseIf", "I made dinner for myself"),
            ("peopIe shouId taIk", "people should talk"),
        ]:
            self.assertEqual(normalize_ocr(source), expected)
            self.assertEqual(normalize_ocr(expected), expected)

    def test_ocr_leaves_names_identifiers_and_addresses_alone(self):
        for source in [
            "I am I, ClassID, ThisIsAmerica, myIdentifier, AI, HELP",
            "https://heIp.test/myseIf @myseIf heIp@example.com #heIp",
            "heIp2 heIp_id heIp-desk heIp.txt",
        ]:
            self.assertEqual(normalize_ocr(source), source)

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
