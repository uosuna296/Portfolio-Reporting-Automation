#!/bin/zsh
# Double-click to run. Uses this project's own Python environment (.venv), no activation needed.
cd "${0:A:h}" || exit 1
if [ ! -x .venv/bin/python ]; then
  echo "First run: setting up the Python environment (one time, about a minute)..."
  /usr/bin/python3 -m venv .venv && .venv/bin/python -m pip install -q --upgrade pip && .venv/bin/python -m pip install -q -r app/requirements.txt || { echo "Setup failed."; read -k1 "?Press any key to close."; exit 1; }
fi
echo "== Regenerate sample holdings, transactions and performance through the latest business day =="
echo "This replaces the sample data files the generator made before (your other files are left alone)."
read -q "?Continue? (y/n) " || { echo; echo "Cancelled."; read -k1 "?Press any key to close."; exit 0; }
echo
.venv/bin/python app/generate_data.py --overwrite || { echo; echo "Something went wrong (see above)."; read -k1 "?Press any key to close."; exit 1; }
echo; read -k1 "?Done. Press any key to close."
