"""Lightweight text parsers for discovery stamps (stdlib + re only)."""

from parsers.location_parser import parse as parse_location
from parsers.salary_parser import parse as parse_salary

__all__ = ["parse_location", "parse_salary"]
