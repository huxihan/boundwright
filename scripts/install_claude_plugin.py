#!/usr/bin/env python3
"""Export Boundwright into a local marketplace and install it with Claude Code."""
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
    marketplace = (data_home / 'boundwright/claude-marketplace').resolve()
    plugin = marketplace / 'plugins/boundwright'

    subprocess.run(['claude', 'plugin', 'install', '--help'], stdout=subprocess.DEVNULL, check=True)
    subprocess.run(
        [sys.executable, '-m', 'boundwright', 'install', '--plugin-dir', str(plugin),
         '--bind-local-checkout', '--json'],
        cwd=checkout,
        check=True,
    )
    manifest = json.loads((plugin / 'plugin.json').read_text(encoding='utf-8'))
    author = {'name': manifest['author']}
    write_json(plugin / '.claude-plugin/plugin.json', {
        'name': manifest['name'],
        'version': manifest['version'],
        'description': manifest['description'],
        'author': author,
    })
    write_json(plugin / '.mcp.json', {
        'mcpServers': {
            'boundwright': {
                'type': 'stdio',
                'command': sys.executable,
                'args': ['${CLAUDE_PLUGIN_ROOT}/scripts/plugin_runner.py', 'mcp-serve'],
            },
        },
    })
    write_json(marketplace / '.claude-plugin/marketplace.json', {
        'name': 'boundwright-local',
        'description': manifest['description'],
        'owner': author,
        'plugins': [{'name': 'boundwright', 'source': './plugins/boundwright'}],
    })
    subprocess.run(['claude', 'plugin', 'marketplace', 'add', str(marketplace)], check=True)
    subprocess.run(['claude', 'plugin', 'install', 'boundwright@boundwright-local'], check=True)


if __name__ == '__main__':
    main()
