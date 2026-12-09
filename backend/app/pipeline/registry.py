"""The fixed list of steps for each tier, in order."""

from app.pipeline.context import Step
from app.pipeline.steps.deliver import DeliverStep
from app.pipeline.steps.parse import ParseStep
from app.pipeline.steps.research import ResearchStep
from app.pipeline.steps.synthesize import SynthesizeStep
from app.pipeline.steps.triage import TriageStep
from app.pipeline.steps.verify import VerifyStep
from app.services.runs import steps_for


def _built() -> dict[str, Step]:
    return {
        "parse": ParseStep(),
        "triage": TriageStep(),
        "research": ResearchStep(),
        "synthesize": SynthesizeStep(),
        "verify": VerifyStep(),
        "deliver": DeliverStep(),
    }


def steps_for_tier(tier: str) -> list[Step]:
    built = _built()
    return [built[name] for name in steps_for(tier)]
