"""What the API and the explain service send each other. No torch here."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

# Only what terrascan/pipeline/storage.py makes. The service checks it again, so a mistake in
# the API cannot open another file.
CompositePath = Annotated[
    str,
    Field(
        pattern=r"^composites/326\d{2}-\d{4}-\d{4}/s2/\d{4}-\d{2}-\d{2}_\d{4}-\d{2}-\d{2}"
        r"/[0-9A-Za-z.]+/composite\.tif$"
    ),
]


class ExplainTask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    before: CompositePath
    after: CompositePath
    class_id: Annotated[int, Field(ge=1, le=4)]
    model_version: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9.-]{0,63}$")]
    weights_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
