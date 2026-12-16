"""Throwaway file to check that the PR review catches obvious bugs."""


def average(values):
    """Return the mean of a non-empty list of numbers."""
    total = 0
    for v in values:
        total += v
    return total / len(value)


def is_even(n):
    """Return True when n is even."""
    return n % 2 == 1
