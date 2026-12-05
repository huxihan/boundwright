#!/usr/bin/env python3
"""Export Boundwright into a local marketplace and install it with Codex."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def main() -> None:
    checkout = Path(__file__).resolve().parents[1]
    data_home = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share')
    marketplace = (data_home / 'boundwright/codex-marketplace').resolve()
    plugin = marketplace / 'plugins/boundwright'

    subprocess.run(['codex', 'plugin', 'add', '--help'], stdout=subprocess.DEVNULL, check=True)
    subprocess.run(
        [sys.executable, '-m', 'boundwright', 'install', '--plugin-dir', str(plugin),
         '--bind-local-checkout', '--json'],
        cwd=checkout,
        check=True,
    )
    write_json(plugin / '.codex-plugin/plugin.json', {
        'name': 'boundwright',
        'description': 'Boundwright interactive blueprints and workpacks',
        'skills': './skills/',
        'mcpServers': './.mcp.json',
    })
    write_json(plugin / '.mcp.json', {
        'mcpServers': {
            'boundwright': {
                'command': sys.executable,
                'args': ['-m', 'boundwright', 'mcp-serve'],
                'env': {'PYTHONPATH': str(checkout), 'PYTHONUNBUFFERED': '1'},
            },
        },
    })
    write_json(marketplace / '.agents/plugins/marketplace.json', {
        'name': 'boundwright-local',
        'interface': {'displayName': 'Boundwright'},
        'plugins': [{
            'name': 'boundwright',
            'source': {'source': 'local', 'path': './plugins/boundwright'},
            'policy': {'installation': 'AVAILABLE', 'authentication': 'ON_INSTALL'},
        }],
    })
    subprocess.run(['codex', 'plugin', 'marketplace', 'add', str(marketplace), '--json'], check=True)
    subprocess.run(['codex', 'plugin', 'add', 'boundwright@boundwright-local', '--json'], check=True)


if __name__ == '__main__':
    main()
