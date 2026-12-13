from pathlib import Path

from reviewer.diff_parser import annotate_patch, commentable_lines, parse_unified_diff, should_skip

SAMPLE = Path(__file__).parent.parent / "samples" / "sample.diff"

PATCH = """@@ -1,5 +1,5 @@
 import os

-DEBUG = os.getenv("DEBUG", "false") == "true"
+DEBUG = bool(os.getenv("DEBUG", "false"))
 TIMEOUT_SECONDS = 30
 MAX_RETRIES = 3"""


def test_commentable_lines_skip_removed_lines():
    # New file lines 1-5 are all visible; the removed line has no new number.
    assert commentable_lines(PATCH) == {1, 2, 3, 4, 5}


def test_commentable_lines_follow_the_hunk_header():
    patch = "@@ -10,2 +40,3 @@ def f():\n a = 1\n+b = 2\n c = 3"
    assert commentable_lines(patch) == {40, 41, 42}


def test_two_hunks_in_one_patch():
    patch = "@@ -1,1 +1,1 @@\n-x\n+y\n@@ -50,1 +50,2 @@\n z\n+w"
    assert commentable_lines(patch) == {1, 50, 51}


def test_no_newline_note_is_ignored():
    patch = "@@ -1 +1 @@\n-a\n+b\n\\ No newline at end of file"
    assert commentable_lines(patch) == {1}


def test_annotate_patch_puts_line_numbers_in_front():
    lines = annotate_patch(PATCH).splitlines()
    assert lines[0] == "@@ -1,5 +1,5 @@"
    assert lines[1] == "    1 |  import os"
    assert lines[3] == '      | -DEBUG = os.getenv("DEBUG", "false") == "true"'
    assert lines[4] == '    3 | +DEBUG = bool(os.getenv("DEBUG", "false"))'


def test_parse_sample_diff():
    files = parse_unified_diff(SAMPLE.read_text(encoding="utf-8"))
    assert [f.path for f in files] == ["app/config.py", "app/users.py"]
    assert files[0].status == "modified"
    assert files[1].status == "added"
    assert commentable_lines(files[1].patch) == set(range(1, 21))


def test_deleted_and_binary_files_are_left_out():
    diff = (
        "diff --git a/old.py b/old.py\n"
        "deleted file mode 100644\n"
        "--- a/old.py\n"
        "+++ /dev/null\n"
        "@@ -1 +0,0 @@\n"
        "-print('bye')\n"
        "diff --git a/logo.png b/logo.png\n"
        "Binary files a/logo.png and b/logo.png differ\n"
        "diff --git a/main.py b/main.py\n"
        "--- a/main.py\n"
        "+++ b/main.py\n"
        "@@ -1 +1 @@\n"
        "-print('a')\n"
        "+print('b')\n"
    )
    files = parse_unified_diff(diff)
    assert [f.path for f in files] == ["main.py"]


def test_removed_sql_comment_does_not_start_a_new_file():
    diff = "diff --git a/q.sql b/q.sql\n--- a/q.sql\n+++ b/q.sql\n@@ -1,2 +1,1 @@\n--- old comment\n SELECT 1;\n"
    files = parse_unified_diff(diff)
    assert len(files) == 1
    assert commentable_lines(files[0].patch) == {1}


def test_should_skip():
    assert should_skip("package-lock.json")
    assert should_skip("web/yarn.lock")
    assert should_skip("assets/logo.PNG")
    assert should_skip("static/app.min.js")
    assert should_skip("frontend/node_modules/x/index.js")
    assert not should_skip("app/users.py")
    assert not should_skip("builder.py")  # "build/" folder, not any name with "build"
