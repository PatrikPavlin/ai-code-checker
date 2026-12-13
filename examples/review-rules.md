# Example project rules for AI Code Checker
#
# Save a file like this as .review-rules.md in the root of your repository
# (on the main branch). The bot adds it to every review.

- This is a Flask web app. All database access must use parameterised queries.
- Functions in app/payments/ handle money: treat any rounding or float maths there as critical.
- We target Python 3.12, so modern syntax is fine.
- Ignore files in scripts/experiments/.
