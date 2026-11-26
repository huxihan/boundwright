"""fault_classifier.py 单元测试：精确区分本工具内部缺陷与目标业务仓库治理结论/用户输入错误。"""
import errno
import math
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = ROOT / 'assets/issue-feedback/scripts'
MODEL_SCRIPTS = ROOT / 'assets/understanding-model/scripts'
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
if str(MODEL_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(MODEL_SCRIPTS))

from fault_classifier import (  # noqa: E402
    CLASSIFICATION_DOMAIN,
    CLASSIFICATION_INTERNAL,
    classify_exception,
    classify_outcome,
    detect_layout_collisions,
)
from understanding_model_api import ModelError  # noqa: E402


class FaultClassifierTests(unittest.TestCase):
    def _raise_inside_fake_aek(self, aek_root: Path, rel_script: str, code_body: str):
        script_file = aek_root / rel_script
        script_file.parent.mkdir(parents=True, exist_ok=True)
        script_file.write_text(code_body, encoding='utf-8')
        ns: dict = {}
        compiled = compile(script_file.read_text(encoding='utf-8'), str(script_file), 'exec')
        exec(compiled, ns)
        try:
            ns['trigger']()
        except BaseException as exc:
            return exc
        raise AssertionError('预期触发异常但未抛出')

    def test_uncaught_runtime_exception_in_assets_is_internal_fault(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_aek = Path(tmp).resolve()
            exc = self._raise_inside_fake_aek(
                fake_aek,
                'assets/document-expression/scripts/statechart_checker.py',
                "def trigger():\n    d = {}\n    return d['secret_customer_frozen_state']\n",
            )
            res = classify_exception(exc, aek_root=fake_aek, operator='statechart_checker.analyze')
            self.assertEqual(CLASSIFICATION_INTERNAL, res['classification'])
            self.assertTrue(res['reportable'])
            self.assertEqual('uncaught-runtime-exception', res['category'])
            self.assertEqual('AEK_INTERNAL_EXCEPTION', res['errorCode'])
            self.assertEqual('KeyError', res['exceptionType'])
            self.assertEqual('assets/document-expression/scripts/statechart_checker.py', res['entryRelPath'])
            self.assertEqual('trigger', res['entryFunc'])
            # 确保分流结果绝不透传原始异常消息中的私有状态名
            serialized = str(res)
            self.assertNotIn('secret_customer_frozen_state', serialized)

    def test_sandbox_permission_error_in_assets_is_internal_fault(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_aek = Path(tmp).resolve()
            exc = self._raise_inside_fake_aek(
                fake_aek,
                'assets/system-understanding/scripts/understanding_store.py',
                "import errno\ndef trigger():\n    raise PermissionError(errno.EPERM, 'sandbox dir_fd blocked', '/Users/ceo/private')\n",
            )
            res = classify_exception(exc, aek_root=fake_aek)
            self.assertEqual(CLASSIFICATION_INTERNAL, res['classification'])
            self.assertTrue(res['reportable'])
            self.assertEqual('sandbox-io-incompatibility', res['category'])
            self.assertEqual('AEK_SANDBOX_IO', res['errorCode'])
            self.assertNotIn('/Users/ceo/private', str(res))

    def test_contract_self_check_failure_is_internal_fault(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_aek = Path(tmp).resolve()
            exc = self._raise_inside_fake_aek(
                fake_aek,
                'assets/understanding-model/scripts/validate_model.py',
                "def trigger():\n    raise ValueError('generated snapshot missing field')\n",
            )
            res = classify_exception(exc, aek_root=fake_aek, stage='contract-self-check')
            self.assertEqual(CLASSIFICATION_INTERNAL, res['classification'])
            self.assertTrue(res['reportable'])
            self.assertEqual('contract-self-check-failure', res['category'])
            self.assertEqual('AEK_CONTRACT_SELF_CHECK', res['errorCode'])

        structured = classify_outcome({
            'kind': 'contract-self-check-failure',
            'entryRelPath': 'assets/document-expression/scripts/expression_check.py',
            'entryFunc': 'validate',
            'line': 130,
        })
        self.assertEqual(CLASSIFICATION_INTERNAL, structured['classification'])
        self.assertTrue(structured['reportable'])
        self.assertEqual('AEK_CONTRACT_SELF_CHECK', structured['errorCode'])

    def test_layout_geometry_overlap_and_nan_are_internal_faults(self):
        boxes_overlap = [
            {'id': 'S1', 'parentId': None, 'x': 10, 'y': 20, 'width': 120, 'height': 60},
            {'id': 'S2', 'parentId': None, 'x': 80, 'y': 40, 'width': 120, 'height': 60},
            # 子状态在复合父状态内属于合法嵌套，不应算作兄弟重叠
            {'id': 'S3', 'parentId': 'S1', 'x': 20, 'y': 30, 'width': 50, 'height': 30},
        ]
        cols = detect_layout_collisions(boxes_overlap)
        self.assertEqual(1, len(cols))
        self.assertEqual(['S1', 'S2'], cols[0]['nodeIds'])

        res_overlap = classify_outcome({'layoutBoxes': boxes_overlap})
        self.assertEqual(CLASSIFICATION_INTERNAL, res_overlap['classification'])
        self.assertTrue(res_overlap['reportable'])
        self.assertEqual('layout-geometry-collision', res_overlap['category'])
        self.assertEqual('AEK_LAYOUT_COLLISION', res_overlap['errorCode'])

        res_nan = classify_outcome({
            'layoutBoxes': [{'id': 'S1', 'parentId': None, 'x': math.nan, 'y': 0, 'width': 100, 'height': 40}]
        })
        self.assertEqual(CLASSIFICATION_INTERNAL, res_nan['classification'])
        self.assertTrue(res_nan['reportable'])

        # 无重叠正常布局不触发故障
        clean = classify_outcome({
            'layoutBoxes': [
                {'id': 'S1', 'parentId': None, 'x': 10, 'y': 20, 'width': 100, 'height': 50},
                {'id': 'S2', 'parentId': None, 'x': 150, 'y': 20, 'width': 100, 'height': 50},
            ]
        })
        self.assertEqual(CLASSIFICATION_DOMAIN, clean['classification'])
        self.assertFalse(clean['reportable'])

    def test_domain_gap_drift_counterexample_gate_and_user_errors_are_blocked(self):
        for domain_event in (
            {'diagnosticStatus': 'GAP', 'reason': '未决业务缺口'},
            {'diagnosticStatus': 'DRIFT', 'reason': '跨模块纠缠漂移'},
            {'result': 'UNHANDLED_GAP'},
            {'kind': 'counterexample', 'counterexamples': [{'invariantId': 'inv-1'}]},
            {'kind': 'out-of-scope-modification', 'violations': [{'path': 'apps/pay/order.ts'}]},
            {'kind': 'ratchet-regression', 'regressions': [{'metric': 'driftTransitions'}]},
            {'kind': 'cli-usage-error'},
            {'status': 'rejected', 'blockers': ['缺少实跑回执']},
        ):
            res = classify_outcome(domain_event)
            self.assertEqual(CLASSIFICATION_DOMAIN, res['classification'], f'误报为工具故障: {domain_event}')
            self.assertFalse(res['reportable'])

        # ModelError 输入契约拒绝不得误报为工具内部崩溃
        try:
            raise ModelError("不支持的契约版本 '2.0'")
        except ModelError as m_err:
            res_model = classify_exception(m_err, aek_root=ROOT)
            self.assertEqual(CLASSIFICATION_DOMAIN, res_model['classification'])
            self.assertFalse(res_model['reportable'])

        # 外部目标业务仓库代码抛出的异常不得误报为 AEK 缺陷
        with tempfile.TemporaryDirectory() as ext_tmp:
            ext_root = Path(ext_tmp).resolve()
            ext_exc = self._raise_inside_fake_aek(
                ext_root,
                'apps/payment/settlement_service.py',
                "def trigger():\n    return 1 / 0\n",
            )
            res_ext = classify_exception(ext_exc, aek_root=ROOT)
            self.assertEqual(CLASSIFICATION_DOMAIN, res_ext['classification'])
            self.assertFalse(res_ext['reportable'])


if __name__ == '__main__':
    unittest.main()
