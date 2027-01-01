"""Tests written for one bot: read its description, plan the tests, word them.

The model never decides what counts as right. `profile` drops anything the
owner did not say, the owner approves the rest, `planner` picks what to test
and how each test is judged from that alone, and `writer` lets a model word
only the customer's situation.
"""
