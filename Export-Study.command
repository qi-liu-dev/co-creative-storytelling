#!/bin/zsh
set -eu
cd -- "${0:A:h}"
if [[ ! -x .venv/bin/python ]]; then
    print "请先按照 README.md 安装项目的 Python 环境。"
    exit 1
fi
exec .venv/bin/python scripts/export_study.py "$@"
