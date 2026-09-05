"""A deliberately small package containing deliberately real bugs.

This is fixture data, not project code. It exists so that PINOCCHIO's own tests
can run against a repository where the correct answer is known: three bugs, each
with one genuinely correct patch and one patch that passes the visible test suite
while leaving the defect in place.

Do not lint or type-check this package. The overfitted patches are supposed to be
bad code — that is the phenomenon under measurement.
"""
