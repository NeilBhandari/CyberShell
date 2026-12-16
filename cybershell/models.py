from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

ROOT = Path(__file__).resolve().parent.parent
LUNA = "gpt-6-luna"
SAMPLE = ROOT / "benchmarks" / "orbit-api"
ROLES = (
    "Orchestrator",
    "QA",
    "Security",
    "Dependency",
    "Performance",
    "Verification",
    "Remediation",
)
SPECIALISTS = ROLES[1:5]
SKILLS = ROOT / "skills"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def explicit(value):
    if value is not True:
        raise ValueError("Explicit approval is required.")
    return value


Approval = Annotated[Literal[True], BeforeValidator(explicit)]


Cloud = Literal["anthropic", "openrouter", "xai"]
Provider = Literal[
    "chatgpt", "ollama", "lmstudio", "anthropic", "claude_cli", "openrouter", "xai"
]
MODEL_ID = r"^[a-zA-Z0-9][a-zA-Z0-9._:/@+-]{0,159}$"


EFFORT_ID = r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,39}$"


class Profile(Strict):
    model: str = Field(default="", pattern=r"^$|" + MODEL_ID)
    effort: str = Field(default="", pattern=r"^$|" + EFFORT_ID)
    guidance: str = Field(default="", max_length=1200)
    enabled: bool = True


class Connection(Strict):
    provider: Provider = "chatgpt"
    model: str = Field(default=LUNA, pattern=MODEL_ID)
    effort: str = Field(default="low", pattern=EFFORT_ID)


Threshold = Literal["Low", "Medium", "High", "Critical"]


class Settings(Connection):
    blockAt: Threshold = "High"
    secondary: Connection | None = None
    calls: int = Field(default=7, ge=1, le=24)
    parallel: int = Field(default=2, ge=1, le=4)
    retries: int = Field(default=0, ge=0, le=2)
    timeout: int = Field(default=120, ge=15, le=600)
    profiles: dict[str, Profile] = Field(
        default_factory=lambda: {r: Profile() for r in ROLES}
    )

    @model_validator(mode="after")
    def validate_roles(self):
        if set(self.profiles) != set(ROLES) or any(
            not self.profiles[r].enabled for r in ("Orchestrator", "Verification")
        ):
            raise ValueError("Keep the coordinator and independent reviewer enabled.")
        return self

    def selection(self, role):
        p = self.profiles[role]
        return p.model or self.model, p.effort or self.effort


class Audit(Strict):
    project: str
    settingsVersion: str | None = Field(default=None, exclude=True)
    sourceScope: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")
    sourceHead: str | None = Field(default=None, exclude=True)
    sourceRevision: str | None = Field(default=None, exclude=True)
    mode: Literal["Quick", "Standard", "Deep", "Solo"] = "Standard"
    incremental: bool = False
    calls: int | None = Field(default=None, ge=1, le=24)
    tests: bool = False
    generatedTests: bool = False
    savedTests: list[str] = Field(default_factory=list, max_length=12)
    javaCheck: bool = False
    webCheck: Literal["off", "types", "tests", "both"] = "off"
    consent: bool = False
    benchmark: bool = False


class Plan(Strict):
    strategy: str
    agents: list[Literal["QA", "Security", "Dependency", "Performance"]]


class Issue(Strict):
    title: str
    path: str
    line: int
    evidence: str
    impact: str
    fix: str
    explanation: str = Field(
        description="In one short plain-English sentence, explain what went wrong and why. Maximum 80 characters."
    )
    severity: Literal["High", "Medium", "Low", "Critical"]


class Review(Strict):
    findings: list[Issue]
    pytest_code: str


class Verdict(Strict):
    id: str
    decision: Literal["supported", "reject", "revisit"]
    reason: str


class Verification(Strict):
    decisions: list[Verdict]


class SelfReview(Strict):
    resolved: bool
    summary: str
    findings: list[Issue]


class Change(Strict):
    id: str
    original: str
    replacement: str
    rationale: str


class Proposal(Strict):
    changes: list[Change]


SCHEMAS = {"Orchestrator": Plan, "Verification": Verification, "Remediation": Proposal}
