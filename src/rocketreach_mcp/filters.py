"""Build and validate RocketReach `/person` search URLs from structured filters."""
from typing import Any, List, Literal, Mapping, TypedDict, Union
from urllib.parse import urlencode

from pydantic import Field
from typing_extensions import Annotated

ROCKETREACH_PERSON_URL = "https://rocketreach.co/person"

VALID_GRADES = ("A", "A-", "B")

MANAGEMENT_LEVELS = (
    "Founder/Owner",
    "C-Level",
    "Vice President",
    "Head",
    "Director",
    "Manager",
    "Senior",
    "Individual Contributor",
    "Entry",
    "Intern",
    "Volunteer",
)

DEPARTMENTS = (
    "C-Suite",
    "Product & Engineering",
    "Finance",
    "HR",
    "Legal",
    "Marketing",
    "Health",
    "Operations",
    "Sales",
    "Education",
)

GradeType = Literal["A", "A-", "B"]
ManagementLevelType = Literal[
    "Founder/Owner",
    "C-Level",
    "Vice President",
    "Head",
    "Director",
    "Manager",
    "Senior",
    "Individual Contributor",
    "Entry",
    "Intern",
    "Volunteer",
]


class SearchFilters(TypedDict, total=False):
    location: Annotated[
        Union[str, List[str]],
        Field(description="Geographic location(s), e.g. 'United States', 'New York, NY', 'California'. Maps to geo[]."),
    ]
    role: Annotated[
        Union[str, List[str]],
        Field(description="Job title(s) / role(s), e.g. 'CEO', 'General Counsel', 'Partner'. Maps to current_title[]."),
    ]
    department: Annotated[
        Union[str, List[str]],
        Field(
            description=(
                "Department(s), e.g. 'Legal', 'Sales', 'Product & Engineering', 'Finance', "
                "'C-Suite', 'HR', 'Marketing', 'Health', 'Operations', 'Education'. Maps to department[]."
            )
        ),
    ]
    management_levels: Annotated[
        Union[ManagementLevelType, List[ManagementLevelType]],
        Field(
            description=(
                "Seniority / management level(s): Founder/Owner, C-Level, Vice President, Head, "
                "Director, Manager, Senior, Individual Contributor, Entry, Intern, Volunteer. Maps to management_levels[]."
            )
        ),
    ]
    industry: Annotated[
        Union[str, List[str]],
        Field(
            description=(
                "Company industry name(s), e.g. 'Financial Services', 'Law Firms & Legal Services - General', "
                "'IT & Software', 'Banking'. Maps to company_industry[]."
            )
        ),
    ]
    grade: Annotated[
        GradeType,
        Field(description="Minimum/target email grade: 'A' (best), 'A-' (likely), or 'B'. Maps to email_grade."),
    ]
    keyword: Annotated[
        str,
        Field(description="Optional free-text search keyword. Maps to keyword."),
    ]
    employer: Annotated[
        Union[str, List[str]],
        Field(description="Optional company/employer name(s). Maps to employer[]."),
    ]


_MULTI_PARAM_MAP = {
    "location": "geo[]",
    "role": "current_title[]",
    "department": "department[]",
    "management_levels": "management_levels[]",
    "industry": "company_industry[]",
    "employer": "employer[]",
}

_SUPPORTED_KEYS = set(_MULTI_PARAM_MAP) | {"grade", "keyword"}


def _as_str_list(value: Any, field_name: str) -> List[str]:
    if isinstance(value, str):
        items = [value.strip()]
    elif isinstance(value, (list, tuple)):
        items = [str(v).strip() for v in value]
    else:
        raise ValueError(f"filter '{field_name}' must be a string or list of strings")
    items = [v for v in items if v]
    if not items:
        raise ValueError(f"filter '{field_name}' cannot be empty")
    return items


def build_search_url(filters: Mapping[str, Any]) -> str:
    """Construct a RocketReach `/person` search URL from a filters dictionary."""
    if not isinstance(filters, Mapping) or not filters:
        raise ValueError("filters must be a non-empty dictionary")

    unknown = sorted(set(filters.keys()) - _SUPPORTED_KEYS)
    if unknown:
        raise ValueError(
            f"unsupported filter key(s): {', '.join(unknown)}. "
            f"Supported keys: {', '.join(sorted(_SUPPORTED_KEYS))}"
        )

    query: List[tuple[str, str]] = []

    for key, param in _MULTI_PARAM_MAP.items():
        if key in filters and filters[key] is not None:
            for item in _as_str_list(filters[key], key):
                query.append((param, item))

    if "grade" in filters and filters["grade"] is not None:
        raw_grade = filters["grade"]
        if not isinstance(raw_grade, str):
            raise ValueError("filter 'grade' must be a string ('A', 'A-', or 'B')")
        grade = raw_grade.strip().upper()
        if grade not in VALID_GRADES:
            raise ValueError(f"invalid grade {raw_grade!r}; expected one of {', '.join(VALID_GRADES)}")
        query.append(("email_grade", grade))

    if "keyword" in filters and filters["keyword"] is not None:
        kw = str(filters["keyword"]).strip()
        if kw:
            query.append(("keyword", kw))

    if not query:
        raise ValueError("filters produced no search parameters")

    return f"{ROCKETREACH_PERSON_URL}?{urlencode(query)}"
