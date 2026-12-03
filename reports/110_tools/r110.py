"""reports/110 tools: where the inputs and the intermediate files live.
  PMBOT_DATA = the server's data folder (journal-maker-live, journal-maker-v2, ...), default ./data
  R110_WORK  = a scratch folder for downloads and pickles (tape/, agg/, bn1s.npz, live.pkl, ...), default ./work110"""
import os

DATA = os.environ.get("PMBOT_DATA", "data")
W = os.environ.get("R110_WORK", "work110")
os.makedirs(W, exist_ok=True)
