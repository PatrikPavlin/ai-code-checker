from reviewer.claude_review import Usage
from reviewer.diff_parser import FileDiff
from reviewer.formatting import estimate_cost, format_comment_body, format_review_body, place_comments
from reviewer.schemas import REVIEW_SCHEMA, Review, ReviewComment


def make_comment(severity="warning", line=2, file="a.py", category="bug"):
    return ReviewComment(
        file=file,
        line=line,
        severity=severity,
        category=category,
        title="Something is off",
        explanation="Because reasons.",
        fix="Do it differently.",
    )


FILES = [FileDiff("a.py", "@@ -1,2 +1,3 @@\n x\n+y\n z")]


def test_schema_and_model_have_the_same_fields():
    item = REVIEW_SCHEMA["properties"]["comments"]["items"]
    assert set(item["properties"]) == set(ReviewComment.model_fields)
    assert set(REVIEW_SCHEMA["properties"]) == set(Review.model_fields)


def test_severity_is_case_insensitive():
    assert make_comment(severity="Critical").severity == "critical"


def test_place_comments_sorts_limits_and_splits():
    comments = [
        make_comment("suggestion", line=1),
        make_comment("critical", line=2),
        make_comment("warning", line=99),  # not in the diff
        make_comment("warning", line=3, file="missing.py"),  # wrong path
    ]
    inline, leftovers = place_comments(comments, FILES, max_comments=3)
    assert [c.severity for c in inline] == ["critical"]
    assert [c.line for c in leftovers] == [99, 3]  # the suggestion fell off the limit


def test_comment_body():
    body = format_comment_body(make_comment("critical", category="security"))
    assert body.startswith("🔴 **Critical security issue:** Something is off")
    assert "**How to fix:** Do it differently." in body


def test_review_body_with_findings():
    review = Review(summary="Adds y.", comments=[])
    body = format_review_body(
        review, [make_comment("critical")], [make_comment("warning", line=99)],
        ["big.py"], "claude-sonnet-5-5", Usage(1000, 200),
    )
    assert "1 critical problem · 1 warning · 0 suggestions" in body
    assert "### Other findings" in body
    assert "`big.py`" in body
    assert "about $0.004" in body


def test_review_body_without_findings():
    body = format_review_body(Review(summary="Fine.", comments=[]), [], [], [], "my-model", Usage())
    assert "**No problems found**" in body
    assert "about $" not in body  # unknown model: no price shown


def test_estimate_cost():
    assert estimate_cost("claude-sonnet-5-5", Usage(1_000_000, 0)) == 2.0
    assert estimate_cost("claude-haiku-5-5", Usage(0, 1_000_000)) == 0.5
    assert estimate_cost("unknown", Usage(1, 1)) is None
