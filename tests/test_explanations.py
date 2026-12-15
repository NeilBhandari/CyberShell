from cybershell.api import public
from cybershell.explanations import LOCAL, explanation
from cybershell.models import Issue


def test_short_agent_explanation_and_legacy_records():
    finding = Issue(
        title="Sign error",
        path="main.py",
        line=1,
        severity="Low",
        evidence="The function subtracts two amounts.",
        impact="The total is too low.",
        fix="Add the amounts.",
        explanation="The code subtracts a cost\nthat should be added. Extra detail.",
    ).model_dump()
    finding["origin"] = "Codex"
    assert explanation(finding) == "The code subtracts a cost that should be added."
    del finding["explanation"]
    assert (
        public({"findings": [finding]})["findings"][0]["explanation"]
        == "The total is too low."
    )
    assert "explanation" not in finding
    assert "advisory" in explanation({**finding, "origin": "Trivy import"})
    assert all(len(text) <= 80 for text in LOCAL.values())
    assert explanation({**finding, "explanation": "x" * 200}) == "The total is too low."
