"""不可变蓝图包原子保存；用户手写变化作为冲突保留，不覆盖旧版本。"""
import json
import sys
from pathlib import Path
from expression_check import verify

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'understanding-model/scripts'))
from understanding_model_api import commit, load_files  # noqa: E402


def save(root, directory, files, expected_revision=0, before_publish=None):
    verify(files, check_regeneration=True)
    manifest = json.loads(files['manifest.json'])
    identity = manifest['model']['modelId'] + ':' + manifest['configId']
    return commit(root, directory, 'document-expression', identity, expected_revision,
                  lambda version, previous: files, verify, before_publish)


def load(root, directory):
    files, manifest = load_files(root, directory, 'document-expression')
    verify(files, check_regeneration=False)
    return files, manifest
