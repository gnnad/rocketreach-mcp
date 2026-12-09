---
name: rocketreach-search
description: Choose valid RocketReach people-search filters (location, role, department, management_levels, industry, grade) when calling the `crawl_contacts` MCP tool.
---

# RocketReach Search Filters

Use `crawl_contacts(filters={...}, limit=100)` to search RocketReach without manually building a URL.

## Filter Keys

| Key | RocketReach URL Param | Type | Notes |
|---|---|---|---|
| `location` | `geo[]` | `str \| list[str]` | Free-text (e.g. `"New York, NY"`) or preset country/state/metro |
| `role` | `current_title[]` | `str \| list[str]` | Job title(s), e.g. `"General Counsel"`, `"CEO"`, `"Partner"` |
| `department` | `department[]` | `str \| list[str]` | Top-level department or sub-department |
| `management_levels` | `management_levels[]` | `str \| list[str]` | Seniority level (`Founder/Owner`, `C-Level`, `Vice President`, `Head`, `Director`, `Manager`, `Senior`, `Individual Contributor`, `Entry`, `Intern`, `Volunteer`) |
| `industry` | `company_industry[]` | `str \| list[str]` | Company industry name |
| `grade` | `email_grade` | `"A" \| "A-" \| "B"` | Email confidence grade |
| `keyword` | `keyword` | `str` | Optional free-text keyword |
| `employer` | `employer[]` | `str \| list[str]` | Optional company/employer name(s) |

## Full Preset Values

For the complete list of 303 industries, all departments/sub-departments, management levels, and location presets, read [references/filters.md](./references/filters.md).

## Example Call

```json
{
  "filters": {
    "location": ["United States"],
    "role": ["General Counsel", "Partner"],
    "industry": ["Law Firms & Legal Services - General"],
    "grade": "A"
  },
  "limit": 100
}
```
