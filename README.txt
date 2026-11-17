MIDI Arrangement SPA – v5 + v6 (CUDA-aware) bundle
==================================================

Layout (after unzip inside WSL or your Windows filesystem):

  ./launch-midi-v5-v6.sh
  ./midi_arrangement_spa_v5/
      environment.yml
      backend/main.py
  ./midi_arrangement_spa_v6/
      environment.yml
      backend/main.py

Quick start (from Windows PowerShell):

  wsl /path/to/launch-midi-v5-v6.sh --show-tmux

Then open these in your Windows browser:

  v5: http://localhost:8000/docs
  v6: http://localhost:8383/docs

The v6 backend exposes /gpu to report torch + CUDA status.
