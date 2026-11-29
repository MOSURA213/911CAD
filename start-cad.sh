#!/bin/sh
# Starts the CapitalCAD server (Linux/macOS).
cd "$(dirname "$0")" && exec python3 manage.py serve
