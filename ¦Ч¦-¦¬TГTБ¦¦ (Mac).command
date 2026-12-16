#!/bin/bash
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  echo "Первый запуск: ставлю всё нужное, это пара минут..."
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
fi
nohup .venv/bin/python run.py >/dev/null 2>&1 &
