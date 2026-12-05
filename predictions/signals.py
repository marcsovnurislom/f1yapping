def score_after_sync(sender, year: int, rounds: list[int], **kwargs) -> None:
    """New or corrected results: score (again) the predictions of those rounds."""
    from .services import score_rounds

    score_rounds(year, rounds)
