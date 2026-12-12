#!/bin/bash
# Startet den Stundenplan-Solver als lokalen Dienst (nur auf diesem Mac erreichbar).
cd "$(dirname "$0")"
python3 -c "import ortools" 2>/dev/null || { echo "OR-Tools wird einmalig installiert ..."; python3 -m pip install --user -r requirements.txt; }
python3 stundenplan_solver.py --server
