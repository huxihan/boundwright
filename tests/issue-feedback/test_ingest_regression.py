"""ingest_regression.py 单元测试：验证从 Issue Markdown 合法提取入库实跑与各类恶意投毒载荷拦截。"""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = ROOT / 'assets/issue-feedback/scripts'
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from feedback_scrubber import render_issue_markdown  # noqa: E402
from ingest_regression import IngestError, ingest_from_file, ingest_from_markdown_text  # noqa: E402
from validate_feedback import loads_strict_json  # noqa: E402


class IngestRegressionTests(unittest.TestCase):
    def _load_example_repro(self) -> dict:
        ex_path = ROOT / 'assets/issue-feedback/contracts/examples/minimal-repro.json'
        return loads_strict_json(ex_path.read_text(encoding='utf-8'))

    def test_valid_issue_markdown_ingests_and_executes_in_crowdsourced_runner(self):
        repro = self._load_example_repro()
        title, body = render_issue_markdown(repro)
        issue_md = f'# {title}\n\n{body}'

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp).resolve()
            md_file = tmp_root / 'community-issue-42.md'
            md_file.write_text(issue_md, encoding='utf-8')
            cases_out = tmp_root / 'cases'

            res = ingest_from_file(md_file, issue_id=42, output_dir=cases_out, authorized_root=tmp_root)
            self.assertEqual('ingested', res['status'])
            self.assertEqual('issue-42-e5bafb718957.json', res['filename'])
            self.assertTrue(Path(res['caseFile']).is_file())

            # 调用通用表驱动回归运行器实跑新入库的夹具，验证自动发现与通过
            env = dict(os.environ, BW_CROWDSOURCED_CASES_DIR=str(cases_out))
            proc = subprocess.run(
                [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests/crowdsourced-regressions'],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(0, proc.returncode, proc.stderr or proc.stdout)
            self.assertIn('OK', proc.stderr + proc.stdout)

    def test_poisoned_or_non_anonymous_payloads_are_strictly_rejected(self):
        base = self._load_example_repro()

        def _wrap_md(obj: dict) -> str:
            return f"## Issue\n\n```json bw-repro\n{json.dumps(obj, ensure_ascii=False, indent=2)}\n```\n"

        # 1) 注入未授权顶层字段或代码片段
        extra_key = copy.deepcopy(base)
        extra_key['__ malicious_eval __'] = "__import__('os').system('id')"

        # 2) 状态标识符违反 ^(M|S|E|G|I)\d+$（夹带业务名或注入字符）
        bad_state_id = copy.deepcopy(base)
        bad_state_id['topology']['stateMachines'][0]['states'][3]['id'] = 'payment_frozen'

        # 3) 模块标识符违反匿名正则
        bad_mod_id = copy.deepcopy(base)
        bad_mod_id['topology']['modules'][0]['id'] = 'secret_corp_mod'

        # 4) 栈帧路径包含路径遍历 ..
        path_traversal = copy.deepcopy(base)
        path_traversal['fault']['entryRelPath'] = 'assets/../../etc/passwd.py'

        # 5) 伪造不匹配的指纹或带版本后缀的 schema
        spoofed_fp = copy.deepcopy(base)
        spoofed_fp['fingerprint'] = 'bw-fault:000000000000'
        versioned_schema = copy.deepcopy(base)
        versioned_schema['schema'] = 'bw-repro-v1'
        legacy_prefix_fp = copy.deepcopy(base)
        legacy_prefix_fp['fingerprint'] = 'legacy-fault:e5bafb718957'

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp).resolve()
            cases_out = tmp_root / 'cases'

            for label, bad_obj in (
                ('extra-unauthorized-field', extra_key),
                ('non-anonymous-state-id', bad_state_id),
                ('non-anonymous-module-id', bad_mod_id),
                ('entry-path-traversal', path_traversal),
                ('spoofed-fingerprint', spoofed_fp),
                ('versioned-schema-rejected', versioned_schema),
                ('legacy-prefix-fingerprint-rejected', legacy_prefix_fp),
            ):
                with self.subTest(case=label):
                    with self.assertRaises(IngestError):
                        ingest_from_markdown_text(
                            _wrap_md(bad_obj),
                            issue_id=99,
                            output_dir=cases_out,
                            authorized_root=tmp_root,
                        )

            # 6) 非法 Issue 编号（路径遍历攻击）
            valid_md = _wrap_md(base)
            with self.assertRaises(IngestError):
                ingest_from_markdown_text(
                    valid_md,
                    issue_id='../evil',
                    output_dir=cases_out,
                    authorized_root=tmp_root,
                )

            # 7) JSON 含非标准 NaN 常量
            nan_md = '```json bw-repro\n{"schema": NaN}\n```\n'
            with self.assertRaises(IngestError):
                ingest_from_markdown_text(
                    nan_md,
                    issue_id=100,
                    output_dir=cases_out,
                    authorized_root=tmp_root,
                )

            # 确认任何被拒载荷均未在 cases 目录留下文件
            self.assertFalse(cases_out.exists() and list(cases_out.glob('*.json')))


if __name__ == '__main__':
    unittest.main()
