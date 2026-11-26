"""Pytest 引导：保证无论用 ``pytest`` 还是 ``python -m pytest``、
无论从哪个目录发起，都能导入 backend 下的 ``app`` 包。
"""
from __future__ import annotations

import os
import sys

_BACKEND_ROOT = os.path.dirname(os.path.abspath(__file__))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)
