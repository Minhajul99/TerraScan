"""Dataset report and gate G2 (T-2.7)."""

from terrascan.labels import report, splits


def fires(n: int, prefix: str) -> set[str]:
    return {f"{prefix}_{i}" for i in range(n)}


def test_gate() -> None:
    enough = {splits.TRAIN: fires(150, "t"), splits.TEST: fires(5, "n"), splits.VALIDATION: set()}
    assert report.gate(enough)["passes"]
    assert not report.gate(enough | {splits.TRAIN: fires(149, "t")})["passes"]
    assert not report.gate(enough | {splits.TEST: fires(4, "n")})["passes"]


def fact(
    fire: str, split: str, optical: tuple[int, ...], has_radar: bool = True
) -> report.TileFacts:
    return report.TileFacts(fire, split, "Boreal Shield", optical, (0, 1, 1), has_radar, False, 0.0)


def test_render_counts_pixels_and_fires() -> None:
    facts = [
        fact("a", splits.TRAIN, (10, 30, 30, 20, 20)),
        fact("a", splits.TRAIN, (0, 50, 0, 0, 50), has_radar=False),
        fact("b", splits.TEST, (5, 1, 1, 1, 1)),
    ]
    text = report.render(facts, {"label_version": "1", "dropped_tiles": {"near_nl_fire": 3}})
    assert "| train | 1 | 2 | 50.0% | 0.0% |" in text
    assert "| train | 10 | 80 | 30 | 20 | 70 | 40.0% | 15.0% | 10.0% | 35.0% |" in text
    assert "Dropped: near_nl_fire 3" in text
    assert "**Fails**" in text
    assert "| Boreal Shield | 1 | 0 | 1 |" in text
