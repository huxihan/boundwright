import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'assets/repo-hardening/scripts'))
from hardening_gates import analyze_source_file, check_static_boundaries  # noqa: E402


def base_ts_manifest():
    return dict(
        hostStack=dict(
            languages=['typescript', 'python', 'go'],
            tsconfigPaths=['tsconfig.json'],
        ),
        protectedZones=[
            dict(kind='shared-infra', moduleId='shared-db', mode='call-only', paths=['src/shared/db.ts']),
            dict(kind='module', moduleId='legacy-diet', mode='black-box', paths=['src/modules/diet/internal.ts']),
        ],
        modules=[
            dict(
                moduleId='posts',
                mode='active-hardening',
                governanceLevel='L2',
                ownedPaths=['src/modules/posts/index.ts', 'src/modules/posts/private_repo.ts'],
                publicEntryPaths=['src/modules/posts/index.ts'],
                pureKernelPaths=['src/modules/posts/post.kernel.ts', 'src/modules/posts/py_kernel.py'],
                pureKernelGlobs=['src/modules/posts/**/*kernel*', 'src/modules/posts/**/*sprout*'],
                entangledPaths=[],
                forbiddenImports=['@nestjs/*', '@prisma/client', 'ioredis', 'fs', 'node:fs', 'subprocess', 'importlib'],
            ),
            dict(
                moduleId='im',
                mode='active-hardening',
                governanceLevel='L1',
                ownedPaths=['src/modules/im/service.ts'],
                publicEntryPaths=['src/modules/im/service.ts'],
                pureKernelPaths=['src/modules/im/connect.sprout.ts'],
                pureKernelGlobs=['src/modules/im/**/*sprout*'],
                entangledPaths=['src/legacy/entangled_hub.ts'],
                forbiddenImports=['@nestjs/*', '@prisma/client', 'socket.io'],
            ),
        ],
    )


class StaticBoundaryGatesTests(unittest.TestCase):
    def test_clean_boundaries_and_commented_imports_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            (ws / 'tsconfig.json').write_text(
                '{\n  // JSONC 注释\n  "compilerOptions": {\n    "baseUrl": ".",\n    "paths": { "@app/*": ["src/*"], }\n  }\n}\n',
                encoding='utf-8',
            )
            files = {
                'src/shared/db.ts': 'export const db = () => true;\n',
                'src/modules/diet/internal.ts': 'export const secret = 1;\n',
                'src/modules/posts/private_repo.ts': 'import { db } from "@app/shared/db";\nexport const save = db;\n',
                'src/modules/posts/index.ts': 'export { save } from "./private_repo";\n',
                'src/modules/posts/post.kernel.ts': (
                    '// import { Injectable } from "@nestjs/common";\n'
                    '/* import Prisma from "@prisma/client"; */\n'
                    'export function transition(state: string) { return state; }\n'
                ),
                'src/modules/posts/py_kernel.py': 'def decide(state: str) -> str:\n    return state\n',
                'src/modules/im/connect.sprout.ts': 'export const canConnect = (s: string) => s === "idle";\n',
                'src/modules/im/service.ts': (
                    'import { save } from "@app/modules/posts";\n'
                    'import { canConnect } from "./connect.sprout";\n'
                    'export const run = () => canConnect("idle") && save();\n'
                ),
                'src/legacy/entangled_hub.ts': 'export function handle(x: number) {\n  if (x > 0) { return 1; }\n  return 0;\n}\n',
            }
            for rel, content in files.items():
                p = ws / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(content, encoding='utf-8')

            res = check_static_boundaries(
                base_ts_manifest(),
                ws,
                baseline_branch_counts={'src/legacy/entangled_hub.ts': 1},
            )
            self.assertTrue(res['passed'], res['violations'])

    def test_catches_reverse_infra_private_tsconfig_import_heavy_kernel_and_l1_inline_branch(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            (ws / 'tsconfig.json').write_text(
                json.dumps({'compilerOptions': {'baseUrl': '.', 'paths': {'@app/*': ['src/*']}}}),
                encoding='utf-8',
            )
            files = {
                # 1) sharedInfra 反向引用业务模块
                'src/shared/db.ts': 'import { save } from "@app/modules/posts";\nexport const db = save;\n',
                'src/modules/diet/internal.ts': 'export const secret = 1;\n',
                'src/modules/posts/private_repo.ts': 'export const internalSave = () => true;\n',
                'src/modules/posts/index.ts': 'export { internalSave as save } from "./private_repo";\n',
                # 2) TS 纯核引入 @nestjs/* 与 @prisma/client
                'src/modules/posts/post.kernel.ts': (
                    'import { Injectable } from "@nestjs/common";\n'
                    'import { PrismaClient } from "@prisma/client";\n'
                    'export const k = [Injectable, PrismaClient];\n'
                ),
                # 3) Python 纯核引入 subprocess 与动态 __import__
                'src/modules/posts/py_kernel.py': 'import subprocess\nx = __import__("os")\n',
                'src/modules/im/connect.sprout.ts': 'export const ok = () => true;\n',
                # 4) im 绕过 posts 公开入口 index.ts 直引 private_repo.ts（经 tsconfig @app/* 别名）且直引 L0 diet 私有文件
                'src/modules/im/service.ts': (
                    'import { internalSave } from "@app/modules/posts/private_repo";\n'
                    'import { secret } from "@app/modules/diet/internal";\n'
                    'export const bad = () => [internalSave(), secret];\n'
                ),
                # 5) L1 纠缠单元内联新增 else if 分支（基线分支数=1，现变为 2）
                'src/legacy/entangled_hub.ts': (
                    'export function handle(x: number) {\n'
                    '  if (x > 0) { return 1; }\n'
                    '  else if (x < -10) { return -1; }\n'
                    '  return 0;\n'
                    '}\n'
                ),
            }
            for rel, content in files.items():
                p = ws / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(content, encoding='utf-8')

            res = check_static_boundaries(
                base_ts_manifest(),
                ws,
                baseline_branch_counts={'src/legacy/entangled_hub.ts': 1},
            )
            self.assertFalse(res['passed'])
            kinds = {v['kind'] for v in res['violations']}
            self.assertEqual(
                {
                    'shared-infra-reverse-import',
                    'pure-kernel-forbidden-import',
                    'pure-kernel-dynamic-import',
                    'cross-module-private-import',
                    'l1-entangled-inline-branch',
                },
                kinds,
            )

    def test_compiled_language_declarative_imports_parsed(self):
        go_parsed = analyze_source_file(
            'pkg/order/kernel.go',
            '// import "database/sql"\npackage order\nimport (\n  "fmt"\n  sql "database/sql"\n)\n',
        )
        self.assertEqual(['fmt', 'database/sql'], [i['specifier'] for i in go_parsed['imports']])

        java_parsed = analyze_source_file(
            'src/OrderKernel.java',
            '/* import java.sql.Connection; */\nimport java.util.List;\nimport javax.persistence.EntityManager;\n',
        )
        self.assertEqual(['java.util.List', 'javax.persistence.EntityManager'], [i['specifier'] for i in java_parsed['imports']])


if __name__ == '__main__':
    unittest.main()
