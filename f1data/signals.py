"""Signals other apps listen to. `season_synced` goes out after every sync that touched rounds."""

from django.dispatch import Signal

season_synced = Signal()  # kwargs: year (int), rounds (list[int])
