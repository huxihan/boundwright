#!/usr/bin/env python3
"""全仓确定性回归入口（100% Python 3 标准库，兼容标准 Agent 沙箱）。

按独立子进程顺序运行全部模块单元测试与端到端双轨冒烟，避免同名测试模块跨目录导入冲突；
可选执行契约示例、双轨蓝图端到端构建与本仓按需自举硬化门禁核验（--contracts），
以及核心文档 Markdown 相对链接与 .gitignore 一致性核验（--links）。
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SUITES = (
    ('onboarding-and-distribution', 'tests/onboarding-and-distribution'),
    ('repository-investigation', 'tests/repository-investigation'),
    ('system-understanding', 'tests/system-understanding'),
    ('understanding-model', 'tests/understanding-model'),
    ('document-expression', 'tests/document-expression'),
    ('repo-hardening', 'tests/repo-hardening'),
    ('issue-feedback', 'tests/issue-feedback'),
    ('crowdsourced-regressions', 'tests/crowdsourced-regressions'),
    ('e2e-smoke', 'tests/e2e'),
)


def run_cmd(cmd, *, env=None):
    proc = subprocess.run(cmd, cwd=ROOT, env=env, text=True, capture_output=True)
    if proc.returncode != 0:
        sys.stderr.write(f'\n[FAIL] {" ".join(str(x) for x in cmd)}\n')
        if proc.stdout:
            sys.stderr.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        raise SystemExit(proc.returncode)
    return proc


def ensure_self_bootstrap():
    """确保本地被 .gitignore 忽略的 .boundwright/ 自举蓝图与硬化快照已基于最新受控源码构建。"""
    verify_proc = subprocess.run(
        [
            sys.executable,
            'assets/repo-hardening/scripts/hardening_cli.py',
            'verify',
            '--workspace',
            '.',
            '--require-runtime',
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
    )
    if verify_proc.returncode != 0:
        run_cmd([sys.executable, 'assets/repo-hardening/scripts/build_self_bootstrap.py'])


def run_unit_suites():
    total = 0
    summary = {}
    for name, rel_dir in SUITES:
        proc = run_cmd([sys.executable, '-m', 'unittest', 'discover', '-s', rel_dir])
        combined = (proc.stdout or '') + '\n' + (proc.stderr or '')
        match = re.search(r'Ran\s+(\d+)\s+tests?', combined)
        count = int(match.group(1)) if match else 0
        total += count
        summary[name] = count
    return total, summary


def run_contract_checks():
    run_cmd([
        sys.executable,
        'assets/repository-investigation/scripts/validate_investigation.py',
        'assets/repository-investigation/contracts/examples/minimal.json',
    ])
    run_cmd([
        sys.executable,
        'assets/system-understanding/scripts/validate_understanding.py',
        'assets/system-understanding/contracts/examples/partial-freeze.json',
    ])
    for stem in ('snapshot-protocol', 'community'):
        run_cmd([
            sys.executable,
            'assets/understanding-model/scripts/validate_model.py',
            f'assets/understanding-model/contracts/examples/{stem}.json',
            '--tasks',
            f'assets/understanding-model/contracts/examples/{stem}-tasks.json',
        ])
    run_cmd([
        sys.executable,
        'assets/repo-hardening/scripts/hardening_store.py',
        'validate',
        'assets/repo-hardening/contracts/examples/minimal-manifest.json',
    ])
    run_cmd([
        sys.executable,
        'assets/issue-feedback/scripts/validate_feedback.py',
        'assets/issue-feedback/contracts/examples/minimal-repro.json',
    ])

    ensure_self_bootstrap()
    run_cmd([
        sys.executable,
        'assets/understanding-model/scripts/validate_model.py',
        '.boundwright/self-bootstrap/model/snapshots/snapshot-00000001/model.json',
        '--tasks',
        '.boundwright/self-bootstrap/model/snapshots/snapshot-00000001/tasks.json',
    ])
    run_cmd([
        sys.executable,
        'assets/document-expression/scripts/expression_check.py',
        'validate',
        '.boundwright/self-bootstrap/blueprint/snapshots/snapshot-00000001',
    ])
    run_cmd([
        sys.executable,
        'assets/repo-hardening/scripts/hardening_cli.py',
        'verify',
        '--workspace',
        '.',
        '--require-runtime',
    ])
    with tempfile.TemporaryDirectory() as tmp:
        tmp_root = Path(tmp).resolve()
        demo_out = tmp_root / 'bw-blueprint-demo'
        run_cmd([sys.executable, 'tests/document-expression/build_demo.py', '--output', str(demo_out)])
        for case in ('snapshot-protocol', 'community'):
            snap = demo_out / case / 'blueprint/snapshots/snapshot-00000001'
            run_cmd([sys.executable, 'assets/document-expression/scripts/expression_check.py', 'validate', str(snap)])

        # 离线 wheel 打包、隔离安装与外部空目录 CLI 冒烟校验
        wheel_dir = tmp_root / 'wheel-dist'
        site_dir = tmp_root / 'wheel-site'
        ext_ws = tmp_root / 'ext-workspace'
        pg_out = tmp_root / 'ext-playground'
        site_dir.mkdir()
        ext_ws.mkdir()
        build_proc = run_cmd([
            sys.executable,
            '-c',
            f'import _bw_build_backend as b; print(b.build_wheel({str(wheel_dir)!r}))',
        ])
        wheel_file = wheel_dir / build_proc.stdout.strip()
        pip_probe = subprocess.run([sys.executable, '-m', 'pip', '--version'], capture_output=True, text=True)
        if pip_probe.returncode == 0:
            run_cmd([
                sys.executable, '-m', 'pip', 'install',
                '--no-index', '--no-deps', '--no-compile',
                '--target', str(site_dir), str(wheel_file),
            ])
        else:
            import zipfile
            with zipfile.ZipFile(wheel_file, 'r') as zf:
                zf.extractall(site_dir)

        smoke_code = (
            'import json, os, sys\n'
            f'os.environ["BOUNDWRIGHT_HOME"] = {str(tmp_root / "bw-home")!r}\n'
            f'sys.path = [{str(site_dir)!r}] + [p for p in sys.path if {str(ROOT)!r} not in p]\n'
            'from boundwright.cli import main\n'
            f'assert main(["doctor", "--workspace", {str(ext_ws)!r}, "--json"]) == 0\n'
            f'assert main(["status", "--workspace", {str(ext_ws)!r}, "--json"]) == 0\n'
            f'assert main(["playground", "--output", {str(pg_out)!r}, "--json"]) == 0\n'
            f'assert main(["bootstrap", "--workspace", {str(pg_out)!r}, "--no-auto-host", "--json"]) == 0\n'
            f'assert main(["export-html", "--workspace", {str(pg_out)!r}, "--json"]) == 0\n'
        )
        proc = subprocess.run([sys.executable, '-I', '-c', smoke_code], cwd=ext_ws, capture_output=True, text=True)
        if proc.returncode != 0:
            sys.stderr.write('\n[FAIL] 离线 wheel 安装冒烟失败:\n' + (proc.stderr or proc.stdout))
            raise SystemExit(proc.returncode)


def run_link_checks():
    md_files = (
        [ROOT / 'README.md', ROOT / 'README.en.md']
        + sorted((ROOT / 'docs/design').rglob('*.md'))
        + sorted((ROOT / 'assets').rglob('*.md'))
        + sorted((ROOT / 'skills').rglob('*.md'))
    )
    missing = []
    targets = set()
    for md in md_files:
        text = md.read_text(encoding='utf-8')
        for match in re.finditer(r'\[([^\]]+)\]\(([^)]+)\)', text):
            raw = match.group(2).split('#')[0].strip()
            if not raw or raw.startswith(('http://', 'https://', 'mailto:')):
                continue
            resolved = (md.parent / raw).resolve()
            if not resolved.exists():
                missing.append(f'{md.relative_to(ROOT)} -> {raw}')
                continue
            try:
                rel = resolved.relative_to(ROOT).as_posix()
                targets.add((md.relative_to(ROOT).as_posix(), rel))
            except ValueError:
                missing.append(f'{md.relative_to(ROOT)} -> 越界路径 {raw}')
    if missing:
        raise SystemExit('[FAIL] 存在缺失或越界的文档链接:\n  ' + '\n  '.join(missing))

    if (ROOT / '.git').exists() and targets:
        env = dict(os.environ, GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null', GIT_OPTIONAL_LOCKS='0')
        unique_paths = sorted({rel for _, rel in targets})
        proc = subprocess.run(
            ['git', 'check-ignore', '--stdin', '-z'],
            cwd=ROOT,
            env=env,
            input=b''.join(p.encode('utf-8') + b'\0' for p in unique_paths),
            capture_output=True,
        )
        if proc.returncode in (0, 1):
            ignored = {p.decode('utf-8') for p in proc.stdout.split(b'\0') if p}
            bad_ignored = [f'{src} -> {dst}' for src, dst in sorted(targets) if dst in ignored]
            if bad_ignored:
                raise SystemExit('[FAIL] 核心文档链接指向了被 .gitignore 忽略的路径（远端克隆将 404）:\n  ' + '\n  '.join(bad_ignored))
    return len(targets)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--contracts', action='store_true', help='额外校验契约示例、端到端合成构建、离线打包与按需自举门禁')
    parser.add_argument('--links', action='store_true', help='额外校验核心文档相对链接存在且未被 .gitignore 屏蔽')
    args = parser.parse_args()

    total_tests, suites = run_unit_suites()
    report = {'status': 'passed', 'unitTests': {'total': total_tests, 'suites': suites}}
    if args.contracts:
        run_contract_checks()
        report['contractsAndDemoBuild'] = 'passed'
    if args.links:
        report['verifiedDocLinks'] = run_link_checks()
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
