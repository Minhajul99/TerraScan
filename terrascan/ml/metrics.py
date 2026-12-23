"""Segmentation metrics (spec §9.1). Pure functions.

Ignore (label 0) pixels are left out of every metric. A labelled pixel that got no prediction
(prediction 0, for example no image data) still counts: it is a miss for its true class, but
not a false alarm for any class.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

IGNORE = 0


@dataclass
class Confusion:
    """Confusion matrix over classes 1..n. Row = label, column = prediction.

    Column 0 counts labelled pixels without a prediction. Row 0 is never filled.
    """

    n_classes: int
    matrix: NDArray[np.int64] = field(init=False)

    def __post_init__(self) -> None:
        self.matrix = np.zeros((self.n_classes + 1, self.n_classes + 1), np.int64)

    def add(self, label: NDArray[np.integer], prediction: NDArray[np.integer]) -> None:
        if label.shape != prediction.shape:
            raise ValueError(f"label {label.shape} and prediction {prediction.shape} differ")
        top = self.n_classes
        if label.max(initial=0) > top or prediction.max(initial=0) > top:
            raise ValueError(f"classes above {top}")
        used = label != IGNORE
        pairs = label[used].astype(np.int64) * (top + 1) + prediction[used].astype(np.int64)
        self.matrix += np.bincount(pairs, minlength=(top + 1) ** 2).reshape(top + 1, top + 1)

    def merge(self, other: "Confusion") -> None:
        self.matrix += other.matrix

    def classes(self) -> range:
        return range(1, self.n_classes + 1)

    def true_positive(self, c: int) -> int:
        return int(self.matrix[c, c])

    def false_positive(self, c: int) -> int:
        return int(self.matrix[1:, c].sum()) - self.true_positive(c)

    def false_negative(self, c: int) -> int:
        return int(self.matrix[c, :].sum()) - self.true_positive(c)

    def iou(self, c: int) -> float | None:
        """None when the class is neither in the labels nor in the predictions."""
        union = self.true_positive(c) + self.false_positive(c) + self.false_negative(c)
        return None if union == 0 else self.true_positive(c) / union

    def f1(self, c: int) -> float | None:
        both = 2 * self.true_positive(c) + self.false_positive(c) + self.false_negative(c)
        return None if both == 0 else 2 * self.true_positive(c) / both

    def mean_iou(self, classes: Sequence[int] | None = None) -> float:
        """Mean IoU over the classes that occur. NaN when none does."""
        values = [v for c in classes or self.classes() if (v := self.iou(c)) is not None]
        return float(np.mean(values)) if values else float("nan")

    def accuracy(self) -> float:
        labelled = int(self.matrix[1:].sum())
        correct = sum(self.true_positive(c) for c in self.classes())
        return correct / labelled if labelled else float("nan")

    def summary(self, names: Sequence[str]) -> dict[str, float]:
        """Flat metrics for logging. names[c] is the name of class c (names[0] unused)."""
        result = {"mIoU": self.mean_iou(), "accuracy": self.accuracy()}
        for c in self.classes():
            iou, f1 = self.iou(c), self.f1(c)
            result[f"IoU_{names[c]}"] = float("nan") if iou is None else iou
            result[f"F1_{names[c]}"] = float("nan") if f1 is None else f1
        result["no_prediction_share"] = (
            float(self.matrix[1:, 0].sum() / self.matrix[1:].sum())
            if self.matrix[1:].sum()
            else 0.0
        )
        return result
