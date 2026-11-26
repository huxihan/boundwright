"""支持 `python3 -m boundwright` 直接调用统一 CLI。"""
from .cli import main

if __name__ == '__main__':
    raise SystemExit(main())
