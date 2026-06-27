#!/bin/bash
cd "$(dirname "$0")"
echo "================================================="
echo "  AJMERA x-CHANGE   EOD MARKET REPORT GENERATOR"
echo "================================================="
echo
echo "Reading data from ajmera_eod_data.xlsx ..."
echo
python3 generate_report.py
echo
echo "Done. Look for ajmera_eod_report_*.pdf in this folder."
