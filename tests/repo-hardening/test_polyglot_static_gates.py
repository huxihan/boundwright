"""测试多语言工程配置感知静态导入边界解析器（Go / Rust / Java / Kotlin / C#，100% Python 标准库）。"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'assets/repo-hardening/scripts'))
from hardening_gates import (  # noqa: E402
    _expand_rust_use_tree,
    _parse_cargo_toml_fallback,
    build_polyglot_workspace_index,
    check_static_boundaries,
)


def _write_files(ws: Path, files: dict[str, str]) -> None:
    for rel, content in files.items():
        p = ws / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding='utf-8')


class PolyglotStaticBoundaryGatesTests(unittest.TestCase):
    def test_go_mod_and_go_work_workspace_import_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            _write_files(ws, {
                'go.work': 'go 1.22\n\nuse (\n\t./services/orders\n\t./services/billing\n\t./pkg/shared\n)\n',
                'services/orders/go.mod': 'module github.com/acme/platform/orders\n\ngo 1.22\n',
                'services/billing/go.mod': 'module github.com/acme/platform/billing\n\ngo 1.22\n',
                'pkg/shared/go.mod': 'module github.com/acme/platform/shared\n\ngo 1.22\n',
                'pkg/shared/db/conn.go': 'package db\n\nfunc Ping() bool { return true }\n',
                'services/billing/api/facade.go': 'package api\n\nfunc Charge() bool { return true }\n',
                'services/billing/internal/ledger/store.go': 'package ledger\n\nfunc RawWrite() {}\n',
                'services/orders/kernel/state_kernel.go': 'package kernel\n\nfunc Decide(paid bool) bool { return paid }\n',
                'services/orders/app/service.go': (
                    'package app\n\n'
                    'import (\n'
                    '\t"fmt"\n'
                    '\t"github.com/gin-gonic/gin"\n'
                    '\t"github.com/acme/platform/billing/api"\n'
                    '\t"github.com/acme/platform/shared/db"\n'
                    ')\n'
                ),
            })
            manifest = {
                'hostStack': {'languages': ['go']},
                'protectedZones': [
                    {'kind': 'shared-infra', 'moduleId': 'shared', 'mode': 'call-only', 'paths': ['pkg/shared/db/conn.go']},
                ],
                'modules': [
                    {
                        'moduleId': 'orders',
                        'mode': 'active-hardening',
                        'governanceLevel': 'L2',
                        'ownedPaths': ['services/orders/app/service.go'],
                        'publicEntryPaths': ['services/orders/app/service.go'],
                        'pureKernelPaths': ['services/orders/kernel/state_kernel.go'],
                        'pureKernelGlobs': ['services/orders/kernel/**'],
                        'entangledPaths': [],
                        'forbiddenImports': ['database/sql', 'gorm.io/*', 'net/http'],
                    },
                    {
                        'moduleId': 'billing',
                        'mode': 'active-hardening',
                        'governanceLevel': 'L2',
                        'ownedPaths': ['services/billing/api/facade.go', 'services/billing/internal/ledger/store.go'],
                        'publicEntryPaths': ['services/billing/api/facade.go'],
                        'pureKernelPaths': [],
                        'pureKernelGlobs': [],
                        'entangledPaths': [],
                        'forbiddenImports': [],
                    },
                ],
            }
            clean_res = check_static_boundaries(manifest, ws)
            self.assertTrue(clean_res['passed'], clean_res['violations'])

            # 注入三类违规：跨模块直引 internal/ledger、纯核引入 database/sql、sharedInfra 反向引用 orders
            _write_files(ws, {
                'services/orders/app/service.go': (
                    'package app\n\n'
                    'import "github.com/acme/platform/billing/internal/ledger"\n'
                ),
                'services/orders/kernel/state_kernel.go': (
                    'package kernel\n\n'
                    'import "database/sql"\n'
                ),
                'pkg/shared/db/conn.go': (
                    'package db\n\n'
                    'import "github.com/acme/platform/orders/app"\n'
                ),
            })
            bad_res = check_static_boundaries(manifest, ws)
            self.assertFalse(bad_res['passed'])
            kinds = {v['kind'] for v in bad_res['violations']}
            self.assertEqual(
                {'cross-module-private-import', 'pure-kernel-forbidden-import', 'shared-infra-reverse-import'},
                kinds,
            )

    def test_rust_cargo_workspace_grouped_use_and_py310_fallback_parser(self):
        sample_toml = (
            '# Workspace root comment\n'
            '[workspace]\n'
            'members = [\n'
            '  "crates/orders", # inline comment\n'
            '  "crates/*",\n'
            ']\n'
            '[package]\n'
            'name = "orders-core"\n'
        )
        fb = _parse_cargo_toml_fallback(sample_toml)
        self.assertEqual('orders-core', fb['package']['name'])
        self.assertEqual(['crates/orders', 'crates/*'], fb['workspace']['members'])

        expanded = _expand_rust_use_tree('billing_core::{PublicInvoice as Inv, internal::{repo::SecretRepo, self}}')
        self.assertEqual(
            ['billing_core::PublicInvoice', 'billing_core::internal::repo::SecretRepo', 'billing_core::internal'],
            expanded,
        )

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            _write_files(ws, {
                'Cargo.toml': '[workspace]\nmembers = ["crates/*"]\n',
                'crates/orders/Cargo.toml': '[package]\nname = "orders-domain"\nversion = "0.1.0"\n',
                'crates/billing/Cargo.toml': '[package]\nname = "billing-core"\nversion = "0.1.0"\n',
                'crates/orders/src/lib.rs': 'pub mod kernel;\nuse billing_core::PublicDto;\n',
                'crates/orders/src/kernel.rs': 'pub fn can_ship(paid: bool) -> bool { paid }\n',
                'crates/billing/src/lib.rs': 'pub mod private_repo;\npub struct PublicDto;\n',
                'crates/billing/src/private_repo.rs': 'pub struct SecretRepo;\n',
            })
            manifest = {
                'hostStack': {'languages': ['rust']},
                'protectedZones': [],
                'modules': [
                    {
                        'moduleId': 'orders',
                        'mode': 'active-hardening',
                        'governanceLevel': 'L2',
                        'ownedPaths': ['crates/orders/src/lib.rs'],
                        'publicEntryPaths': ['crates/orders/src/lib.rs'],
                        'pureKernelPaths': ['crates/orders/src/kernel.rs'],
                        'pureKernelGlobs': ['crates/orders/src/*kernel*'],
                        'entangledPaths': [],
                        'forbiddenImports': ['sqlx', 'tokio::net'],
                    },
                    {
                        'moduleId': 'billing',
                        'mode': 'active-hardening',
                        'governanceLevel': 'L2',
                        'ownedPaths': ['crates/billing/src/lib.rs', 'crates/billing/src/private_repo.rs'],
                        'publicEntryPaths': ['crates/billing/src/lib.rs'],
                        'pureKernelPaths': [],
                        'pureKernelGlobs': [],
                        'entangledPaths': [],
                        'forbiddenImports': [],
                    },
                ],
            }
            self.assertTrue(check_static_boundaries(manifest, ws)['passed'])

            # 分组嵌套 use 同时引入公开 DTO 与私有子模块 private_repo，以及纯核引入 sqlx::{PgPool}
            _write_files(ws, {
                'crates/orders/src/lib.rs': 'use billing_core::{PublicDto, private_repo::SecretRepo};\n',
                'crates/orders/src/kernel.rs': 'use sqlx::{PgPool, Row};\npub fn bad() {}\n',
            })
            bad_res = check_static_boundaries(manifest, ws)
            self.assertFalse(bad_res['passed'])
            kinds = {v['kind'] for v in bad_res['violations']}
            self.assertEqual({'cross-module-private-import', 'pure-kernel-forbidden-import'}, kinds)

    def test_java_kotlin_and_csharp_package_namespace_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            _write_files(ws, {
                # Java + Kotlin multi-module layout
                'modules/billing/src/main/java/com/acme/billing/api/BillingFacade.java': (
                    'package com.acme.billing.api;\npublic class BillingFacade {}\n'
                ),
                'modules/billing/src/main/java/com/acme/billing/internal/InvoiceEntity.java': (
                    'package com.acme.billing.internal;\npublic class InvoiceEntity {}\n'
                ),
                'modules/orders/src/main/kotlin/com/acme/orders/OrderService.kt': (
                    'package com.acme.orders\n'
                    'import com.acme.billing.api.BillingFacade\n'
                    'class OrderService\n'
                ),
                'modules/orders/src/main/kotlin/com/acme/orders/OrderKernel.kt': (
                    'package com.acme.orders\n'
                    'object OrderKernel { fun decide(ok: Boolean): Boolean = ok }\n'
                ),
                # C# file-scoped + block-scoped namespace layout
                'dotnet/Billing/Public/BillingClient.cs': (
                    'namespace Acme.Billing;\npublic class BillingClient {}\n'
                ),
                'dotnet/Billing/Internal/LedgerRepository.cs': (
                    'namespace Acme.Billing.Internal {\n  public class LedgerRepository {}\n}\n'
                ),
                'dotnet/Orders/OrderAppService.cs': (
                    'using System;\nusing Acme.Billing;\nnamespace Acme.Orders;\npublic class OrderAppService {}\n'
                ),
                'dotnet/Orders/OrderStateKernel.cs': (
                    'namespace Acme.Orders;\npublic static class OrderStateKernel {}\n'
                ),
            })
            idx = build_polyglot_workspace_index(ws)
            self.assertIn('com.acme.billing.api.BillingFacade', idx['jvmTypes'])
            self.assertIn('Acme.Billing.Internal', idx['csharpNamespaces'])

            manifest = {
                'hostStack': {'languages': ['java', 'kotlin', 'csharp']},
                'protectedZones': [],
                'modules': [
                    {
                        'moduleId': 'orders',
                        'mode': 'active-hardening',
                        'governanceLevel': 'L2',
                        'ownedPaths': [
                            'modules/orders/src/main/kotlin/com/acme/orders/OrderService.kt',
                            'dotnet/Orders/OrderAppService.cs',
                        ],
                        'publicEntryPaths': [
                            'modules/orders/src/main/kotlin/com/acme/orders/OrderService.kt',
                            'dotnet/Orders/OrderAppService.cs',
                        ],
                        'pureKernelPaths': [
                            'modules/orders/src/main/kotlin/com/acme/orders/OrderKernel.kt',
                            'dotnet/Orders/OrderStateKernel.cs',
                        ],
                        'pureKernelGlobs': [],
                        'entangledPaths': [],
                        'forbiddenImports': ['javax.persistence.*', 'Microsoft.EntityFrameworkCore'],
                    },
                    {
                        'moduleId': 'billing',
                        'mode': 'active-hardening',
                        'governanceLevel': 'L2',
                        'ownedPaths': [
                            'modules/billing/src/main/java/com/acme/billing/api/BillingFacade.java',
                            'modules/billing/src/main/java/com/acme/billing/internal/InvoiceEntity.java',
                            'dotnet/Billing/Public/BillingClient.cs',
                            'dotnet/Billing/Internal/LedgerRepository.cs',
                        ],
                        'publicEntryPaths': [
                            'modules/billing/src/main/java/com/acme/billing/api/BillingFacade.java',
                            'dotnet/Billing/Public/BillingClient.cs',
                        ],
                        'pureKernelPaths': [],
                        'pureKernelGlobs': [],
                        'entangledPaths': [],
                        'forbiddenImports': [],
                    },
                ],
            }
            self.assertTrue(check_static_boundaries(manifest, ws)['passed'])

            # 注入 Kotlin 跨模块私有类/通配符导入、C# 私有命名空间导入及纯核引入 JPA/EF Core
            _write_files(ws, {
                'modules/orders/src/main/kotlin/com/acme/orders/OrderService.kt': (
                    'package com.acme.orders\n'
                    'import com.acme.billing.internal.*\n'
                    'class OrderService\n'
                ),
                'modules/orders/src/main/kotlin/com/acme/orders/OrderKernel.kt': (
                    'package com.acme.orders\n'
                    'import javax.persistence.EntityManager\n'
                    'object OrderKernel\n'
                ),
                'dotnet/Orders/OrderAppService.cs': (
                    'using Acme.Billing.Internal;\nnamespace Acme.Orders;\npublic class OrderAppService {}\n'
                ),
                'dotnet/Orders/OrderStateKernel.cs': (
                    'using Microsoft.EntityFrameworkCore.Storage;\nnamespace Acme.Orders;\npublic static class OrderStateKernel {}\n'
                ),
            })
            bad_res = check_static_boundaries(manifest, ws)
            self.assertFalse(bad_res['passed'])
            priv_hits = [v for v in bad_res['violations'] if v['kind'] == 'cross-module-private-import']
            forb_hits = [v for v in bad_res['violations'] if v['kind'] == 'pure-kernel-forbidden-import']
            self.assertEqual(2, len(priv_hits))
            self.assertEqual(2, len(forb_hits))


if __name__ == '__main__':
    unittest.main()
